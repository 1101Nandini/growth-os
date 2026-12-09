from fastapi import APIRouter
from app.api.v1.endpoints import (
    admin,
    approvals,
    auth,
    brand,
    campaigns,
    clients,
    digest,
    feedback,
    health,
    leads,
    observability,
    portal,
    workflows,
)

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(portal.router)
api_router.include_router(clients.router)
api_router.include_router(brand.router)
api_router.include_router(campaigns.router)
api_router.include_router(workflows.router)
api_router.include_router(approvals.router)
api_router.include_router(leads.router)
api_router.include_router(feedback.router)
api_router.include_router(digest.router)
api_router.include_router(observability.router)
api_router.include_router(admin.router)
