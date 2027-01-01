from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app.db.session import get_db
from app.db.tenant import get_current_merchant
from app.models.category import Category
from app.models.service_desk import ServiceSheet
from app.services.service_desk import ALWAYS_AVAILABLE, is_service, sheet_view
from app.models.product import Product
from app.models.shop_inventory import ShopInventory
from app.rbac import current_has_permission, require_permission
from app.models.product_detail_link import ProductDetailLink
from app.schemas.product import (
    ProductCreate,
    ProductDetailCreate,
    ProductDetailOpen,
    ProductDetailUpdate,
    ProductRead,
    ProductUpdate,
)
from app.services.product_detail import (
    MAX_DEPTH,
    ancestors,
    depth_above,
    depth_below,
    is_above,
    link_of,
    links_by_product,
    sellable_from_levels,
    sellable_stock,
    unit_cost_from_parent,
)
from app.services.shop_context_service import (
    get_current_shop_id,
    get_effective_stock,
    set_initial_shop_stock,
)
from app.services.stock_ledger import apply_stock_movement, lock_stock_rows, open_parent_units, set_stock_level

router = APIRouter(tags=["produits"])


class ProductRestockRequest(BaseModel):
    quantity: int = Field(gt=0)
    purchase_price: int | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=255)
    source: str = "manual"


def _apply_shop_stock_view(products: list[Product], db: Session) -> list[Product]:
    sheets = {s.product_id: s for s in db.query(ServiceSheet).filter(
        ServiceSheet.product_id.in_([p.id for p in products] or [0]))}
    for product in products:
        if product.id in sheets:
            product.service = sheet_view(sheets[product.id])
            product.sellable_stock = ALWAYS_AVAILABLE
    shop_id = get_current_shop_id(db)
    if shop_id is None:
        return products
    merchant_id = get_current_merchant(db)
    links = links_by_product(db, merchant_id) if merchant_id is not None else {}
    levels: dict[int, int] = {}
    managed = {
        row[0]
        for row in db.query(ShopInventory.product_id)
        .filter(ShopInventory.shop_id == shop_id)
        .all()
    }
    for product in products:
        set_committed_value(product, "stock", get_effective_stock(product, db))
        levels[product.id] = int(product.stock or 0)
        product.in_shop = product.id in managed
    for product in products:
        if product.id in sheets:
            continue
        link = links.get(product.id)
        if link is None:
            product.sellable_stock = levels[product.id]
            continue
        product.detail_parent_id = link.parent_product_id
        product.detail_units = link.units_per_parent
        # `levels` peut être partiel (filtre par catégorie) : on lit alors la base.
        product.sellable_stock = (
            sellable_from_levels(product.id, levels, links)
            if link.parent_product_id in levels and link.parent_product_id not in links
            else sellable_stock(db, product)
        )
        # Le détail est vendable partout où le sac est géré.
        product.in_shop = product.in_shop or any(parent.id in managed for _l, parent in ancestors(db, product))
    return products


@router.get("/products", response_model=list[ProductRead])
def list_products(
    category_id: int | None = Query(default=None),
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("product.read")),
):
    query = db.query(Product)
    if category_id is not None:
        query = query.filter(Product.category_id == category_id)
    query = query.filter(~Product.id.in_(
        db.query(ServiceSheet.product_id).filter(ServiceSheet.is_quote_line.is_(True))))
    products = query.order_by(Product.name.asc()).all()
    return _apply_shop_stock_view(products, db)


@router.post("/products", response_model=ProductRead)
def create_product(
    payload: ProductCreate,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("product.create")),
):
    name = " ".join(payload.name.split()).strip()
    if not name:
        raise HTTPException(status_code=400, detail="Le nom du produit est obligatoire")
    if payload.price < 0 or payload.purchase_price < 0:
        raise HTTPException(status_code=400, detail="Les prix doivent être positifs")

    merchant_id = get_current_merchant(db)

    existing_query = db.query(Product).filter(
        func.lower(Product.name) == name.lower(),
    )

    if merchant_id is not None:
        existing_query = existing_query.filter(
            Product.merchant_id == merchant_id,
        )

    existing = existing_query.first()

    if existing:
        raise HTTPException(
            status_code=409,
            detail="Ce produit existe déjà dans votre catalogue.",
        )

    if payload.category_id is not None and not db.get(Category, payload.category_id):
        raise HTTPException(status_code=404, detail="Catégorie introuvable")

    shop_id = get_current_shop_id(db)
    product = Product(
        category_id=payload.category_id,
        name=name[:1].upper() + name[1:],
        product_type=payload.product_type,
        brand=payload.brand,
        variant=payload.variant,
        packaging=payload.packaging,
        unit=payload.unit,
        stock=0 if shop_id is not None else payload.stock,
        purchase_price=payload.purchase_price,
        price=payload.price,
        threshold=payload.threshold,
    )
    db.add(product)
    db.flush()

    if shop_id is not None:
        set_initial_shop_stock(product, payload.stock, db)

    db.commit()
    db.refresh(product)
    if shop_id is not None:
        set_committed_value(product, "stock", get_effective_stock(product, db))
    return product


