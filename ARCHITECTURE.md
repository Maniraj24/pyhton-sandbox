# Beginner API Guide

## Start the app

From the `Restful API` folder, run:

```bash
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` to try the API.

The database connection is in [`app/database.py`](./app/database.py). It connects to the local `products_db` database. The app uses the existing tables; it does not create or change them.

## Request flow

```text
HTTP request
     |
     v
app/main.py registers the product routes
     |
     v
app/api/v1/endpoints/products.py matches the route
     |
     +--> Pydantic checks request fields
     |
     v
The route queries or changes PostgreSQL
     |
     v
FastAPI validates and returns the response
```

For example, `GET /api/v1/products` runs a query for product rows and returns them as JSON.

## Main files

| File | Purpose |
| --- | --- |
| [`app/main.py`](./app/main.py) | Creates the FastAPI app and registers the routes under `/api/v1`. |
| [`app/database.py`](./app/database.py) | Creates the connection engine for PostgreSQL. |
| [`app/models.py`](./app/models.py) | Maps the `categories` and `products` database tables to Python classes. |
| [`app/api/v1/endpoints/products.py`](./app/api/v1/endpoints/products.py) | Contains the product routes and their direct database queries. |
| [`app/schemas/product.py`](./app/schemas/product.py) | Validates request data and describes product responses. |

## Tables

- **categories:** identity-generated `id`, unique `name` (up to 100 characters), and `created_at`.
- **products:** identity-generated `id`, `name`, positive `price` (`NUMERIC(10,2)`), required `category_id`, optional `image_url`, `created_at`, and `updated_at`.
- Each product's `category_id` must refer to an existing category.

The SQLAlchemy models in [`app/models.py`](./app/models.py) represent these existing tables. The Pydantic schemas in [`app/schemas/product.py`](./app/schemas/product.py) describe what the API accepts and returns.

## Create a product

Send `POST /api/v1/products` with a body like:

```json
{
  "name": "Lion",
  "price": 5000.00,
  "category_id": 1,
  "image_url": null
}
```

Use a `category_id` that already exists. PostgreSQL generates `id`, `created_at`, and `updated_at`; do not send those fields. The API returns `404` if the category does not exist and `422` if the request body is invalid.

## Temporary note

Products are now stored in PostgreSQL, so they remain after the app restarts. The route code talks to the database directly to keep this learning example small; a larger app might separate database operations into service and repository layers.
