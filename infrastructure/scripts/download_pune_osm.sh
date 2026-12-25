#!/usr/bin/env bash
set -euo pipefail

DATA_DIR="${1:-$(dirname "$0")/../valhalla/data}"
SOURCE_URL="${SOURCE_URL:-https://download.geofabrik.de/asia/india/western-zone-latest.osm.pbf}"
BBOX="${BBOX:-73.60,18.30,74.15,18.80}"

mkdir -p "$DATA_DIR"
RAW_PATH="$DATA_DIR/western-zone-latest.osm.pbf"
CLIPPED_PATH="$DATA_DIR/pune.osm.pbf"

if [[ ! -f "$RAW_PATH" ]]; then
  echo "Downloading $SOURCE_URL ..."
  curl -L "$SOURCE_URL" -o "$RAW_PATH"
fi

if command -v osmium >/dev/null 2>&1; then
  osmium extract --bbox "$BBOX" --strategy complete_ways -o "$CLIPPED_PATH" "$RAW_PATH" --overwrite
else
  docker run --rm -v "$(cd "$DATA_DIR" && pwd):/data" iboates/osmium-tool:latest \
    extract --bbox "$BBOX" --strategy complete_ways -o /data/pune.osm.pbf /data/western-zone-latest.osm.pbf --overwrite
fi

echo "Pune OSM extract ready at $CLIPPED_PATH"
