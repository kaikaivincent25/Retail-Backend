import asyncio
import logging
import secrets

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.routes import (
    audit,
    accounting,
    ai,
    auth,
    billing,
    platform,
    cash_sessions,
    dashboard,
    customers,
    expenses,
    health,
    inventory,
    products,
    public_catalog,
    customer_orders,
    reports,
    sales,
    shop,
    users,
    variants,
)
from app.core.config import settings
from app.core.database import SessionLocal
from app.core.rate_limit import rate_limiter
from app.services.cash_sessions import auto_close_expired_sessions

logger = logging.getLogger(__name__)
cash_session_auto_close_task: asyncio.Task | None = None
CASH_SESSION_WORKER_LOCK_ID = 8_471_203


def _auto_close_expired_cash_sessions() -> int:
    with SessionLocal() as db:
        # PostgreSQL advisory locks coordinate this worker across all web
        # instances. SQLite/local test runs remain single-process and do not
        # need a distributed lock.
        if db.get_bind().dialect.name == "postgresql":
            acquired = db.scalar(
                text("SELECT pg_try_advisory_lock(:lock_id)"),
                {"lock_id": CASH_SESSION_WORKER_LOCK_ID},
            )
            if not acquired:
                return 0
            try:
                return auto_close_expired_sessions(db)
            finally:
                db.execute(
                    text("SELECT pg_advisory_unlock(:lock_id)"),
                    {"lock_id": CASH_SESSION_WORKER_LOCK_ID},
                )
        return auto_close_expired_sessions(db)


async def _cash_session_auto_close_worker() -> None:
    while True:
        try:
            closed_count = await asyncio.to_thread(_auto_close_expired_cash_sessions)
            if closed_count:
                logger.info("Automatically closed %s expired cash session(s)", closed_count)
        except Exception:
            logger.exception("Automatic cash session closing failed")
        await asyncio.sleep(30)


is_production = settings.ENVIRONMENT.lower() in {"production", "prod"}
app = FastAPI(
    title=settings.APP_NAME,
    docs_url=None if is_production else "/docs",
    redoc_url=None if is_production else "/redoc",
    openapi_url=None if is_production else "/openapi.json",
)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    error_id = secrets.token_hex(8)
    logger.exception(
        "Unhandled request error [%s]: %s %s",
        error_id,
        request.method,
        request.url.path,
        exc_info=exc,
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "An unexpected server error occurred.", "error_id": error_id},
    )


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    rate_limit = _rate_limit_for_request(request)
    if rate_limit is not None:
        endpoint, limit, window_seconds = rate_limit
        client_host = request.client.host if request.client else "unknown"
        retry_after = rate_limiter.retry_after(
            f"{client_host}:{endpoint}",
            limit=limit,
            window_seconds=window_seconds,
        )
        if retry_after is not None:
            response = JSONResponse(
                status_code=429,
                content={"detail": "Too many requests. Please try again later."},
                headers={"Retry-After": str(retry_after)},
            )
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Cache-Control", "no-store")
            return response
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.url.path.startswith(("/auth", "/platform/auth", "/public/orders")):
        response.headers.setdefault("Cache-Control", "no-store")
    if settings.ENVIRONMENT.lower() in {"production", "prod"} and request.url.scheme == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


def _rate_limit_for_request(request: Request) -> tuple[str, int, int] | None:
    path = request.url.path
    method = request.method.upper()
    if path == "/auth/login" and method == "POST":
        return ("auth-login", 10, 300)
    if path == "/auth/signup" and method == "POST":
        return ("auth-signup", 5, 3600)
    if path.startswith("/public/shops/") and path.endswith("/orders") and method == "POST":
        return ("public-order-create", 20, 600)
    if path.startswith("/public/orders/") and method == "POST":
        return ("public-order-mutation", 10, 600)
    return None

@app.on_event("startup")
def startup() -> None:
    global cash_session_auto_close_task
    if settings.ENVIRONMENT.lower() != "test":
        cash_session_auto_close_task = asyncio.create_task(
            _cash_session_auto_close_worker()
        )


@app.on_event("shutdown")
async def shutdown() -> None:
    if cash_session_auto_close_task is not None:
        cash_session_auto_close_task.cancel()
        try:
            await cash_session_auto_close_task
        except asyncio.CancelledError:
            pass


configured_origins = [
    origin.strip().rstrip("/")
    for origin in settings.CORS_ORIGINS.split(",")
    if origin.strip()
]
# Keep the deployed frontend allowed even when Render has an incomplete
# CORS_ORIGINS environment variable. Additional origins can still be supplied
# through CORS_ORIGINS for local development or other approved deployments.
origins = sorted(
    set(configured_origins)
    | {"https://retailshop-information-system.vercel.app"}
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)
app.include_router(health.router)
app.include_router(audit.router)
app.include_router(accounting.router)
app.include_router(ai.router)
app.include_router(inventory.router)
app.include_router(variants.router)
app.include_router(auth.router)
app.include_router(billing.router)
app.include_router(platform.router)
app.include_router(expenses.router)
app.include_router(products.router)
app.include_router(public_catalog.router)
app.include_router(customer_orders.public_router)
app.include_router(customer_orders.private_router)
app.include_router(sales.router)
app.include_router(cash_sessions.router)
app.include_router(customers.router)
app.include_router(users.router)
app.include_router(dashboard.router)
app.include_router(reports.router)
app.include_router(shop.router)
