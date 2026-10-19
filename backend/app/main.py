from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes_auth import router as auth_router
from app.api.routes_sync import router as sync_router
from app.api.routes_parse import router as parse_router
from app.config import settings
from app.db.schema import init_db
from app.sync.scheduler import start_sync_scheduler, stop_sync_scheduler

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

logger = logging.getLogger("payment_dashboard")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup: Initialize encrypted database and in-process scheduler
    logger.info("Initializing encrypted SQLCipher database on startup...")
    init_db()
    logger.info("Starting in-process sync scheduler...")
    start_sync_scheduler()

    yield

    # Shutdown: Stop scheduler cleanly
    logger.info("Stopping sync scheduler on shutdown...")
    stop_sync_scheduler()


app = FastAPI(
    title="Payment Dashboard API",
    description="Local-first personal finance and payment email dashboard backend",
    version="0.1.0",
    lifespan=lifespan,
)

# Strict CORS configuration for local dashboard access
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register routes
app.include_router(auth_router)
app.include_router(sync_router)
app.include_router(parse_router)


@app.get("/api/health")
async def health_check():
    return {
        "status": "healthy",
        "app": settings.APP_NAME,
        "environment": settings.APP_ENV,
    }


if __name__ == "__main__":
    import uvicorn

    # Strict binding to 127.0.0.1 (never 0.0.0.0) per architectural constraints
    uvicorn.run(
        "app.main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=True,
    )
