from datetime import datetime

from pydantic import BaseModel, Field


class ProductCreate(BaseModel):
    category_id: int | None = None
    name: str
    product_type: str | None = None
    brand: str | None = None
    variant: str | None = None
    packaging: str | None = None
    unit: str
    stock: int = 0
    purchase_price: int = 0
    price: int = 0
    threshold: int = 0


class ProductUpdate(BaseModel):
    category_id: int | None = None
    name: str | None = None
    product_type: str | None = None
    brand: str | None = None
    variant: str | None = None
    packaging: str | None = None
    unit: str | None = None
    stock: int | None = None
    purchase_price: int | None = None
    price: int | None = None
    threshold: int | None = None


class ProductRead(BaseModel):
    id: int
    category_id: int | None
    name: str
    product_type: str | None
    brand: str | None
    variant: str | None
    packaging: str | None
    unit: str
    stock: int
    purchase_price: int
    price: int
    threshold: int
    # Lecture seule (migration 009) ; facultatif pour rester compatible.
    created_at: datetime | None = None
    # Vrai si le produit est géré dans la boutique active (ligne d'inventaire).
    # None = pas de contexte boutique.
    in_shop: bool | None = None
    # Vente au détail : produit en gros dont celui-ci sort (1 sac = detail_units kg).
    detail_parent_id: int | None = None
    detail_units: int | None = None
    # Stock vendable : le détail ouvert plus le contenu des unités en gros fermées.
    sellable_stock: int | None = None
    # Prestation : durée, coût, champs du métier. None = produit avec stock.
    service: dict | None = None

    model_config = {"from_attributes": True}


class ProductDetailCreate(BaseModel):
    """Vendre un produit au détail : « 1 sac = 50 kg, à 500 F le kg »."""

    unit: str = Field(min_length=1, max_length=30)
    units_per_parent: int = Field(ge=2, le=100000)
    price: int = Field(gt=0, le=1_000_000_000)
    # Prix de la demi-unité (demi-kg) ; vide = pas de vente par demi.
    half_price: int | None = Field(default=None, gt=0, le=1_000_000_000)
    # Relier une fiche « kg » qui existe déjà au lieu d'en créer une.
    existing_product_id: int | None = None


class ProductDetailUpdate(BaseModel):
    units_per_parent: int = Field(ge=2, le=100000)


class ProductDetailOpen(BaseModel):
    count: int = Field(default=1, ge=1, le=1000)
