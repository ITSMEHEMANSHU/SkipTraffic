# SkipTraffic

Energy-aware route-planning, automatic refuelling/charging stop optimisation, traffic intelligence, and navigation application for petrol and electric vehicles (Pune-focused architecture, extensible globally).

## Architecture

- **`mobile/`** — Flutter (Dart) mobile app using MapLibre, Riverpod 3.x, GoRouter, Dio, Geolocator, Flutter Secure Storage, and Drift/SQLite.
- **`backend/`** — Python 3.12 FastAPI backend with SQLAlchemy 2, psycopg 3, GeoAlchemy2/PostGIS, Alembic, Upstash Redis client, and async adapters for Valhalla, Photon, Overpass, and TomTom Traffic.
- **`infrastructure/`** — Docker Compose and PowerShell/Bash scripts for self-hosted Valhalla (Pune OSM extract) and Supabase RLS policies.
- **`ml/`** — Formula-first LightGBM residual energy-correction training pipeline (schema validation, holdout evaluation, versioned artifacts).
- **`docs/`** — [Architecture](docs/architecture.md), [API](docs/api.md), [Database](docs/database.md), and [Setup](docs/setup.md).

## Integration & Implementation Status

| Component | Status | Notes |
|---|---|---|
| Backend core, OpenAPI (`/api/v1`), error handling | Implemented & tested | `20 passed` in pytest |
| Energy engine (petrol & EV, segment-level, reserve) | Implemented & tested | Formula baseline active |
| Heuristic station stop optimiser | Implemented & tested | Compatibility, reachability, detour, EV charge time |
| Valhalla / Photon / Overpass / TomTom adapters | Implemented & mock-tested | Awaiting live Docker Valhalla & TomTom API key |
| Supabase PostgreSQL + PostGIS schema & Alembic | Implemented & SQL-validated | `alembic upgrade head --sql` passes; awaiting `DATABASE_URL` |
| Upstash Redis adapter | Implemented (fail-open) | Awaiting `REDIS_URL` or REST credentials |
| Flutter mobile application | Implemented | Waiting for Google Stitch UI design exports to replace base Material 3 shell |
| LightGBM residual ML pipeline | Implemented (ready) | No fabricated dataset; baseline remains active until real logs exist |
