from fastapi import APIRouter

from app.api.v1.endpoints import (
    audit,
    auth,
    camera,
    health,
    location,
    reports,
    security,
    sessions,
    system,
    users,
)

api_router = APIRouter()
api_router.include_router(health.router, prefix="/health", tags=["Health"])
api_router.include_router(system.router, prefix="/system", tags=["System"])
api_router.include_router(auth.router, prefix="/auth", tags=["Authentication"])
api_router.include_router(users.router, prefix="/users", tags=["Users"])
api_router.include_router(sessions.router, prefix="/sessions", tags=["Testing Sessions"])
api_router.include_router(camera.router, prefix="/camera", tags=["Camera Permission"])
api_router.include_router(location.router, prefix="/location", tags=["Location Permission"])
api_router.include_router(audit.router, prefix="/audit", tags=["Audit Logs"])
api_router.include_router(security.router, prefix="/security", tags=["Security Events"])
api_router.include_router(reports.router, prefix="/reports", tags=["Reports"])
