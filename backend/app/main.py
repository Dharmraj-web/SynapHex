import asyncio
from contextlib import asynccontextmanager
import logging
import uuid

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.v1.auth import router as auth_router
from app.api.v1.documents import router as documents_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.profile import router as profile_router
from app.api.v1.projects import cancel_project, router as projects_router
from app.core.config import settings
from app.core.database import get_db, warm_db_pool
from app.core.rate_limiter import RateLimitMiddleware
from app.core.runtime_state import close_async_redis, is_redis_configured
from app.models.user import User
from app.schemas.project import ProjectRunResponse

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings.validate_security_settings()
    if is_redis_configured():
        logger.info("Synaphex shared state: Redis enabled for SSE tickets and rate limiting.")
    else:
        logger.info(
            "Synaphex shared state: REDIS_URL not set; using in-memory SSE tickets and rate limiting (single-worker dev mode)."
        )
    await asyncio.to_thread(warm_db_pool)
    yield
    await close_async_redis()


app = FastAPI(title=settings.APP_NAME, version="0.2.0", lifespan=lifespan)

app.add_middleware(RateLimitMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router, prefix="/api/v1/auth", tags=["auth"])
app.include_router(projects_router, prefix="/api/v1/projects", tags=["projects"])
app.include_router(documents_router, prefix="/api/v1/documents", tags=["documents"])
app.include_router(notifications_router, prefix="/api/v1/notifications", tags=["notifications"])
app.include_router(profile_router, prefix="/api/v1/profile", tags=["profile"])


@app.post(
    "/api/v1/research/{project_id}/cancel",
    response_model=ProjectRunResponse,
    tags=["projects"],
)
def cancel_research_alias(
    project_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ProjectRunResponse:
    """Alias route for cancelling an active research session."""
    return cancel_project(project_id=project_id, current_user=current_user, db=db)


@app.get("/health", tags=["health"])
def health_check() -> dict[str, str]:
    """Return service liveness metadata immediately with zero DB work."""
    return {
        "status": "ok",
        "service": "synaphex-api",
        "environment": settings.ENVIRONMENT,
        "shared_state": "redis" if is_redis_configured() else "memory",
    }
