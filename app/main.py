from contextlib import asynccontextmanager
import logging
from time import perf_counter
from uuid import UUID, uuid4

from fastapi import FastAPI, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import JSONResponse

from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.products import router as products_router
from app.database import create_auth_tables
from app.exceptions import AppError
from app.middleware import RateLimitMiddleware

logger = logging.getLogger("app.request")


@asynccontextmanager
async def lifespan(_: FastAPI):
    create_auth_tables()
    yield


app = FastAPI(title="Products API", lifespan=lifespan)
app.include_router(products_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.add_middleware(RateLimitMiddleware, max_requests=60, window_seconds=60)


@app.middleware("http")
async def add_request_context(request: Request, call_next):
    supplied_id = request.headers.get("X-Correlation-ID", "")
    try:
        correlation_id = str(UUID(supplied_id))
    except ValueError:
        correlation_id = str(uuid4())

    request.state.correlation_id = correlation_id
    started_at = perf_counter()
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Correlation-ID"] = correlation_id
        return response
    finally:
        duration_ms = (perf_counter() - started_at) * 1000
        logger.info(
            "%s %s status=%d duration_ms=%.2f correlation_id=%s",
            request.method,
            request.url.path,
            status_code,
            duration_ms,
            correlation_id,
        )


def _error_response(request: Request, detail, status_code: int, headers=None):
    return JSONResponse(
        status_code=status_code,
        content=jsonable_encoder(
            {
                "detail": detail,
                "correlation_id": getattr(
                    request.state,
                    "correlation_id",
                    "unavailable",
                ),
            }
        ),
        headers=headers,
    )


@app.exception_handler(AppError)
async def handle_app_error(request: Request, error: AppError):
    return _error_response(request, error.detail, error.status_code)


@app.exception_handler(StarletteHTTPException)
async def handle_http_exception(request: Request, error: StarletteHTTPException):
    return _error_response(
        request,
        error.detail,
        error.status_code,
        headers=error.headers,
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_error(
    request: Request,
    error: RequestValidationError,
):
    safe_errors = [
        {
            "loc": item["loc"],
            "msg": item["msg"],
            "type": item["type"],
        }
        for item in error.errors()
    ]
    return _error_response(request, safe_errors, status_code=422)


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, _: Exception):
    logger.exception(
        "Unhandled exception correlation_id=%s",
        getattr(request.state, "correlation_id", "unavailable"),
    )
    return _error_response(
        request,
        "Internal server error",
        status_code=500,
    )


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=[
        "X-Correlation-ID",
        "X-RateLimit-Limit",
        "X-RateLimit-Remaining",
        "Retry-After",
    ],
)


@app.get("/health")
def get_health() -> str:
    return "API is running"


@app.head("/health")
def head_health() -> Response:
    return Response(status_code=200)
