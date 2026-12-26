from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.product import Product
from app.models.shop import Shop
from app.models.variant import Variant
from app.schemas.product import PublicProductRead, PublicShopRead, PublicVariantRead
from app.services.billing import require_feature

router = APIRouter(prefix="/public", tags=["Public catalogue"])


def _public_product(product: Product, variants: list[Variant]) -> PublicProductRead:
    return PublicProductRead(
        id=product.id,
        name=product.public_name or product.name,
        category=product.category,
        brand=product.brand,
        description=product.public_description or product.description,
        attributes=product.attributes or {},
        image_url=product.public_image_url or product.image_url,
        availability_message=product.availability_message,
        variants=[
            PublicVariantRead(
                id=variant.id,
                name=variant.name,
                image_url=variant.image_url or product.public_image_url or product.image_url,
                unit=variant.unit.value,
                sale_mode=variant.sale_mode.value,
                selling_price=variant.selling_price,
                is_available=variant.quantity > 0,
            )
            for variant in variants
        ],
    )


def _get_shop(db: Session, slug: str) -> Shop:
    shop = db.scalar(select(Shop).where(Shop.slug == slug, Shop.is_suspended.is_(False)))
    if shop is None:
        raise HTTPException(status_code=404, detail="Shop not found")
    require_feature(db, shop.id, "online_store")
    return shop


def _product_query(shop_id: int, q: str | None = None, category: str | None = None):
    query = select(Product).where(
        Product.shop_id == shop_id,
        Product.is_active.is_(True),
        Product.is_public.is_(True),
        select(Variant.id).where(
            Variant.product_id == Product.id,
            Variant.is_active.is_(True),
        ).exists(),
    )
    if q:
        search = f"%{q.strip()}%"
        query = query.where(
            or_(
                (Product.public_name.is_not(None) & Product.public_name.ilike(search)),
                Product.name.ilike(search),
                Product.category.ilike(search),
                Product.brand.ilike(search),
                Product.public_description.ilike(search),
            )
        )
    if category:
        query = query.where(Product.category == category)
    return query.order_by(Product.name)


@router.get("/shops/{slug}", response_model=PublicShopRead)
def get_public_shop(slug: str, db: Session = Depends(get_db)):
    shop = _get_shop(db, slug)
    products = db.scalars(_product_query(shop.id)).all()
    result = []
    for product in products:
        variants = db.scalars(
            select(Variant).where(Variant.product_id == product.id, Variant.is_active.is_(True))
        ).all()
        result.append(_public_product(product, variants))
    return PublicShopRead(
        name=shop.name,
        slug=shop.slug,
        location=shop.location,
        currency=shop.currency,
        business_type=shop.business_type,
        whatsapp_number=shop.whatsapp_number,
        products=result,
    )


@router.get("/shops/{slug}/products", response_model=list[PublicProductRead])
def list_public_products(
    slug: str,
    response: Response,
    q: str | None = Query(None, max_length=100),
    category: str | None = Query(None, max_length=100),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    shop = _get_shop(db, slug)
    base_query = _product_query(shop.id, q=q, category=category)
    total = db.scalar(select(func.count()).select_from(base_query.subquery())) or 0
    products = db.scalars(base_query.offset(skip).limit(limit)).all()
    product_ids = [product.id for product in products]
    variants = (
        db.scalars(
            select(Variant)
            .where(Variant.product_id.in_(product_ids), Variant.is_active.is_(True))
            .order_by(Variant.product_id, Variant.id)
        ).all()
        if product_ids
        else []
    )
    variants_by_product: dict[int, list[Variant]] = {}
    for variant in variants:
        variants_by_product.setdefault(variant.product_id, []).append(variant)
    response.headers["X-Total-Count"] = str(total)
    response.headers["X-Page-Size"] = str(limit)
    response.headers["X-Next-Offset"] = str(skip + limit) if skip + limit < total else ""
    return [
        _public_product(product, variants_by_product.get(product.id, []))
        for product in products
    ]


@router.get("/shops/{slug}/products/{product_id}", response_model=PublicProductRead)
def get_public_product(slug: str, product_id: int, db: Session = Depends(get_db)):
    shop = _get_shop(db, slug)
    product = db.scalar(_product_query(shop.id).where(Product.id == product_id))
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    variants = db.scalars(
        select(Variant).where(Variant.product_id == product.id, Variant.is_active.is_(True))
    ).all()
    return _public_product(product, variants)
