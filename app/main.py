from fastapi import FastAPI, Response

from app.api.v1.endpoints.products import router as products_router

app = FastAPI(title="Products API")
app.include_router(products_router, prefix="/api/v1")


@app.get("/health")
def get_health() -> str:
    return "API is running"


@app.head("/health")
def head_health() -> Response:
    return Response(status_code=200)
