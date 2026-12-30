import type { Feature, FeatureCollection, Geometry } from 'geojson';
import { fetchJson } from './api.ts';
import type { Names } from './api-types.ts';
import { boundsOf, type Bounds, type Point } from './geometry.ts';

/** `point` is where the name goes, and tehsils have their `names` here: tools/name_shapes.mjs writes both. */
type AreaFeature = Feature<Geometry, { id: string; name: string; parent: string | null; point: Point; names?: Names }>;

type Layer = FeatureCollection<Geometry, AreaFeature['properties']>;

export interface Tehsils {
  all: Layer;
  byId: Map<string, AreaFeature>;
}

export interface Shapes {
  provinces: Layer;
  divisions: Layer;
  districts: Layer;
  byId: Map<string, AreaFeature>;
  interior: Map<string, Point>;
  kashmir: FeatureCollection;
  lines: FeatureCollection;
  countryBounds: Bounds;
}

/** Outlines and names, for the closest view; 140 kB that most visits never need. */
export async function loadTehsils(signal: AbortSignal): Promise<Tehsils> {
  const all = await fetchJson<Shapes['provinces']>('/geo/v2/tehsils.geojson', signal);
  return { all, byId: new Map(all.features.map((f) => [f.properties.id, f])) };
}

export async function loadShapes(signal: AbortSignal): Promise<Shapes> {
  const load = <T>(name: string) => fetchJson<T>(`/geo/v2/${name}.geojson`, signal);
  const [provinces, divisions, districts, kashmir, lines] = await Promise.all([
    load<Shapes['provinces']>('provinces'),
    load<Shapes['provinces']>('divisions'),
    load<Shapes['provinces']>('districts'),
    load<FeatureCollection>('kashmir'),
    load<FeatureCollection>('lines'),
  ]);
  const features = [...provinces.features, ...divisions.features, ...districts.features];
  return {
    provinces,
    divisions,
    districts,
    byId: new Map(features.map((f) => [f.properties.id, f])),
    interior: new Map(features.map((f) => [f.properties.id, f.properties.point])),
    kashmir,
    // A feature may carry no geometry.
    lines: { ...lines, features: lines.features.filter((f) => f.geometry) },
    countryBounds: boundsOf([...provinces.features, ...kashmir.features].map((f) => f.geometry)),
  };
}
