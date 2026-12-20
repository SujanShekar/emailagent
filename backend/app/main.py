import asyncio
from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.base import BaseHTTPMiddleware
from fastapi.responses import JSONResponse

from app.api.routes_auth import router as auth_router
from app.api.routes_sync import router as sync_router
from app.api.routes_parse import router as parse_router
from app.api.routes_intelligence import router as intelligence_router
from app.api.routes_security import router as security_router
from app.api.routes_finance import router as finance_router
from app.auth.oauth import set_main_loop
from app.config import settings
from app.db.schema import init_db
from app.sync.scheduler import start_sync_scheduler, stop_sync_scheduler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

logger = logging.getLogger("payment_dashboard")


class HostOriginMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Allow preflight OPTIONS requests to proceed to CORS middleware
        if request.method == "OPTIONS":
            return await call_next(request)

        host = request.headers.get("host", "")
        origin = request.headers.get("origin")
        allowed_hosts = {"127.0.0.1", "localhost", "testserver", f"127.0.0.1:{settings.PORT}", f"localhost:{settings.PORT}"}
        if host and host not in allowed_hosts:
            return JSONResponse(status_code=403, content={"detail": "Invalid Host header"})
        if origin is not None and origin not in settings.CORS_ORIGINS:
            return JSONResponse(status_code=403, content={"detail": "Invalid Origin header"})

        # Protect against Cross-Site Request Forgery / Drive-by Localhost attacks
        # Any caller accessing internal /api endpoints (excluding docs and health) must present X-Requested-With
        path = request.url.path
        if path.startswith("/api") and path not in ("/api/health", "/api/auth/google/callback"):
            client_header = request.headers.get("X-Requested-With")
            if client_header != "EmailAgent":
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Forbidden: Missing or invalid X-Requested-With header"},
                )

        return await call_next(request)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Register the main running asyncio loop for thread-safe scheduling
    set_main_loop(asyncio.get_running_loop())
    logger.info("Initializing encrypted SQLCipher database on startup...")
    init_db()
    logger.info("Starting in-process sync scheduler...")
    start_sync_scheduler()
    yield
    logger.info("Stopping sync scheduler on shutdown...")
    stop_sync_scheduler()


app = FastAPI(
    title="Payment Dashboard API",
    description="Local-first personal finance and payment email dashboard backend",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(HostOriginMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(sync_router)
app.include_router(parse_router)
app.include_router(intelligence_router)
app.include_router(security_router)
app.include_router(finance_router)


@app.get("/api/health")
async def health_check():
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "environment": settings.APP_ENV,
    }


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=True,
    )
