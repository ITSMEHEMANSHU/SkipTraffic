from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.api.v1.system import get_integration_health_service
from app.core.config import Settings
from app.integrations.tomtom.client import TomTomFlowObservation
from app.main import create_app
from app.services.health import IntegrationHealthService


class _FakeResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class _FakeConn:
    def __init__(self, *, pg_val=1, postgis_ver="3.4.2", wkt="POINT(73.8567 18.5204)", delay=0.0, fail=False):
        self.pg_val = pg_val
        self.postgis_ver = postgis_ver
        self.wkt = wkt
        self.delay = delay
        self.fail = fail

    async def __aenter__(self):
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("postgresql://secret_user:super_secret_pw@db.internal:5432/postgres")
        return self

    async def __aexit__(self, *_args):
        return False

    async def execute(self, stmt):
        sql = str(stmt)
        if self.delay:
            await asyncio.sleep(self.delay)
        if "SELECT 1" in sql:
            return _FakeResult(self.pg_val)
        if "pg_extension" in sql:
            return _FakeResult(self.postgis_ver)
        if "ST_AsText" in sql:
            return _FakeResult(self.wkt)
        return _FakeResult(None)


class _FakeEngine:
    def __init__(self, **conn_kwargs):
        self.conn_kwargs = conn_kwargs

    def connect(self):
        return _FakeConn(**self.conn_kwargs)


class _FakeRedis:
    def __init__(
        self,
        *,
        configured=True,
        mode="redis_url",
        set_ok=True,
        mismatch=False,
        delay=0.0,
        fail=False,
    ):
        self.is_configured = configured
        self.mode = mode
        self.set_ok = set_ok
        self.mismatch = mismatch
        self.delay = delay
        self.fail = fail
        self.store: dict[str, str] = {}
        self.deleted_keys: list[str] = []

    async def set(self, key: str, value: str, ttl_seconds: int = 30) -> bool:
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("redis_secret_token_leaked")
        if not self.set_ok:
            return False
        self.store[key] = value
        return True

    async def get(self, key: str) -> str | None:
        if self.mismatch:
            return "wrong-value"
        return self.store.get(key)

    async def delete(self, key: str) -> bool:
        self.deleted_keys.append(key)
        self.store.pop(key, None)
        return True

    async def close(self) -> None:
        return None


class _FakeValhalla:
    def __init__(self, *, healthy=True, delay=0.0, fail=False):
        self.healthy = healthy
        self.delay = delay
        self.fail = fail

    async def health_check(self):
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("valhalla boom")
        return {"status": "healthy", "version": "3.5.1"} if self.healthy else {"status": "unavailable"}


class _FakeTomTom:
    def __init__(self, *, configured=True, speed=24.0, free_flow=40.0, delay=0.0, fail=False):
        self.is_configured = configured
        self.speed = speed
        self.free_flow = free_flow
        self.delay = delay
        self.fail = fail

    async def get_flow_segment(self, lat: float, lon: float):
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("tomtom_api_key=SECRET123")
        return TomTomFlowObservation(
            latitude=lat,
            longitude=lon,
            current_speed_kmh=self.speed,
            free_flow_speed_kmh=self.free_flow,
            congestion_ratio=0.6,
        )


class _FakePhoton:
    def __init__(self, *, count=1, delay=0.0, fail=False):
        self.count = count
        self.delay = delay
        self.fail = fail

    async def search(self, query: str, limit: int = 1):
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("photon failure")
        return [SimpleNamespace(name="Shivajinagar")] * self.count


class _FakeOverpass:
    def __init__(self, *, healthy=True, delay=0.0, fail=False):
        self.healthy = healthy
        self.delay = delay
        self.fail = fail

    async def health_check(self):
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.fail:
            raise RuntimeError("overpass failure")
        return {"status": "healthy"} if self.healthy else {"status": "unavailable"}


