from fastapi import APIRouter

from app.api.client import auth, gates, guests, profile, vehicles

router = APIRouter()
router.include_router(auth.router)
router.include_router(profile.router)
router.include_router(vehicles.router)
router.include_router(gates.router)
router.include_router(guests.router)
