from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db_session
from app.core.exceptions import ValidationError
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.vehicle import VehicleCreate, VehicleResponse, VehicleUpdate
from app.services.vehicles.service import VehicleService, vehicle_to_response

router = APIRouter(prefix="/vehicles", tags=["vehicles"])


@router.post("", response_model=VehicleResponse, status_code=status.HTTP_201_CREATED)
async def create_vehicle(
    payload: VehicleCreate,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> VehicleResponse:
    vehicle = await VehicleService(session).create_vehicle(UUID(user.user_id), user.email, payload)
    return vehicle_to_response(vehicle)


@router.get("", response_model=list[VehicleResponse])
async def list_vehicles(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> list[VehicleResponse]:
    vehicles = await VehicleService(session).list_vehicles(UUID(user.user_id))
    return [vehicle_to_response(v) for v in vehicles]


@router.get("/{vehicle_id}", response_model=VehicleResponse)
async def get_vehicle(
    vehicle_id: UUID,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> VehicleResponse:
    vehicle = await VehicleService(session).get_vehicle(UUID(user.user_id), vehicle_id)
    return vehicle_to_response(vehicle)


@router.put("/{vehicle_id}", response_model=VehicleResponse)
async def update_vehicle(
    vehicle_id: UUID,
    payload: VehicleUpdate,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> VehicleResponse:
    try:
        vehicle = await VehicleService(session).update_vehicle(UUID(user.user_id), vehicle_id, payload)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    return vehicle_to_response(vehicle)


@router.delete("/{vehicle_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_vehicle(
    vehicle_id: UUID,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    await VehicleService(session).delete_vehicle(UUID(user.user_id), vehicle_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
