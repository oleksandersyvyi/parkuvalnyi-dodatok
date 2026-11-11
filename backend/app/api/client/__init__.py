from fastapi import APIRouter

from app.api.client import auth, gates, profile, subscriptions, vehicles

router = APIRouter()
router.include_router(auth.router)
router.include_router(profile.router)
router.include_router(vehicles.router)
router.include_router(subscriptions.router)
router.include_router(gates.router)
