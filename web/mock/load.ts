import { readFileSync } from 'node:fs';
import { createMock, type MockOptions, type ShapeProperties } from './api.ts';

/** `tehsils`: the news languages that show them. `TEHSILS=en,ur` sets it for the dev server and for all tests. */
export function loadMock(geoDir: URL, { tehsils = process.env.TEHSILS ? process.env.TEHSILS.split(',') : [], parents = {}, ...options }: MockOptions = {}) {
  const layer = (name: string, level: ShapeProperties['level']) => {
    const file = JSON.parse(readFileSync(new URL(`${name}.geojson`, geoDir), 'utf8')) as {
      features: { properties: Omit<ShapeProperties, 'level'> }[];
    };
    return file.features.map(({ properties: of }) => ({ ...of, level, parent: parents[of.id] ?? of.parent }));
  };
  const shapes = [...layer('provinces', 1), ...layer('divisions', 2), ...layer('districts', 3)];
  const names = new Map(shapes.map((s) => [s.id, s.name]));
  const all = layer('tehsils', 4);
  // Never on offer: a district's only tehsil, and one named like its district.
  const offered = tehsils.length ? all.filter((s) => s.name !== names.get(s.parent!) && all.some((o) => o !== s && o.parent === s.parent)) : [];
  return createMock([...shapes, ...offered], { tehsils, ...options }, all.filter((s) => !offered.includes(s)));
}
