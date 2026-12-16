from fastapi import APIRouter
from pydantic import BaseModel

from app.api.routes.chat import chat_router
from app.api.routes.conversations import conversations_router
from app.api.routes.demo import demo_router
from app.api.routes.drive_sync import drive_sync_router
from app.api.routes.evaluations import evaluations_router
from app.api.routes.google_auth import google_auth_router
from app.api.routes.google_drive import google_drive_router
from app.api.routes.search import search_router
from app.api.routes.viewer import viewer_router


class ApiInfo(BaseModel):
    name: str
    version: str


class HealthStatus(BaseModel):
    status: str


api_router = APIRouter()
api_router.include_router(google_auth_router)
api_router.include_router(google_drive_router)
api_router.include_router(drive_sync_router)
api_router.include_router(chat_router)
api_router.include_router(conversations_router)
api_router.include_router(demo_router)
api_router.include_router(search_router)
api_router.include_router(evaluations_router)
api_router.include_router(viewer_router)


@api_router.get("/health", response_model=HealthStatus, summary="Check application health")
async def get_health() -> HealthStatus:
    return HealthStatus(status="ok")


@api_router.get("/", response_model=ApiInfo, summary="Get API information")
async def get_api_info() -> ApiInfo:
    return ApiInfo(
        name="Private Knowledge Worker API",
        version="1.0.0",
    )
