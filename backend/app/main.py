from __future__ import annotations

import asyncio
import logging
import sys
from contextlib import asynccontextmanager

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.database import close_database, init_database
from app.core.exceptions import SkipTrafficError
from app.core.logging import configure_logging

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("Starting %s backend (env=%s)", settings.app_name, settings.app_env)
    init_database(settings)
    yield
    await close_database()
    logger.info("Stopped %s backend", settings.app_name)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="SkipTraffic API",
        version="0.1.0",
        description=(
            "Energy-aware route planning, automatic fuel/charging stop optimisation, "
            "traffic intelligence, and dynamic navigation backend for petrol and EV vehicles."
        ),
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list or ["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(SkipTrafficError)
    async def skiptraffic_error_handler(_: Request, exc: SkipTrafficError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
            },
        )

    @app.get("/", tags=["root"])
    async def root() -> dict:
        return {
            "service": settings.app_name,
            "version": "0.1.0",
            "api_prefix": settings.api_v1_prefix,
            "docs": "/docs",
        }

    @app.get("/health", tags=["health"])
    async def root_health() -> dict:
        return {"status": "ok", "service": settings.app_name}

    app.include_router(api_v1_router, prefix=settings.api_v1_prefix)
    return app


app = create_app()
