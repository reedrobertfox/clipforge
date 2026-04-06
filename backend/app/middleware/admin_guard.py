from collections.abc import Callable

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response

from app.db.session import SessionLocal
from app.models.user import User
from app.core.config import get_settings
from app.services.security import decode_access_token


class AdminRouteMiddleware(BaseHTTPMiddleware):
    """
    Protect /api/admin/* routes centrally.

    This keeps route handlers focused on business logic while enforcing
    access control for all admin URLs in one place.
    """

    async def dispatch(self, request: Request, call_next: Callable[[Request], Response]) -> Response:
        settings = get_settings()
        admin_prefix = f"{settings.api_prefix}/admin"
        if not request.url.path.startswith(admin_prefix):
            return await call_next(request)

        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return JSONResponse(status_code=401, content={"detail": "Authentication required"})

        token = auth_header.split(" ", 1)[1]
        user_id = decode_access_token(token)
        if user_id is None:
            return JSONResponse(status_code=401, content={"detail": "Invalid or expired token"})

        db = SessionLocal()
        try:
            try:
                parsed_user_id = int(user_id)
            except (TypeError, ValueError):
                return JSONResponse(status_code=401, content={"detail": "Invalid token subject"})

            user = db.get(User, parsed_user_id)
            if user is None:
                return JSONResponse(status_code=401, content={"detail": "User not found"})
            if not user.is_admin:
                return JSONResponse(status_code=403, content={"detail": "Admin privileges required"})
        finally:
            db.close()

        return await call_next(request)