@router.post("/products/{product_id}/restock", response_model=ProductRead)
def restock_product(
    product_id: int,
    payload: ProductRestockRequest,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("stock.adjust")),
):
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Produit introuvable")

    if is_service(db, product.id):
        raise HTTPException(status_code=400, detail="Un service n’a pas de stock à réapprovisionner.")

    quantity = int(payload.quantity)

    if quantity <= 0:
        raise HTTPException(
            status_code=400,
            detail="La quantité de réapprovisionnement doit être supérieure à zéro",
        )

    source = str(payload.source or "manual").strip().lower()

    if source not in {"manual", "invoice"}:
        raise HTTPException(
            status_code=400,
            detail="Source de réapprovisionnement invalide",
        )

    reference_type = (
        "invoice_restock"
        if source == "invoice"
        else "manual_restock"
    )

    try:
        change = apply_stock_movement(
            db,
            product,
            quantity,
            movement_type="restock_in",
            reference_type=reference_type,
            reference_id=product.id,
            note=payload.note,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    old_stock, new_stock = change.before, change.after
    if not payload.note:
        change.movement.note = f"Réapprovisionnement : {old_stock} → {new_stock}"

    if payload.purchase_price is not None:
        # Coût moyen pondéré, comme pour un achat fournisseur (même règle).
        from app.services.purchase_rules import weighted_average_cost
        product.purchase_price = weighted_average_cost(
            int(old_stock or 0), product.purchase_price, int(quantity),
            int(payload.purchase_price) * int(quantity),
        )

    db.commit()
    db.refresh(product)

    if get_current_shop_id(db) is not None:
        set_committed_value(
            product,
            "stock",
            get_effective_stock(product, db),
        )

    return product


@router.patch("/products/{product_id}", response_model=ProductRead)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("product.update")),
):
    product = db.get(Product, product_id)
    if not product:
        raise HTTPException(status_code=404, detail="Produit introuvable")

    changes = payload.model_dump(exclude_unset=True)
    if "category_id" in changes and changes["category_id"] is not None:
        if not db.get(Category, changes["category_id"]):
            raise HTTPException(status_code=404, detail="Catégorie introuvable")

    for price_field in ("price", "purchase_price"):
        if price_field in changes and changes[price_field] is not None and changes[price_field] < 0:
            raise HTTPException(status_code=400, detail="Les prix doivent être positifs")

    # Droits fins : un champ renvoyé à l'identique (formulaire complet) ne
    # compte pas comme une modification.
    if any(
        field in changes and changes[field] is not None
        and int(changes[field]) != int(getattr(product, field) or 0)
        for field in ("price", "purchase_price")
    ) and not current_has_permission(db, "product.price"):
        raise HTTPException(status_code=403, detail="Permission requise : product.price")
    if changes.get("stock") is not None and not current_has_permission(db, "stock.adjust"):
        current_stock = get_effective_stock(product, db)
        if int(changes["stock"]) != int(current_stock or 0):
            raise HTTPException(status_code=403, detail="Permission requise : stock.adjust")

    if "name" in changes:
        new_name = " ".join(str(changes["name"] or "").split()).strip()

        if not new_name:
            raise HTTPException(
                status_code=400,
                detail="Le nom du produit est obligatoire",
            )

        merchant_id = get_current_merchant(db)

        duplicate_query = db.query(Product).filter(
            func.lower(Product.name) == new_name.lower(),
            Product.id != product_id,
        )

        if merchant_id is not None:
            duplicate_query = duplicate_query.filter(
                Product.merchant_id == merchant_id,
            )

        duplicate = duplicate_query.first()

        if duplicate:
            raise HTTPException(
                status_code=409,
                detail="Un autre produit porte déjà ce nom dans votre catalogue.",
            )

        changes["name"] = new_name[:1].upper() + new_name[1:]

    shop_id = get_current_shop_id(db)
    requested_stock = changes.pop("stock", None) if shop_id is not None else None

    for field, value in changes.items():
        setattr(product, field, value)

    if shop_id is not None and requested_stock is not None:
        # Écrivain unique : l'écart est calculé SOUS verrou puis appliqué en delta.
        # Sans mouvement, un écart (casse, vol, erreur de saisie) serait invisible
        # dans Stock 360 ; sans verrou, une vente concurrente serait écrasée.
        try:
            change = set_stock_level(
                db, product, int(requested_stock),
                note="Correction depuis la fiche produit : {before} → {after}",
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        adjustment = (change.before, change.after, change.delta) if change.delta != 0 else None
    else:
        adjustment = None

    db.commit()
    db.refresh(product)
    if shop_id is not None:
        set_committed_value(product, "stock", get_effective_stock(product, db))
    if adjustment is not None:
        try:
            from app.services import push as push_service

            actor_id = db.info.get("pwa_user_id")
            before, after, change = adjustment
            push_service.notify_background(
                product.merchant_id,
                {
                    "title": "Stock corrigé",
                    "body": f"{push_service.actor_name(db, actor_id)} : {product.name} {before} → {after} ({change:+d})",
                    "url": "/auth/app",
                    "tag": f"stock-adjust-{product.id}",
                },
                exclude_user_id=actor_id,
            )
        except Exception:  # noqa: BLE001
            pass
    return product


def _require_price_permission(db: Session) -> None:
    if not current_has_permission(db, "product.price"):
        raise HTTPException(status_code=403, detail="Permission requise : product.price")


def _add_detail(
    db: Session, parent: Product, *, unit: str, units_per_parent: int, price: int, existing: Product | None = None,
) -> Product:
    """Crée (ou relie) la fiche vendue au détail. Aucun stock ne bouge."""
    links = links_by_product(db, parent.merchant_id)
    if existing is not None:
        if existing.id in links:
            raise HTTPException(status_code=409, detail=f"{existing.name} est déjà relié à un produit en gros.")
        if is_above(existing.id, parent.id, links):
            raise HTTPException(status_code=400, detail="Un produit ne peut pas être son propre détail.")
    levels = depth_above(parent.id, links) + 1 + (depth_below(existing.id, links) if existing is not None else 0)
    if levels > MAX_DEPTH:
        raise HTTPException(status_code=400, detail="Trop de niveaux de détail pour ce produit.")

    detail = existing
    if detail is None:
        unit = " ".join(unit.split()).strip()
        if not unit or unit.lower() == str(parent.unit or "").lower():
            raise HTTPException(status_code=400, detail="Choisis une unité différente de celle du produit en gros.")
        base = parent.name
        suffix = f" ({parent.unit})"
        if base.lower().endswith(suffix.lower()):
            base = base[: -len(suffix)]
        name = f"{base[: 100 - len(unit) - 3]} ({unit})"
        if db.query(Product.id).filter(
            func.lower(Product.name) == name.lower(), Product.merchant_id == parent.merchant_id
        ).first():
            raise HTTPException(status_code=409, detail=f"« {name} » existe déjà : relie cette fiche au lieu d'en créer une.")
        detail = Product(
            merchant_id=parent.merchant_id, category_id=parent.category_id, name=name,
            product_type=parent.product_type, brand=parent.brand, variant=parent.variant,
            unit=unit, stock=0, threshold=0, price=price,
            purchase_price=unit_cost_from_parent(parent.purchase_price, units_per_parent),
        )
        db.add(detail)
        db.flush()
        if get_current_shop_id(db) is not None:
            set_initial_shop_stock(detail, 0, db)
    else:
        detail.price = price
        if not int(detail.purchase_price or 0):
            detail.purchase_price = unit_cost_from_parent(parent.purchase_price, units_per_parent)
    db.add(ProductDetailLink(
        merchant_id=parent.merchant_id, parent_product_id=parent.id, product_id=detail.id,
        units_per_parent=units_per_parent,
    ))
    db.flush()
    return detail


def _own_product(db: Session, product_id: int) -> Product:
    product = db.query(Product).filter(Product.id == product_id).first()
    if product is None or product.merchant_id != get_current_merchant(db):
        raise HTTPException(status_code=404, detail="Produit introuvable")
    return product


@router.post("/products/{product_id}/detail", response_model=list[ProductRead])
def sell_as_detail(
    product_id: int,
    payload: ProductDetailCreate,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("product.create")),
):
    """Vendre aussi au détail : relie un sac à son kilo (et au demi-kilo si un prix est donné)."""
    _require_price_permission(db)
    parent = _own_product(db, product_id)
    existing = _own_product(db, payload.existing_product_id) if payload.existing_product_id else None
    detail = _add_detail(
        db, parent, unit=payload.unit, units_per_parent=payload.units_per_parent,
        price=payload.price, existing=existing,
    )
    created = [detail]
    if payload.half_price is not None:
        created.append(_add_detail(
            db, detail, unit=f"demi-{detail.unit}"[:30], units_per_parent=2, price=payload.half_price,
        ))
    db.commit()
    for product in created:
        db.refresh(product)
    return _apply_shop_stock_view(created, db)


