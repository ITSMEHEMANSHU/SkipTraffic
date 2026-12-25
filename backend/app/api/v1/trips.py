from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.core.database import get_session_factory
from app.core.security import AuthenticatedUser, get_current_user
from app.schemas.trip import (
    TripEndRequest,
    TripLocationUpdateRequest,
    TripLocationUpdateResponse,
    TripRerouteRequest,
    TripRerouteResponse,
    TripStartRequest,
    TripStateResponse,
)
from app.services.navigation.service import TripNavigationService

router = APIRouter(prefix="/trips", tags=["trips"])


def get_navigation_service() -> TripNavigationService:
    return TripNavigationService()


@router.post("/start", response_model=TripStateResponse)
async def start_trip(
    payload: TripStartRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    nav: Annotated[TripNavigationService, Depends(get_navigation_service)],
) -> TripStateResponse:
    factory = get_session_factory()
    if factory is not None:
        async with factory() as session:
            return await nav.start_trip(
                user_id=user.user_id, email=user.email, req=payload, session=session
            )
    return await nav.start_trip(user_id=user.user_id, email=user.email, req=payload)


@router.get("/active", response_model=TripStateResponse | None)
async def get_active_trip(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    nav: Annotated[TripNavigationService, Depends(get_navigation_service)],
) -> TripStateResponse | None:
    return await nav.get_active_trip(user.user_id)


@router.post("/location", response_model=TripLocationUpdateResponse)
async def update_trip_location(
    payload: TripLocationUpdateRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    nav: Annotated[TripNavigationService, Depends(get_navigation_service)],
) -> TripLocationUpdateResponse:
    factory = get_session_factory()
    if factory is not None:
        async with factory() as session:
            return await nav.update_location(user_id=user.user_id, req=payload, session=session)
    return await nav.update_location(user_id=user.user_id, req=payload)


@router.post("/reroute", response_model=TripRerouteResponse)
async def reroute_trip(
    payload: TripRerouteRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    nav: Annotated[TripNavigationService, Depends(get_navigation_service)],
) -> TripRerouteResponse:
    factory = get_session_factory()
    if factory is not None:
        async with factory() as session:
            return await nav.reroute_trip(user_id=user.user_id, req=payload, session=session)
    return await nav.reroute_trip(user_id=user.user_id, req=payload)


@router.post("/end", response_model=TripStateResponse)
async def end_trip(
    payload: TripEndRequest,
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    nav: Annotated[TripNavigationService, Depends(get_navigation_service)],
) -> TripStateResponse:
    factory = get_session_factory()
    if factory is not None:
        async with factory() as session:
            return await nav.end_trip(user_id=user.user_id, req=payload, session=session)
    return await nav.end_trip(user_id=user.user_id, req=payload)


@router.get("/history", response_model=list[TripStateResponse])
async def trip_history(
    user: Annotated[AuthenticatedUser, Depends(get_current_user)],
    nav: Annotated[TripNavigationService, Depends(get_navigation_service)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> list[TripStateResponse]:
    factory = get_session_factory()
    if factory is not None:
        async with factory() as session:
            return await nav.get_history(user_id=user.user_id, session=session, limit=limit)
    return []
