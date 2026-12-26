# Beginner API Guide

## Start the app

From the `Restful API` folder, create a local signing-key file once, then run:

```bash
python -c 'import secrets; from pathlib import Path; Path("app/local_settings.py").write_text("JWT_SECRET_KEY = " + repr(secrets.token_urlsafe(32)) + "\n")'
uvicorn app.main:app --reload
```

Open `http://127.0.0.1:8000/docs` to try the API.

The database connection is in [`app/database.py`](./app/database.py). It connects to the local `products_db` database. On startup, the app creates only the `users` and `api_keys` tables if they do not exist; the product and category tables are still expected to exist already.

## Authentication and authorization

1. Register with `POST /api/v1/auth/register`. New users always receive the `user` role; the request cannot choose a role.
2. In Swagger, click **Authorize**, enter the username and password, and choose OAuth2 scopes. The app returns a short-lived access token and a refresh token.
3. Swagger sends the access token as a bearer token. You can also send an API key in the `X-API-Key` header.
4. Use `POST /api/v1/auth/refresh` with `{"refresh_token": "..."}` to rotate the token pair. The old refresh token stops working. `POST /api/v1/auth/logout` with the same body revokes the current refresh token.

Passwords are stored as Argon2 hashes, never as plain text. JWTs are signed with `JWT_SECRET_KEY` from `app/local_settings.py`. That file is ignored by Git, so the key stays on your computer. Create it only once and keep it stable between restarts; if it changes, previously issued tokens stop working. This local setup is for learning only; use a proper secret manager when deploying.

| Role | Granted scopes |
| --- | --- |
| `user` | `products:read`, `products:write` |
| `admin` | All scopes, including `products:delete` and `users:manage` |

Each product route checks its required scope. API keys belong to one user and can only receive scopes that user currently has. The full API key is returned only when created; the database stores only its SHA-256 digest. List and revoke your keys at `/api/v1/auth/api-keys`.

To promote the first administrator, update an existing user directly in PostgreSQL:

```sql
UPDATE users SET role = 'admin' WHERE username = 'your-username';
```

Then log in again and select the required scopes. For this learning project, each user has one active refresh token pair; logging in again replaces the previous pair.

## Error handling and middleware

- Routes use `HTTPException` for authentication and request-related failures. Product-not-found and duplicate-username cases use custom exceptions in [`app/exceptions.py`](./app/exceptions.py).
- Global handlers in [`app/main.py`](./app/main.py) return consistent error details and a correlation ID. Validation responses omit submitted input values.
- Request middleware accepts a valid UUID from `X-Correlation-ID` or generates one, returns it in that response header, and logs method, path, status, duration, and ID. It does not log request bodies, passwords, or tokens.
- CORS allows local development origins on ports `3000` and `5173`. Update the allowlist in `app/main.py` if your frontend runs elsewhere.
- Rate limiting allows 60 requests per client IP per minute. `OPTIONS`, health, and API documentation requests are excluded. The counter is in memory and applies per worker, so replace it with a shared store for a multi-worker or production deployment.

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
     +--> JWT/API-key authentication checks the required scope
     |
     v
The route queries or changes PostgreSQL
     |
     v
FastAPI validates and returns the response
```

For example, `GET /api/v1/products` eagerly loads each product's category and returns both in JSON. Category details are nested under `"category"`. Eager loading fetches the category data as part of the query, rather than loading it separately for each product.

```json
{
  "id": 5,
  "name": "Lion",
  "price": "5000.00",
  "category_id": 1,
  "image_url": null,
  "created_at": "2026-12-25T12:00:00Z",
  "updated_at": "2026-12-25T12:00:00Z",
  "category": {
    "id": 1,
    "name": "Animals",
    "created_at": "2026-12-24T12:00:00Z"
  }
}
```

## Main files

| File | Purpose |
| --- | --- |
| [`app/main.py`](./app/main.py) | Creates the FastAPI app and registers the routes under `/api/v1`. |
| [`app/database.py`](./app/database.py) | Creates the connection engine for PostgreSQL. |
| [`app/models.py`](./app/models.py) | Maps the database tables, including users and API keys, to Python classes. |
| [`app/security.py`](./app/security.py) | Hashes passwords and creates/verifies JWTs and API-key digests. |
| [`app/api/dependencies.py`](./app/api/dependencies.py) | Authenticates bearer tokens/API keys and checks scopes. |
| [`app/api/v1/endpoints/auth.py`](./app/api/v1/endpoints/auth.py) | Registers users, handles login/refresh/logout, role updates, and API keys. |
| [`app/api/v1/endpoints/products.py`](./app/api/v1/endpoints/products.py) | Contains product routes, database queries, and required-scope rules. |
| [`app/exceptions.py`](./app/exceptions.py) | Defines custom application errors for conflicts and missing resources. |
| [`app/middleware.py`](./app/middleware.py) | Applies the in-memory per-IP rate limit. |
| [`app/schemas/product.py`](./app/schemas/product.py) | Validates request data and describes product and nested category responses. |
| [`app/schemas/auth.py`](./app/schemas/auth.py) | Validates authentication requests and response data. |

## Tables

- **categories:** identity-generated `id`, unique `name` (up to 100 characters), and `created_at`.
- **products:** identity-generated `id`, `name`, positive `price` (`NUMERIC(10,2)`), required `category_id`, optional `image_url`, `created_at`, and `updated_at`.
- **users:** username, Argon2 password hash, role, active flag, and the digest of the current refresh token.
- **api_keys:** owner, name, SHA-256 key digest, allowed scopes, optional expiry, and revocation timestamp.
- Each product's `category_id` must refer to an existing category.

The SQLAlchemy models in [`app/models.py`](./app/models.py) represent these tables. The Pydantic schemas in [`app/schemas/product.py`](./app/schemas/product.py) describe product request and response data.

## Write transactions

POST, PUT, PATCH, and DELETE use `session.begin()`. If the operation finishes successfully, SQLAlchemy commits the transaction. If an error is raised before the block finishes, SQLAlchemy rolls it back so partial changes are not saved.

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
