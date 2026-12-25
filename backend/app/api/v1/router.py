from fastapi import APIRouter

from app.api.v1 import routing, system, trips, vehicles

api_v1_router = APIRouter()
api_v1_router.include_router(system.router)
api_v1_router.include_router(vehicles.router)
api_v1_router.include_router(routing.router)
api_v1_router.include_router(trips.router)
