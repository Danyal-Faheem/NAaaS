#!/bin/sh
# Shrink the shapes from build_boundaries.py for the browser, add names and the points for them, then check them. All
# layers are simplified together, so shared borders stay identical in every layer. outside.geojson is what they leave of a
# larger rectangle: a veil lies over it on satellite pictures.
# Usage: sh tools/simplify.sh RAW_DIR OUT_DIR AREAS.json
set -e
RAW="$(cd "$1" && pwd)"; mkdir -p "$2"; OUT="$(cd "$2" && pwd)"; AREAS="$(cd "$(dirname "$3")" && pwd)/$(basename "$3")"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
docker run --rm -v "$RAW":/raw:ro -v "$OUT":/out node:22-alpine sh -c '
  npm install -g --silent mapshaper@0.6.97 >/dev/null 2>&1
  cd /raw && mapshaper -i provinces.geojson divisions.geojson districts.geojson tehsils.geojson kashmir.geojson lines.geojson combine-files \
    -simplify dp 5% keep-shapes -o precision=0.001 format=geojson extension=geojson /out/
  cd /out && mapshaper -i provinces.geojson kashmir.geojson combine-files -merge-layers force name=drawn -dissolve \
    -rectangle bbox=0,0,140,65 name=outside -erase source=drawn target=outside -each "kind = this.layer_name" \
    -o target=outside precision=0.001 format=geojson outside.geojson'
docker run --rm -v "$REPO":/repo:ro -v "$OUT":/out -v "$AREAS":/areas.json:ro node:22-alpine \
  node /repo/tools/name_shapes.mjs /out /areas.json
ls -l "$OUT"
python3 -I "$REPO/tools/check_boundaries.py" "$OUT" "$AREAS"
