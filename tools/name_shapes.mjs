#!/usr/bin/env node
/*
Writes into the finished shapes what the map needs to name an area, so that no browser has to work it out: `point`, where
the name goes, for every area, and `names`, those that the area list has in other languages, for tehsils. The names of
larger areas come from the API. Run it again whenever the shapes or the area list change; tools/simplify.sh does.

Usage: node tools/name_shapes.mjs web/public/geo/v2 data/boundaries/areas.v5.json
*/
import { readFileSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { interiorPoint } from '../web/src/geometry.ts';

const [folder, list] = process.argv.slice(2);
const areas = new Map(JSON.parse(readFileSync(list, 'utf8')).areas.map((area) => [area.id, area]));

for (const layer of ['provinces', 'divisions', 'districts', 'tehsils']) {
  const file = join(folder, `${layer}.geojson`);
  const { features } = JSON.parse(readFileSync(file, 'utf8'));
  for (const { geometry, properties } of features) {
    properties.point = interiorPoint(geometry).map((degrees) => Number(degrees.toFixed(5)));
    if (layer !== 'tehsils') continue;
    const { name_ur, names } = areas.get(properties.id);
    properties.names = { ...(name_ur && { ur: name_ur }), ...names };
  }
  const lines = features.map((feature) => JSON.stringify(feature)).join(',\n');
  writeFileSync(file, `{"type":"FeatureCollection", "features": [\n${lines}\n]}`);
}
