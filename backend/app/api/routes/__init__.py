from app.api.routes.admin import router as admin_router
from app.api.routes.auth import router as auth_router
from app.api.routes.videos import router as videos_router

__all__ = ["auth_router", "admin_router", "videos_router"]
