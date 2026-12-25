from __future__ import annotations

from functools import lru_cache
from typing import List

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed application settings loaded from environment variables or .env file."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Application
    app_name: str = "SkipTraffic"
    app_env: str = "development"
    app_debug: bool = False
    api_v1_prefix: str = "/api/v1"
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:8000"

    # Security / Supabase Auth
    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""
    supabase_jwt_audience: str = "authenticated"
    supabase_auth_required: bool = False

    # Database (Supabase PostgreSQL + PostGIS)
    database_url: str = ""
    db_pool_size: int = 5
    db_max_overflow: int = 10
    db_echo: bool = False

    # Redis (Upstash)
    redis_url: str = ""
    upstash_redis_rest_url: str = ""
    upstash_redis_rest_token: str = ""
    redis_default_ttl_seconds: int = 300
    redis_traffic_ttl_seconds: int = 180
    redis_station_ttl_seconds: int = 3600
    redis_route_ttl_seconds: int = 600
    redis_active_trip_ttl_seconds: int = 14400

    # External Geospatial & Traffic Services
    valhalla_url: str = "http://localhost:8002"
    valhalla_timeout_seconds: float = 15.0

    photon_url: str = "https://photon.komoot.io"
    photon_timeout_seconds: float = 10.0

    overpass_url: str = "https://overpass-api.de/api/interpreter"
    overpass_timeout_seconds: float = 25.0
    overpass_user_agent: str = "SkipTraffic/1.0 (energy-aware routing backend)"

    open_charge_map_api_key: str = ""
    open_charge_map_url: str = "https://api.openchargemap.io/v3/poi"
    open_charge_map_timeout_seconds: float = 15.0

    tomtom_api_key: str = ""
    tomtom_base_url: str = "https://api.tomtom.com"
    tomtom_timeout_seconds: float = 10.0

    # HTTP Client Resilience
    http_max_retries: int = 2
    http_retry_backoff_seconds: float = 0.5
    health_check_timeout_seconds: float = Field(default=6.0, gt=0.5, le=30.0)

    # ML Settings
    ml_enabled: bool = False
    ml_model_dir: str = "../ml/models"
    ml_energy_model_version: str = ""

    # Default Pune Geographic Bounds
    default_city: str = "Pune"
    default_bbox_min_lat: float = Field(default=18.35, ge=-90.0, le=90.0)
    default_bbox_min_lon: float = Field(default=73.65, ge=-180.0, le=180.0)
    default_bbox_max_lat: float = Field(default=18.75, ge=-90.0, le=90.0)
    default_bbox_max_lon: float = Field(default=74.05, ge=-180.0, le=180.0)

    @field_validator("database_url", mode="before")
    @classmethod
    def normalize_database_url(cls, value: str) -> str:
        if not value:
            return ""
        # Ensure psycopg3 driver is used with SQLAlchemy when plain postgres:// is passed
        if value.startswith("postgres://"):
            return value.replace("postgres://", "postgresql+psycopg://", 1)
        if value.startswith("postgresql://"):
            return value.replace("postgresql://", "postgresql+psycopg://", 1)
        return value

    @property
    def cors_origin_list(self) -> List[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_database_configured(self) -> bool:
        return bool(self.database_url.strip())

    @property
    def is_redis_configured(self) -> bool:
        return bool(
            self.redis_url.strip()
            or (self.upstash_redis_rest_url.strip() and self.upstash_redis_rest_token.strip())
        )

    @property
    def is_tomtom_configured(self) -> bool:
        return bool(self.tomtom_api_key.strip())

    @property
    def is_open_charge_map_configured(self) -> bool:
        return bool(self.open_charge_map_api_key.strip())

    @property
    def is_supabase_auth_configured(self) -> bool:
        return bool(self.supabase_jwt_secret.strip())


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
