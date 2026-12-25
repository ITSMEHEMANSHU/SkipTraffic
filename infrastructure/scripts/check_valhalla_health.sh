#!/usr/bin/env bash
set -euo pipefail

VALHALLA_URL="${VALHALLA_URL:-http://localhost:8002}"
echo "Checking $VALHALLA_URL/status ..."
curl -fsS "$VALHALLA_URL/status"
echo ""
echo "Checking sample Pune route (Shivajinagar -> Hinjawadi)..."
curl -fsS -X POST "$VALHALLA_URL/route" \
  -H "Content-Type: application/json" \
  -d '{"locations":[{"lat":18.5308,"lon":73.8475},{"lat":18.5913,"lon":73.7389}],"costing":"auto","units":"kilometers"}' \
  | python3 -c "import json,sys; s=json.load(sys.stdin)['trip']['summary']; print(f'OK: {s[\"length\"]:.2f} km, {s[\"time\"]:.0f} s')"
