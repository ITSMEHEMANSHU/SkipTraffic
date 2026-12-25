from __future__ import annotations

import json
import logging
from typing import Any

import httpx
from redis.asyncio import Redis

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class UpstashRedisClient:
    """Async cache client supporting standard Redis TLS URL or Upstash REST API.

    Fails open gracefully when Redis is unconfigured or unreachable so core routing
    continues operating while reporting cache status honestly.
    """

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._redis: Redis | None = None
        self._rest_url = self.settings.upstash_redis_rest_url.rstrip("/")
        self._rest_token = self.settings.upstash_redis_rest_token.strip()
        self._mode: str = "unconfigured"

        if self.settings.redis_url.strip():
            self._redis = Redis.from_url(
                self.settings.redis_url.strip(),
                decode_responses=True,
                socket_connect_timeout=5.0,
                socket_timeout=5.0,
            )
            self._mode = "redis_url"
        elif self._rest_url and self._rest_token:
            self._mode = "upstash_rest"

    @property
    def is_configured(self) -> bool:
        return self._mode != "unconfigured"

    @property
    def mode(self) -> str:
        return self._mode

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None

    async def get_json(self, key: str) -> dict[str, Any] | list[Any] | None:
        raw = await self.get(key)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("Corrupt JSON in Redis key %s", key)
            return None

    async def set_json(self, key: str, value: Any, ttl_seconds: int | None = None) -> bool:
        ttl = ttl_seconds if ttl_seconds is not None else self.settings.redis_default_ttl_seconds
        return await self.set(key, json.dumps(value, default=str), ttl_seconds=ttl)

    async def get(self, key: str) -> str | None:
        if not self.is_configured:
            return None
        try:
            if self._redis is not None:
                return await self._redis.get(key)
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    f"{self._rest_url}/get/{key}",
                    headers={"Authorization": f"Bearer {self._rest_token}"},
                )
                resp.raise_for_status()
                return resp.json().get("result")
        except Exception as exc:
            logger.warning("Redis GET failed for key %s: %s", key, exc)
            return None

    async def set(self, key: str, value: str, ttl_seconds: int = 300) -> bool:
        if not self.is_configured:
            return False
        try:
            if self._redis is not None:
                await self._redis.set(key, value, ex=ttl_seconds)
                return True
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    f"{self._rest_url}",
                    headers={"Authorization": f"Bearer {self._rest_token}"},
                    json=["SET", key, value, "EX", ttl_seconds],
                )
                resp.raise_for_status()
                return True
        except Exception as exc:
            logger.warning("Redis SET failed for key %s: %s", key, exc)
            return False

    async def delete(self, key: str) -> bool:
        if not self.is_configured:
            return False
        try:
            if self._redis is not None:
                await self._redis.delete(key)
                return True
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.post(
                    f"{self._rest_url}",
                    headers={"Authorization": f"Bearer {self._rest_token}"},
                    json=["DEL", key],
                )
                resp.raise_for_status()
                return True
        except Exception as exc:
            logger.warning("Redis DELETE failed for key %s: %s", key, exc)
            return False

    async def health_check(self) -> dict[str, Any]:
        if not self.is_configured:
            return {
                "status": "not_configured",
                "mode": self._mode,
                "detail": "Set REDIS_URL or UPSTASH_REDIS_REST_URL + UPSTASH_REDIS_REST_TOKEN.",
            }
        try:
            if self._redis is not None:
                pong = await self._redis.ping()
                return {"status": "healthy" if pong else "unavailable", "mode": self._mode}
            async with httpx.AsyncClient(timeout=5.0) as client:
                resp = await client.get(
                    f"{self._rest_url}/ping",
                    headers={"Authorization": f"Bearer {self._rest_token}"},
                )
                resp.raise_for_status()
                result = resp.json().get("result")
                return {"status": "healthy" if result == "PONG" else "unavailable", "mode": self._mode}
        except Exception as exc:
            return {"status": "unavailable", "mode": self._mode, "detail": str(exc)}
