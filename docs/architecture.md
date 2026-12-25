# SkipTraffic — Architecture Overview

## Layers

1. **Flutter Mobile Client (`mobile/`)**
   - Feature-based architecture: `authentication`, `vehicles`, `route_planning`, `navigation`, `stations`, `trip_history`.
   - Uses **Riverpod 3.x** for state management, **GoRouter** for routing, **Dio** for REST communication, **MapLibre Flutter** for map rendering, **Geolocator** for GPS, **Flutter Secure Storage** for JWT tokens, and **Drift/SQLite** for offline caching.
   - Contains no core energy, feasibility, or station-optimisation business logic; consumes the FastAPI backend.

2. **FastAPI Backend (`backend/app/`)**
   - `api/v1/`: Versioned REST routers and Pydantic validation.
   - `core/`: Settings, structured JSON logging, error handling, Supabase JWT verification, async SQLAlchemy 2 session management.
   - `models/`: SQLAlchemy 2 + GeoAlchemy2 PostGIS ORM models.
   - `schemas/`: Request/response contracts mirrored by the Flutter client.
   - `integrations/`: Isolated async adapters with bounded retries and health checks:
     - `valhalla/`: Self-hosted routing, alternates, polyline6 decode, maneuvers, trace_route map matching.
     - `photon/`: Forward & reverse geocoding biased to Pune bbox.
     - `overpass/`: OSM fuel & EV charging station discovery (marks OSM data honestly as `mapped` / `unknown` availability).
     - `tomtom/`: Flow Segment Data corridor traffic lookup.
     - `redis/`: Upstash Redis (supports TLS `REDIS_URL` or REST API) with fail-open degradation.
     - `supabase/`: PostgreSQL/PostGIS & Auth health integration.
   - `services/`:
     - `energy/`: Segment-level baseline petrol (`distance / mileage`) and EV (`distance * kWh/km`) estimators with speed, traffic, gradient, regen, aux load hooks, and reserve-energy constraints.
     - `station_optimizer/`: Overpass discovery + compatibility filter + greedy forward-progress heuristic stop optimiser.
     - `traffic/`: Corridor sampling, Redis caching, freshness tracking, fallback to baseline.
     - `routing/`: End-to-end orchestration of Valhalla + Traffic + Energy + Station Optimiser.
     - `navigation/`: Active trip state, deviation detection (`> 120m` off polyline), rerouting with stop re-evaluation, completion & history.
     - `ml/`: Formula-first LightGBM residual correction loader (inactive until real training data yields a validated artifact).

3. **Infrastructure (`infrastructure/`)**
   - Docker Compose definition for self-hosted Valhalla (`ghcr.io/gis-ops/docker-valhalla/valhalla`).
   - Reproducible PowerShell and Bash scripts for downloading/clipping Pune OSM data, building tiles, and checking Valhalla health.
   - Supabase RLS policy SQL (`infrastructure/scripts/supabase_rls_policies.sql`).

4. **ML Pipeline (`ml/`)**
   - Offline feature validation (`ml/training/schema.py`) and LightGBM residual trainer (`ml/training/train_energy_residual.py`).
   - Trains only on real logged telemetry (`>= 30` rows); refuses to fabricate synthetic accuracy claims.
