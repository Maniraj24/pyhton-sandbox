from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import engine
from app.models import Category, Product
from app.schemas.product import ProductPatch, ProductRead, ProductWrite

router = APIRouter(prefix="/products", tags=["products"])


@router.get("", response_model=list[ProductRead])
def get_all_products():
    with Session(engine) as session:
        return session.scalars(select(Product).order_by(Product.id)).all()


@router.get("/{product_id}", response_model=ProductRead)
def get_product_by_id(product_id: int):
    with Session(engine) as session:
        product = session.get(Product, product_id)
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )
        return product


@router.post("", status_code=status.HTTP_201_CREATED, response_model=ProductRead)
def create_product(new_product: ProductWrite):
    with Session(engine) as session:
        if session.get(Category, new_product.category_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Category not found",
            )

        product = Product(**new_product.model_dump())
        session.add(product)
        session.commit()
        session.refresh(product)
        return product


@router.put("/{product_id}", response_model=ProductRead)
def replace_product(product_id: int, replacement: ProductWrite):
    with Session(engine) as session:
        product = session.get(Product, product_id)
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )

        if session.get(Category, replacement.category_id) is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Category not found",
            )

        product.name = replacement.name
        product.price = replacement.price
        product.category_id = replacement.category_id
        product.image_url = replacement.image_url
        session.commit()
        session.refresh(product)
        return product


@router.patch("/{product_id}", response_model=ProductRead)
def patch_product(product_id: int, changes: ProductPatch):
    with Session(engine) as session:
        product = session.get(Product, product_id)
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )

        updates = changes.model_dump(exclude_unset=True)
        if (
            "category_id" in updates
            and session.get(Category, updates["category_id"]) is None
        ):
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Category not found",
            )

        product.name = updates.get("name", product.name)
        product.price = updates.get("price", product.price)
        product.category_id = updates.get("category_id", product.category_id)
        product.image_url = updates.get("image_url", product.image_url)

        session.commit()
        session.refresh(product)
        return product


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(product_id: int):
    with Session(engine) as session:
        product = session.get(Product, product_id)
        if product is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Product not found",
            )
        session.delete(product)
        session.commit()
