
# Prepare the Pune OSM extract downloaded from BBBike.
param(
    [string]$OutputDir = "$PSScriptRoot\..\valhalla\data",
    [string]$DownloadedFile = "C:\Users\Hemanshu\Downloads\planet_73.323_18.572_a80fc7f5.osm.pbf"
)

$ErrorActionPreference = "Stop"

New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null

if (-not $DownloadedFile) {
    $DownloadedFile = Read-Host "Enter the full path of your downloaded BBBike .osm.pbf file"
}

if (-not (Test-Path $DownloadedFile)) {
    throw "PBF file not found: $DownloadedFile"
}

if ([IO.Path]::GetExtension($DownloadedFile) -ne ".pbf") {
    throw "Expected an OSM PBF file."
}

$destination = Join-Path $OutputDir "pune.osm.pbf"

Copy-Item -LiteralPath $DownloadedFile -Destination $destination -Force

Write-Host "Pune OSM extract ready: $destination"
Write-Host "File size: $([math]::Round((Get-Item $destination).Length / 1GB, 2)) GB"
