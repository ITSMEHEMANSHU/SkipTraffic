from __future__ import annotations

from typing import Any

from app.core.config import Settings, get_settings
from app.core.database import check_database_health


class SupabaseIntegration:
    """Reports Supabase PostgreSQL/PostGIS and Auth configuration & health."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()

    async def health_check(self) -> dict[str, Any]:
        db_health = await check_database_health()
        return {
            "database": db_health,
            "auth": {
                "configured": self.settings.is_supabase_auth_configured,
                "required": self.settings.supabase_auth_required,
                "url_set": bool(self.settings.supabase_url.strip()),
            },
        }
