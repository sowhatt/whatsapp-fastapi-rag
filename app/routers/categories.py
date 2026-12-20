from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.category import Category
from app.schemas.category import CategoryCreate, CategoryRead
from app.rbac import require_permission

router = APIRouter(tags=["categories"])


@router.get(
    "/categories",
    response_model=list[CategoryRead],
    dependencies=[Depends(require_permission("product.read"))],
)
def list_categories(db: Session = Depends(get_db)):
    return db.query(Category).order_by(Category.name.asc()).all()


@router.post(
    "/categories",
    response_model=CategoryRead,
    dependencies=[Depends(require_permission("product.create"))],
)
def create_category(payload: CategoryCreate, db: Session = Depends(get_db)):
    name = " ".join(payload.name.split()).strip()
    if not name:
        raise HTTPException(status_code=400, detail="Le nom de la catégorie est obligatoire")

    existing = db.query(Category).filter(func.lower(Category.name) == name.lower()).first()
    if existing:
        raise HTTPException(status_code=400, detail="Cette catégorie existe déjà")

    category = Category(name=name[:1].upper() + name[1:])
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


def _clean_name(value: str) -> str:
    name = " ".join((value or "").split()).strip()
    if not name:
        raise HTTPException(status_code=400, detail="Le nom de la catégorie est obligatoire")
    return name[:1].upper() + name[1:]


@router.patch(
    "/categories/{category_id}",
    response_model=CategoryRead,
    dependencies=[Depends(require_permission("product.update"))],
)
def rename_category(category_id: int, payload: CategoryCreate, db: Session = Depends(get_db)):
    category = db.get(Category, category_id)
    if not category:
        raise HTTPException(status_code=404, detail="Catégorie introuvable")
    name = _clean_name(payload.name)
    duplicate = (
        db.query(Category)
        .filter(func.lower(Category.name) == name.lower(), Category.id != category_id)
        .first()
    )
    if duplicate:
        raise HTTPException(status_code=400, detail="Cette catégorie existe déjà")
    category.name = name
    db.commit()
    db.refresh(category)
    return category


@router.delete(
    "/categories/{category_id}",
    dependencies=[Depends(require_permission("product.update"))],
)
def delete_category(category_id: int, db: Session = Depends(get_db)):
    """Supprime la catégorie ; ses produits restent, simplement sans catégorie."""
    category = db.get(Category, category_id)
    if not category:
        raise HTTPException(status_code=404, detail="Catégorie introuvable")
    from app.models.product import Product

    released = (
        db.query(Product)
        .filter(Product.category_id == category_id)
        .update({Product.category_id: None}, synchronize_session=False)
    )
    db.delete(category)
    db.commit()
    return {"deleted": True, "products_unclassified": int(released or 0)}
