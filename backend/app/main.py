from contextlib import asynccontextmanager
from fastapi import FastAPI, Response, status
from sqlalchemy import text

from backend.app.core.config import settings
from backend.app.core.database import async_session_factory, engine
from backend.app.core.errors import register_error_handlers
from backend.app.core.logging import get_logger, setup_logging
from backend.app.core.middleware import setup_middleware
from backend.app.modules.agents.routes import router as agents_router
from backend.app.modules.approvals.routes import router as approvals_router
from backend.app.modules.audit.routes import router as audit_router
from backend.app.modules.datasets.routes import router as datasets_router
from backend.app.modules.evaluations.routes import router as evaluations_router
from backend.app.modules.experiments.routes import router as experiments_router
from backend.app.modules.gateway.routes import router as gateway_router
from backend.app.modules.identity.routes import router as auth_router
from backend.app.modules.policy.routes import router as policy_router
from backend.app.modules.projects.routes import router as projects_router
from backend.app.modules.security.routes import router as security_router
from backend.app.modules.tools.routes import router as tools_router

setup_logging(settings.log_level)
logger = get_logger("main")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("app_startup", version=settings.version, env=settings.environment)
    yield
    logger.info("app_shutdown")
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.version,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    # Middleware & Error Handling
    setup_middleware(app)
    register_error_handlers(app)

    # Health & Version Endpoints
    @app.get("/health/live", tags=["health"])
    async def health_live() -> dict:
        return {"status": "ok"}

    @app.get("/health/ready", tags=["health"])
    async def health_ready(response: Response) -> dict:
        try:
            async with async_session_factory() as session:
                await session.execute(text("SELECT 1"))
            return {"status": "ready", "database": "connected"}
        except Exception as e:
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            logger.warning("database_readiness_failed", error=str(e))
            return {
                "status": "unready",
                "database": "disconnected",
                "error": str(e),
            }

    @app.get("/version", tags=["info"])
    async def get_version() -> dict:
        return {
            "app": settings.app_name,
            "version": settings.version,
            "phase": 7,
            "environment": settings.environment,
        }

    # API Routers (v1)
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(projects_router, prefix="/api/v1")
    app.include_router(agents_router, prefix="/api/v1")
    app.include_router(tools_router, prefix="/api/v1")
    app.include_router(gateway_router, prefix="/api/v1")
    app.include_router(policy_router, prefix="/api/v1")
    app.include_router(approvals_router, prefix="/api/v1")
    app.include_router(datasets_router, prefix="/api/v1")
    app.include_router(evaluations_router, prefix="/api/v1")
    app.include_router(experiments_router, prefix="/api/v1")
    app.include_router(security_router, prefix="/api/v1")
    app.include_router(audit_router, prefix="/api/v1")

    return app


app = create_app()
