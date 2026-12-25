# Verify self-hosted Valhalla status endpoint and a sample Pune route request.
param(
    [string]$ValhallaUrl = "http://localhost:8002"
)

$ErrorActionPreference = "Stop"
Write-Host "Checking Valhalla status at $ValhallaUrl/status ..."
$status = Invoke-RestMethod -Uri "$ValhallaUrl/status" -Method Get -TimeoutSec 10
Write-Host "Valhalla status response:" ($status | ConvertTo-Json -Compress)

# Sample route: Shivajinagar to Hinjawadi Phase 1, Pune
$body = @{
    locations = @(
        @{ lat = 18.5308; lon = 73.8475 },
        @{ lat = 18.5913; lon = 73.7389 }
    )
    costing = "auto"
    units = "kilometers"
} | ConvertTo-Json -Depth 4

$route = Invoke-RestMethod -Uri "$ValhallaUrl/route" -Method Post -ContentType "application/json" -Body $body -TimeoutSec 15
$summary = $route.trip.summary
Write-Host "Sample route OK -> distance=$($summary.length) km, duration=$($summary.time) s"
