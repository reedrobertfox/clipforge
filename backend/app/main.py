from fastapi import FastAPI

from app.api.router import api_router
from app.core.config import get_settings
from app.db.base import Base
from app.db.session import engine
from app.middleware.admin_guard import AdminRouteMiddleware
from app.models import Clip, SystemSettings, User, Video  # noqa: F401


settings = get_settings()
app = FastAPI(title=settings.app_name)

# Middleware ensures /api/admin routes are always guarded, even if a route
# is accidentally added without an admin dependency.
app.add_middleware(AdminRouteMiddleware)
app.include_router(api_router, prefix=settings.api_prefix)


@app.on_event("startup")
def on_startup() -> None:
    # Step 2 uses create_all for immediate operability. Step 5 will run
    # migrations in containers for strict production lifecycle management.
    Base.metadata.create_all(bind=engine)


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}
