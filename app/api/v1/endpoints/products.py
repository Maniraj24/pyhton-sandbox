from fastapi import APIRouter, Security, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.api.dependencies import get_current_principal
from app.database import engine
from app.exceptions import ResourceNotFoundError
from app.models import Category, Product
from app.schemas.product import (
    ProductPatch,
    ProductRead,
    ProductWithCategoryRead,
    ProductWrite,
)

router = APIRouter(prefix="/products", tags=["products"])


@router.get(
    "",
    response_model=list[ProductWithCategoryRead],
    dependencies=[Security(get_current_principal, scopes=["products:read"])],
)
def get_all_products():
    with Session(engine) as session:
        query = (
            select(Product)
            .options(joinedload(Product.category))
            .order_by(Product.id)
        )
        return session.scalars(query).all()


@router.get(
    "/{product_id}",
    response_model=ProductRead,
    dependencies=[Security(get_current_principal, scopes=["products:read"])],
)
def get_product_by_id(product_id: int):
    with Session(engine) as session:
        product = session.get(Product, product_id)
        if product is None:
            raise ResourceNotFoundError("Product not found")
        return product


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ProductRead,
    dependencies=[Security(get_current_principal, scopes=["products:write"])],
)
def create_product(new_product: ProductWrite):
    with Session(engine) as session, session.begin():
        if session.get(Category, new_product.category_id) is None:
            raise ResourceNotFoundError("Category not found")

        product = Product(**new_product.model_dump())
        session.add(product)
        session.flush()
        session.refresh(product)
        response = ProductRead.model_validate(product)

    return response


@router.put(
    "/{product_id}",
    response_model=ProductRead,
    dependencies=[Security(get_current_principal, scopes=["products:write"])],
)
def replace_product(product_id: int, replacement: ProductWrite):
    with Session(engine) as session, session.begin():
        product = session.get(Product, product_id)
        if product is None:
            raise ResourceNotFoundError("Product not found")

        if session.get(Category, replacement.category_id) is None:
            raise ResourceNotFoundError("Category not found")

        product.name = replacement.name
        product.price = replacement.price
        product.category_id = replacement.category_id
        product.image_url = replacement.image_url
        session.flush()
        session.refresh(product)
        response = ProductRead.model_validate(product)

    return response


@router.patch(
    "/{product_id}",
    response_model=ProductRead,
    dependencies=[Security(get_current_principal, scopes=["products:write"])],
)
def patch_product(product_id: int, changes: ProductPatch):
    with Session(engine) as session, session.begin():
        product = session.get(Product, product_id)
        if product is None:
            raise ResourceNotFoundError("Product not found")

        updates = changes.model_dump(exclude_unset=True)
        if (
            "category_id" in updates
            and session.get(Category, updates["category_id"]) is None
        ):
            raise ResourceNotFoundError("Category not found")

        product.name = updates.get("name", product.name)
        product.price = updates.get("price", product.price)
        product.category_id = updates.get("category_id", product.category_id)
        product.image_url = updates.get("image_url", product.image_url)

        session.flush()
        session.refresh(product)
        response = ProductRead.model_validate(product)

    return response


@router.delete(
    "/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Security(get_current_principal, scopes=["products:delete"])],
)
def delete_product(product_id: int):
    with Session(engine) as session, session.begin():
        product = session.get(Product, product_id)
        if product is None:
            raise ResourceNotFoundError("Product not found")
        session.delete(product)
