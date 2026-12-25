# SkipTraffic — Database Schema (Supabase PostgreSQL + PostGIS)

Schema is managed via Alembic (`backend/alembic/versions/0001_initial_schema.py`).

## Entities

- `users` — Mirrors Supabase `auth.users.id`.
- `vehicles` — Vehicle category (`petrol_two_wheeler`, `electric_two_wheeler`, `petrol_car`, `electric_car`, `other`), powertrain, capacity (L/kWh), current level, efficiency (`km/L` or `kWh/km`), reserve threshold %, EV connectors, compatible fuels, max charging kW.
- `vehicle_energy_profiles` — Calibration coefficients (city/highway factor, traffic multiplier, gradient factor, regen efficiency, auxiliary load kW).
- `stations` — PostGIS `GEOGRAPHY(POINT, 4326)` with GiST index, source/external_id uniqueness, `verification_status` (`mapped`, `verified`, `availability_confirmed`, `unknown_availability`), `availability_status`, `last_verified_at`, `fetched_at`.
- `station_connectors` — EV connector types, power kW, AC/DC, quantity.
- `station_fuel_types` — Petrol/diesel/CNG/E20 tags and availability flag (`NULL` = unknown).
- `traffic_observations` — Corridor key, PostGIS `GEOGRAPHY(POINT, 4326)` with GiST index, current/free-flow speeds, congestion ratio, observed/expiry timestamps.
- `trips` — Origin/destination PostGIS points with GiST indexes, starting/ending energy, estimated vs actual distance/duration/energy, status.
- `routes` — PostGIS `LINESTRING` geography with GiST index, encoded polyline6, feasibility status, estimation method, traffic status, assumptions JSON.
- `route_segments` — Segment-level distance, duration, speed, traffic ratio, gradient, estimated & cumulative energy, maneuver instruction.
- `trip_stops` — Planned/completed stops with detour distance/duration, replenishment amount/duration, arrival/departure energy, and stop decision `reason`.
- `energy_records` — Time-series telemetry snapshots (`estimated_energy_used`, `actual_energy_used`, `features_snapshot`) for future ML calibration.
- `reroute_events` — Deviation/traffic/energy-shortfall reroute audit log.

## Security (RLS)

After running `alembic upgrade head`, apply `infrastructure/scripts/supabase_rls_policies.sql` in Supabase SQL Editor to enable Row Level Security on all tables.
