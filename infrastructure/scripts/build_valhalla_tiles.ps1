# Build Valhalla routing tiles for Pune and start the routing service.
param(
    [string]$DataDir = "$PSScriptRoot\..\valhalla\data",
    [string]$ComposeFile = "$PSScriptRoot\..\docker\docker-compose.yml"
)

$ErrorActionPreference = "Stop"
$pbfPath = Join-Path $DataDir "pune.osm.pbf"

if (-not (Test-Path $pbfPath)) {
    Write-Error "Missing $pbfPath. Run download_pune_osm.ps1 first."
    exit 1
}

Write-Host "Checking Docker daemon..."
docker info --format "{{.ServerVersion}}" | Out-Null

Write-Host "Starting Valhalla container (first run builds tiles from pune.osm.pbf)..."
docker compose -f $ComposeFile up -d

Write-Host "Use check_valhalla_health.ps1 to verify readiness at http://localhost:8002/status"
