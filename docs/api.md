# SkipTraffic — REST API Reference (`/api/v1`)

Interactive OpenAPI docs are served automatically by FastAPI at `/docs` and `/redoc`.

## System & Geocoding

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Basic backend liveness check |
| `GET` | `/api/v1/health` | Integration health matrix (Supabase DB/Auth, Redis, Valhalla, TomTom, ML) |
| `GET` | `/api/v1/health/deep` | Same as above plus active Photon & Overpass probes |
| `GET` | `/api/v1/auth/me` | Returns authenticated Supabase user (or flagged dev bypass when `SUPABASE_AUTH_REQUIRED=false`) |
| `GET` | `/api/v1/geocode/search?q=&limit=` | Photon geocoding search biased to Pune |
| `GET` | `/api/v1/geocode/reverse?lat=&lon=` | Photon reverse geocoding |

## Vehicles

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/vehicles` | Create a vehicle profile (petrol/EV, 2W/car/other) |
| `GET` | `/api/v1/vehicles` | List user's vehicles with computed range summaries |
| `GET` | `/api/v1/vehicles/{id}` | Retrieve a single vehicle |
| `PUT` | `/api/v1/vehicles/{id}` | Update vehicle level, efficiency, reserve, connectors, or energy profile |
| `DELETE` | `/api/v1/vehicles/{id}` | Delete a vehicle |

## Routing & Stations

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/routes/plan` | Plan alternative routes with segment-level energy, traffic, feasibility, and automatic stops |
| `POST` | `/api/v1/routes/feasibility` | Check direct reachability & shortfall respecting reserve threshold |
| `POST` | `/api/v1/stations/search` | Search fuel/EV stations via Overpass (cached in Redis, optionally persisted in PostGIS) |
| `POST` | `/api/v1/stations/optimise` | Run heuristic station-stop optimiser for a trip |

## Trips & Navigation

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/trips/start` | Start an active trip (Redis + PostgreSQL when configured) |
| `GET` | `/api/v1/trips/active` | Retrieve current active trip state |
| `POST` | `/api/v1/trips/location` | Submit GPS update; checks deviation (`> 120m`), ETA, remaining energy |
| `POST` | `/api/v1/trips/reroute` | Recalculate route and re-evaluate station stops |
| `POST` | `/api/v1/trips/end` | Finish/cancel trip and persist actual vs estimated summary |
| `GET` | `/api/v1/trips/history` | List user's past trips from PostgreSQL |

> When `DATABASE_URL` is unset, database-backed endpoints return HTTP `503` with `code: "supabase_database_not_configured"`.
> Route planning supports `vehicle_inline` so the engine can be tested end-to-end before database setup.
