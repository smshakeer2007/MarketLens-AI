import datetime
import logging
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.app.api.v1.router import api_router
from backend.app.core.config import settings
from backend.app.core.observability import (
    configure_logging,
    get_git_commit_short,
    log_startup_config,
    request_id_var,
)
from backend.app.core.rate_limit import global_rate_limiter
from backend.app.core.security import require_access_key
from backend.app.db.database import AsyncSessionLocal, check_db_ready, get_db_stats, init_db
from backend.app.services.alert_service import alert_service
from backend.app.services.data_service import data_service

configure_logging()
logger = logging.getLogger("marketlens")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Initializing MarketLens AI database tables and migrations...")
    schema_ver = await init_db()
    alert_service.start_scheduler()
    log_startup_config(logger)
    logger.info("MarketLens AI backend initialized (schema_version=v%d).", schema_ver)
    yield
    await alert_service.stop_scheduler()
    logger.info("MarketLens AI backend shutting down.")


app = FastAPI(
    title=settings.PROJECT_NAME,
    description=(
        "MarketLens AI Backend Engine: Quantitative stock analysis, trend classification, "
        "reproducible ML forecasting, and grounded analytical insights. "
        "Strictly educational and analytical tool, not financial advice."
    ),
    version=settings.APP_VERSION,
    lifespan=lifespan,
)


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    if fwd:
        return fwd.split(",")[0].strip()
    if request.client and request.client.host:
        return request.client.host
    return "127.0.0.1"


@app.middleware("http")
async def request_id_and_rate_limit_middleware(request: Request, call_next):
    req_id = (request.headers.get("x-request-id") or "").strip() or uuid.uuid4().hex[:12]
    token = request_id_var.set(req_id)
    try:
        # Skip rate limiting for CORS preflight OPTIONS and liveness/readiness probes
        if request.method != "OPTIONS":
            allowed, retry_after, reason = global_rate_limiter.check(
                _client_ip(request), request.url.path
            )
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    content={"detail": reason, "request_id": req_id},
                    headers={"Retry-After": str(retry_after), "X-Request-ID": req_id},
                )
        response = await call_next(request)
        response.headers["X-Request-ID"] = req_id
        return response
    finally:
        request_id_var.reset(token)


# Locked-down CORS Middleware (explicit origins; wildcard stripped in production)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.get_effective_cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-Access-Key", "X-Request-ID", "Authorization"],
    expose_headers=["X-Request-ID", "Retry-After", "Content-Disposition"],
)

# Attach API Router
app.include_router(api_router, prefix=settings.API_V1_PREFIX)


@app.get("/", tags=["Health & Status"], summary="API Root")
async def root():
    return {
        "app": settings.PROJECT_NAME,
        "status": "online",
        "api_docs": "/docs",
        "version": settings.APP_VERSION,
        "disclaimer": settings.LEGAL_DISCLAIMER,
    }


@app.get("/health", tags=["Health & Status"], summary="Cheap Liveness Probe")
async def health_check():
    return {
        "status": "healthy",
        "timestamp": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


@app.get("/health/ready", tags=["Health & Status"], summary="Readiness Probe (DB & Scheduler)")
async def readiness_check():
    db_ok = await check_db_ready()
    payload = {
        "status": "ready" if db_ok else "not_ready",
        "database_reachable": db_ok,
        "scheduler_enabled": settings.ALERTS_SCHEDULER_ENABLED,
        "scheduler_running": alert_service.is_running,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=payload)


@app.get(
    f"{settings.API_V1_PREFIX}/admin/status",
    tags=["Health & Status"],
    summary="Protected Admin & System Observability Status",
    dependencies=[Depends(require_access_key)],
)
async def admin_status():
    from sqlalchemy import func, select
    from backend.app.db.models import ScreenerSnapshot

    db_stats = await get_db_stats()
    snapshot_age_hours: float | None = None
    snapshot_updated_at: str | None = None
    try:
        async with AsyncSessionLocal() as db:
            res = await db.execute(select(func.max(ScreenerSnapshot.updated_at)))
            max_dt = res.scalar_one_or_none()
            if max_dt is not None:
                now_naive = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
                snapshot_age_hours = round((now_naive - max_dt).total_seconds() / 3600.0, 2)
                snapshot_updated_at = max_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        pass

    return {
        "app": settings.PROJECT_NAME,
        "version": settings.APP_VERSION,
        "git_commit": get_git_commit_short(),
        "environment": settings.ENVIRONMENT,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "provider_health": data_service.get_provider_health(),
        "scheduler": {
            "enabled": settings.ALERTS_SCHEDULER_ENABLED,
            "running": alert_service.is_running,
            "check_interval_minutes": settings.ALERTS_CHECK_INTERVAL_MINUTES,
            "last_cycle_at": alert_service._last_cycle_at.strftime("%Y-%m-%dT%H:%M:%SZ") if alert_service._last_cycle_at else None,
            "last_cycle_alerts_checked": alert_service._last_cycle_alerts_checked,
            "last_cycle_events_created": alert_service._last_cycle_events_created,
        },
        "screener_snapshot": {
            "latest_updated_at": snapshot_updated_at,
            "age_hours": snapshot_age_hours,
        },
        "database": db_stats,
    }
