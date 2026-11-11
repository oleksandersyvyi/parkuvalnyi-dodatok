from fastapi import APIRouter

from app.api.admin import admins, audit, auth, catalog, clients, gate_requests, subscriptions

router = APIRouter()
router.include_router(auth.router)
router.include_router(clients.router)
router.include_router(subscriptions.router)
router.include_router(catalog.router)
router.include_router(gate_requests.router)
router.include_router(admins.router)
router.include_router(audit.router)
