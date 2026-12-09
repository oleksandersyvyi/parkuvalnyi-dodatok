from fastapi import APIRouter

from app.api.admin import (
    admins,
    audit,
    auth,
    blacklist,
    catalog,
    clients,
    gate_requests,
    journal,
    presence,
    subscriptions,
)

router = APIRouter()
router.include_router(auth.router)
router.include_router(clients.router)
router.include_router(subscriptions.router)
router.include_router(catalog.router)
router.include_router(gate_requests.router)
router.include_router(journal.router)
router.include_router(blacklist.router)
router.include_router(presence.router)
router.include_router(admins.router)
router.include_router(audit.router)
