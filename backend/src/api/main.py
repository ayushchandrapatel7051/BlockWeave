"""
Main FastAPI application entry point.
"""
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from contextlib import asynccontextmanager
import time
from redis import Redis, RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from src.utils.config import settings
from src.utils.logger import logger
from src.database.session import engine, init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan events for startup and shutdown."""
    # Startup
    logger.info("Starting Blockchain Intelligence API...")
    logger.info(f"Environment: {settings.ENV}")
    logger.info(f"API Version: {settings.API_VERSION}")

    # Initialize database
    try:
        init_db()
        logger.info("Database initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize database: {e}")

    yield

    # Shutdown
    logger.info("Shutting down Blockchain Intelligence API...")


# Create FastAPI app
app = FastAPI(
    title="Blockchain Intelligence & VASP Attribution API",
    description="Automated attribution of unknown cryptocurrency wallets to VASPs",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Request timing middleware
@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    """Add processing time to response headers."""
    start_time = time.time()
    response = await call_next(request)
    process_time = time.time() - start_time
    response.headers["X-Process-Time"] = str(process_time)
    return response


# Exception handlers
@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Handle validation errors."""
    logger.error(f"Validation error: {exc}")
    return JSONResponse(
        status_code=422,
        content={
            "status": "error",
            "message": "Validation error",
            "details": exc.errors()
        }
    )


@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    """Handle general exceptions."""
    logger.error(f"Unhandled exception: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "status": "error",
            "message": "Internal server error",
            "details": str(exc) if settings.ENV == "development" else None
        }
    )


# Health check endpoint
@app.get("/", tags=["Health"])
async def root():
    """Root endpoint - health check."""
    return {
        "status": "healthy",
        "service": "Blockchain Intelligence API",
        "version": "1.0.0",
        "environment": settings.ENV
    }


@app.get("/health", tags=["Health"])
def health_check(response: Response):
    """Check API readiness and report whether the optional Redis cache is reachable."""
    database_ready = True
    cache_ready = True
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        database_ready = False
        response.status_code = 503
    try:
        with Redis.from_url(settings.REDIS_URL, socket_connect_timeout=1, socket_timeout=1) as cache:
            cache.ping()
    except (RedisError, ValueError):
        cache_ready = False

    return {
        "status": "healthy" if database_ready else "unavailable",
        "timestamp": time.time(),
        "services": {
            "api": "operational",
            "database": "operational" if database_ready else "unavailable",
            "cache": "operational" if cache_ready else "unavailable",
        }
    }


# API v1 routes
from src.api.routes import analysis, bigdata, cases, providers, search, watchlist

app.include_router(
    analysis.router,
    prefix=f"/api/{settings.API_VERSION}",
    tags=["Analysis"]
)

app.include_router(
    cases.router,
    prefix=f"/api/{settings.API_VERSION}",
    tags=["Cases"]
)

app.include_router(
    bigdata.router,
    prefix=f"/api/{settings.API_VERSION}",
    tags=["BigData & ML"]
)

app.include_router(search.router, prefix=f"/api/{settings.API_VERSION}", tags=["Search"])
app.include_router(providers.router, prefix=f"/api/{settings.API_VERSION}", tags=["Providers"])
app.include_router(watchlist.router, prefix=f"/api/{settings.API_VERSION}", tags=["Watchlist"])


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        "src.api.main:app",
        host=settings.API_HOST,
        port=settings.API_PORT,
        reload=settings.ENV == "development",
        log_level=settings.LOG_LEVEL.lower()
    )