@router.patch("/products/{product_id}/detail", response_model=ProductRead)
def update_detail(
    product_id: int,
    payload: ProductDetailUpdate,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("product.update")),
):
    """Corrige la contenance pour les prochaines ouvertures ; les stocks ne changent pas."""
    product = _own_product(db, product_id)
    link = link_of(db, product.id)
    if link is None:
        raise HTTPException(status_code=404, detail="Ce produit n'est pas relié à un produit en gros.")
    link.units_per_parent = payload.units_per_parent
    db.commit()
    db.refresh(product)
    return _apply_shop_stock_view([product], db)[0]


@router.delete("/products/{product_id}/detail", response_model=ProductRead)
def unlink_detail(
    product_id: int,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("product.update")),
):
    """Sépare le détail du gros : la fiche, son stock et ses ventes sont conservés."""
    product = _own_product(db, product_id)
    link = link_of(db, product.id)
    if link is not None:
        db.delete(link)
        db.commit()
        db.refresh(product)
    return _apply_shop_stock_view([product], db)[0]


@router.post("/products/{product_id}/detail/open", response_model=ProductRead)
def open_parent(
    product_id: int,
    payload: ProductDetailOpen,
    db: Session = Depends(get_db),
    _allowed: None = Depends(require_permission("stock.adjust")),
):
    """Ouvre un sac à la main, sans vente (utile avant un comptage)."""
    product = _own_product(db, product_id)
    link = link_of(db, product.id)
    if link is None:
        raise HTTPException(status_code=404, detail="Ce produit n'est pas relié à un produit en gros.")
    lock_stock_rows(db, [product])
    try:
        open_parent_units(db, product, payload.count * link.units_per_parent)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Plus rien à ouvrir en stock.") from exc
    db.commit()
    db.refresh(product)
    return _apply_shop_stock_view([product], db)[0]


