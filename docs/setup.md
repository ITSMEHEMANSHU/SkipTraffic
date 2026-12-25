# SkipTraffic — Setup Guide

## Prerequisites

- Python `3.12+`
- Flutter `3.47+` (Android SDK `36.0+`)
- Docker Desktop (running) for self-hosted Valhalla
- Accounts/keys (for full live integrations):
  - **Supabase** PostgreSQL project (PostGIS enabled) + Auth JWT secret
  - **Upstash Redis** (TLS URL or REST URL + Token)
  - **TomTom Developer** API key (Traffic Flow Segment Data)

## 1. Environment Variables

```powershell
Copy-Item .env.example .env
# Fill in DATABASE_URL, SUPABASE_*, REDIS_URL (or UPSTASH_*), TOMTOM_API_KEY
```

## 2. Backend Setup & Verification

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\pytest -v
.\.venv\Scripts\alembic upgrade head --sql   # Offline SQL preview
.\.venv\Scripts\alembic upgrade head         # Apply to Supabase once DATABASE_URL is set
.\.venv\Scripts\uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## 3. Valhalla Routing Engine (Docker)

1. Start Docker Desktop.
2. Download and clip the Pune OSM extract:
   ```powershell
   .\infrastructure\scripts\download_pune_osm.ps1
   ```
3. Build routing tiles and start Valhalla:
   ```powershell
   .\infrastructure\scripts\build_valhalla_tiles.ps1
   ```
4. Verify readiness and sample Shivajinagar -> Hinjawadi route:
   ```powershell
   .\infrastructure\scripts\check_valhalla_health.ps1
   ```

## 4. Flutter Mobile App

```powershell
cd mobile
flutter pub get
flutter analyze
flutter test
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000
```

On a physical Android device, pass your machine's LAN IP (e.g. `http://192.168.1.10:8000`).

## 5. ML Training Pipeline (Optional)

Keep `ML_ENABLED=false` until real trip telemetry logs (`>= 30` rows) are collected.

```powershell
python ml/training/train_energy_residual.py --data ml/datasets/trip_segments.csv --version v1 --out-dir ml/models
```