def _base_settings(**overrides) -> Settings:
    defaults = {
        "database_url": "",
        "redis_url": "",
        "upstash_redis_rest_url": "",
        "upstash_redis_rest_token": "",
        "tomtom_api_key": "",
        "health_check_timeout_seconds": 1.0,
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.mark.asyncio
async def test_all_integrations_healthy_and_redis_cleans_up_key():
    fake_redis = _FakeRedis(configured=True)
    svc = IntegrationHealthService(
        settings=_base_settings(health_check_timeout_seconds=2.0),
        engine=_FakeEngine(),  # type: ignore[arg-type]
        redis_client=fake_redis,  # type: ignore[arg-type]
        valhalla_client=_FakeValhalla(healthy=True),  # type: ignore[arg-type]
        tomtom_client=_FakeTomTom(configured=True),  # type: ignore[arg-type]
        photon_client=_FakePhoton(count=1),  # type: ignore[arg-type]
        overpass_client=_FakeOverpass(healthy=True),  # type: ignore[arg-type]
    )
    report = await svc.check_all()

    assert report.overall_status == "healthy"
    assert report.summary.total == 8
    assert report.summary.healthy == 8
    assert report.summary.unhealthy == 0
    assert report.summary.not_configured == 0
    assert report.summary.timeout == 0
    assert len(fake_redis.deleted_keys) == 1
    assert fake_redis.store == {}


@pytest.mark.asyncio
async def test_missing_credentials_report_not_configured_not_unhealthy():
    svc = IntegrationHealthService(
        settings=_base_settings(),
        engine=None,
        use_global_engine=False,
        redis_client=_FakeRedis(configured=False, mode="unconfigured"),  # type: ignore[arg-type]
        valhalla_client=_FakeValhalla(healthy=True),  # type: ignore[arg-type]
        tomtom_client=_FakeTomTom(configured=False),  # type: ignore[arg-type]
        photon_client=_FakePhoton(count=1),  # type: ignore[arg-type]
        overpass_client=_FakeOverpass(healthy=True),  # type: ignore[arg-type]
    )
    report = await svc.check_all()

    assert report.overall_status == "degraded"
    assert report.integrations["supabase_postgres"].status == "not_configured"
    assert report.integrations["postgis"].status == "not_configured"
    assert report.integrations["upstash_redis"].status == "not_configured"
    assert report.integrations["tomtom_traffic"].status == "not_configured"
    assert report.integrations["fastapi"].status == "healthy"
    assert report.integrations["valhalla"].status == "healthy"
    assert report.summary.not_configured == 4
    assert report.summary.unhealthy == 0


@pytest.mark.asyncio
async def test_failures_are_sanitized_and_required_failure_marks_unhealthy():
    svc = IntegrationHealthService(
        settings=_base_settings(),
        engine=_FakeEngine(fail=True),  # type: ignore[arg-type]
        redis_client=_FakeRedis(configured=True, fail=True),  # type: ignore[arg-type]
        valhalla_client=_FakeValhalla(fail=True),  # type: ignore[arg-type]
        tomtom_client=_FakeTomTom(configured=True, fail=True),  # type: ignore[arg-type]
        photon_client=_FakePhoton(fail=True),  # type: ignore[arg-type]
        overpass_client=_FakeOverpass(fail=True),  # type: ignore[arg-type]
    )
    report = await svc.check_all()
    raw = report.model_dump_json()

    assert report.overall_status == "unhealthy"
    assert report.integrations["supabase_postgres"].status == "unhealthy"
    assert report.integrations["postgis"].status == "unhealthy"
    assert report.integrations["upstash_redis"].status == "unhealthy"
    assert report.integrations["valhalla"].status == "unhealthy"
    assert report.integrations["tomtom_traffic"].status == "unhealthy"
    assert report.integrations["photon"].status == "unhealthy"
    assert report.integrations["overpass"].status == "unhealthy"
    assert "super_secret_pw" not in raw
    assert "redis_secret_token_leaked" not in raw
    assert "SECRET123" not in raw


@pytest.mark.asyncio
async def test_timeouts_are_isolated_and_do_not_crash():
    svc = IntegrationHealthService(
        settings=_base_settings(),
        engine=_FakeEngine(delay=0.5),  # type: ignore[arg-type]
        redis_client=_FakeRedis(configured=True, delay=0.5),  # type: ignore[arg-type]
        valhalla_client=_FakeValhalla(delay=0.5),  # type: ignore[arg-type]
        tomtom_client=_FakeTomTom(configured=True, delay=0.5),  # type: ignore[arg-type]
        photon_client=_FakePhoton(delay=0.5),  # type: ignore[arg-type]
        overpass_client=_FakeOverpass(delay=0.5),  # type: ignore[arg-type]
        timeout_seconds=0.1,
    )
    report = await svc.check_all()

    assert report.overall_status == "unhealthy"
    assert report.integrations["fastapi"].status == "healthy"
    assert report.integrations["supabase_postgres"].status == "timeout"
    assert report.integrations["postgis"].status == "timeout"
    assert report.integrations["upstash_redis"].status == "timeout"
    assert report.integrations["valhalla"].status == "timeout"
    assert report.integrations["tomtom_traffic"].status == "timeout"
    assert report.integrations["photon"].status == "timeout"
    assert report.integrations["overpass"].status == "timeout"
    assert report.summary.timeout == 7


@pytest.mark.asyncio
async def test_postgis_missing_extension_and_redis_mismatch_report_unhealthy():
    fake_redis = _FakeRedis(configured=True, mismatch=True)
    svc = IntegrationHealthService(
        settings=_base_settings(),
        engine=_FakeEngine(postgis_ver=None),  # type: ignore[arg-type]
        redis_client=fake_redis,  # type: ignore[arg-type]
        valhalla_client=_FakeValhalla(healthy=True),  # type: ignore[arg-type]
        tomtom_client=_FakeTomTom(configured=True, free_flow=0.0),  # type: ignore[arg-type]
        photon_client=_FakePhoton(count=0),  # type: ignore[arg-type]
        overpass_client=_FakeOverpass(healthy=False),  # type: ignore[arg-type]
    )
    report = await svc.check_all()

    assert report.integrations["supabase_postgres"].status == "healthy"
    assert report.integrations["postgis"].status == "unhealthy"
    assert report.integrations["upstash_redis"].status == "unhealthy"
    assert report.integrations["tomtom_traffic"].status == "unhealthy"
    assert report.integrations["photon"].status == "unhealthy"
    assert report.integrations["overpass"].status == "unhealthy"
    assert len(fake_redis.deleted_keys) == 1
    assert report.overall_status == "unhealthy"


@pytest.mark.asyncio
async def test_optional_failure_produces_degraded_overall_status():
    svc = IntegrationHealthService(
        settings=_base_settings(),
        engine=_FakeEngine(),  # type: ignore[arg-type]
        redis_client=_FakeRedis(configured=False, mode="unconfigured"),  # type: ignore[arg-type]
        valhalla_client=_FakeValhalla(healthy=True),  # type: ignore[arg-type]
        tomtom_client=_FakeTomTom(configured=True, fail=True),  # type: ignore[arg-type]
        photon_client=_FakePhoton(count=1),  # type: ignore[arg-type]
        overpass_client=_FakeOverpass(healthy=True),  # type: ignore[arg-type]
    )
    report = await svc.check_all()
    assert report.overall_status == "degraded"
    assert report.integrations["upstash_redis"].status == "not_configured"
    assert report.integrations["tomtom_traffic"].status == "unhealthy"


def test_health_integrations_endpoint_contract():
    app = create_app()
    fake_service = IntegrationHealthService(
        settings=_base_settings(),
        engine=None,
        use_global_engine=False,
        redis_client=_FakeRedis(configured=False, mode="unconfigured"),  # type: ignore[arg-type]
        valhalla_client=_FakeValhalla(healthy=True),  # type: ignore[arg-type]
        tomtom_client=_FakeTomTom(configured=False),  # type: ignore[arg-type]
        photon_client=_FakePhoton(count=1),  # type: ignore[arg-type]
        overpass_client=_FakeOverpass(healthy=True),  # type: ignore[arg-type]
    )
    app.dependency_overrides[get_integration_health_service] = lambda: fake_service
    client = TestClient(app)

    resp = client.get("/api/v1/health/integrations")
    assert resp.status_code == 200
    data = resp.json()
    assert data["overall_status"] == "degraded"
    assert set(data["integrations"].keys()) == {
        "fastapi",
        "supabase_postgres",
        "postgis",
        "upstash_redis",
        "valhalla",
        "tomtom_traffic",
        "photon",
        "overpass",
    }
    assert data["integrations"]["upstash_redis"]["status"] == "not_configured"
    assert data["summary"]["total"] == 8