@router.post('/products/{product_id}/internal-barcode')
def generate_internal_barcode(product_id: int, db: Session = Depends(get_db),
        _allowed: None = Depends(require_permission('product.barcode'))):
    from app.services.internal_barcode import generate
    merchant_id = get_current_merchant(db)
    if merchant_id is None:
        raise HTTPException(403, 'Contexte marchand obligatoire')
    product = db.query(Product).filter(Product.id == product_id, Product.merchant_id == merchant_id).first()
    if product is None:
        raise HTTPException(404, 'Produit introuvable')
    if is_service(db, product.id):
        raise HTTPException(400, 'Un service n’a pas de code-barres.')
    try:
        return generate(product, merchant_id, db)
    except Exception:
        db.rollback()
        raise


class InternalBarcodeBatch(BaseModel):
    product_ids: list[int] | None = None  # vide = tous les produits sans code-barres


@router.get('/product-barcodes')
def list_product_barcodes(db: Session = Depends(get_db),
        _allowed: None = Depends(require_permission('product.read'))):
    """Codes-barres connus du commerçant (fabricant ou internes), pour le
    scanner de caisse et l'impression d'étiquettes."""
    from app.models.product_barcode import ProductBarcode
    merchant_id = get_current_merchant(db)
    if merchant_id is None:
        raise HTTPException(403, 'Contexte marchand obligatoire')
    rows = (db.query(ProductBarcode.product_id, ProductBarcode.barcode)
            .filter(ProductBarcode.merchant_id == merchant_id)
            .order_by(ProductBarcode.id).all())
    return [{'product_id': pid, 'barcode': code, 'internal': code.startswith('29') and len(code) == 13}
            for pid, code in rows]


@router.post('/product-barcodes/generate')
def generate_internal_barcodes(payload: InternalBarcodeBatch, db: Session = Depends(get_db),
        _allowed: None = Depends(require_permission('product.barcode'))):
    """Moteur de génération : un code EAN-13 interne (préfixe 29, réservé à
    l'usage en magasin) pour chaque produit qui n'a encore aucun code-barres."""
    from app.models.product_barcode import ProductBarcode
    from app.services.internal_barcode import generate
    merchant_id = get_current_merchant(db)
    if merchant_id is None:
        raise HTTPException(403, 'Contexte marchand obligatoire')
    query = db.query(Product).filter(Product.merchant_id == merchant_id)
    if payload.product_ids:
        query = query.filter(Product.id.in_(payload.product_ids))
    coded = {pid for (pid,) in db.query(ProductBarcode.product_id).filter(ProductBarcode.merchant_id == merchant_id)}
    coded |= {pid for (pid,) in db.query(ServiceSheet.product_id)}  # un service ne s'étiquette pas
    created = []
    for product in query.order_by(Product.id).all():
        if product.id in coded:
            continue
        label = generate(product, merchant_id, db)
        created.append({'product_id': product.id, 'name': product.name, 'barcode': label['barcode']})
    return {'created': created, 'count': len(created)}
