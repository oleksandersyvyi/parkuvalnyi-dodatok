from fastapi import APIRouter

from app.api.device import plates

router = APIRouter()
router.include_router(plates.router)
