import type { Geometry, Position } from 'geojson';

type Ring = Position[];
type Polygon = Ring[];
export type Point = [number, number];
export type Bounds = [number, number, number, number];

export function polygonsOf(geometry: Geometry): Polygon[] {
  if (geometry.type === 'Polygon') return [geometry.coordinates];
  if (geometry.type === 'MultiPolygon') return geometry.coordinates;
  return [];
}

export function boundsOf(geometries: Geometry[]): Bounds {
  const bounds: Bounds = [Infinity, Infinity, -Infinity, -Infinity];
  for (const geometry of geometries) {
    for (const polygon of polygonsOf(geometry)) {
      for (const [x = 0, y = 0] of polygon[0] ?? []) {
        bounds[0] = Math.min(bounds[0], x);
        bounds[1] = Math.min(bounds[1], y);
        bounds[2] = Math.max(bounds[2], x);
        bounds[3] = Math.max(bounds[3], y);
      }
    }
  }
  return bounds;
}

// Distance to the nearest edge, positive inside the polygon and negative outside (holes count
// as outside, by the even-odd rule over all rings).
export function signedDistance(x: number, y: number, polygon: Polygon): number {
  let inside = false;
  let nearest = Infinity;
  for (const ring of polygon) {
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [ax = 0, ay = 0] = ring[i] ?? [];
      const [bx = 0, by = 0] = ring[j] ?? [];
      if (ay > y !== by > y && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) inside = !inside;
      const dx = bx - ax;
      const dy = by - ay;
      const t = dx || dy ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy))) : 0;
      nearest = Math.min(nearest, Math.hypot(x - ax - t * dx, y - ay - t * dy));
    }
  }
  return inside ? nearest : -nearest;
}

export function contains(x: number, y: number, polygon: Polygon): boolean {
  let inside = false;
  for (const ring of polygon) {
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [ax = 0, ay = 0] = ring[i] ?? [];
      const [bx = 0, by = 0] = ring[j] ?? [];
      if (ay > y !== by > y && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) inside = !inside;
    }
  }
  return inside;
}

/** Whether a rectangle touches a polygon: an edge passes through it, or it lies inside. */
export function boxTouches(box: { x: number; y: number; width: number; height: number }, polygon: Polygon): boolean {
  const { x, y, width, height } = box;
  const right = x + width;
  const bottom = y + height;
  let inside = false;
  for (const ring of polygon) {
    let [bx = 0, by = 0] = ring[ring.length - 1] ?? [];
    for (const position of ring) {
      const ax = position[0] ?? 0;
      const ay = position[1] ?? 0;
      if (ay > y !== by > y && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) inside = !inside;
      // Most edges lie wholly to one side; only the rest need a closer look.
      const apart = (ax < x && bx < x) || (ax > right && bx > right) || (ay < y && by < y) || (ay > bottom && by > bottom);
      if (!apart && edgeTouches(ax, ay, bx, by, x, y, right, bottom)) return true;
      bx = ax;
      by = ay;
    }
  }
  return inside;
}

/** Clips the edge to the rectangle (Liang-Barsky); something left over means they meet. */
function edgeTouches(ax: number, ay: number, bx: number, by: number, x: number, y: number, right: number, bottom: number) {
  let [start, end] = [0, 1];
  for (const [p, q] of [
    [ax - bx, ax - x],
    [bx - ax, right - ax],
    [ay - by, ay - y],
    [by - ay, bottom - ay],
  ] as const) {
    if (p === 0 && q < 0) return false;
    if (p < 0) start = Math.max(start, q / p);
    else if (p > 0) end = Math.min(end, q / p);
  }
  return start <= end;
}

function area(ring: Ring): number {
  let sum = 0;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [ax = 0, ay = 0] = ring[i] ?? [];
    const [bx = 0, by = 0] = ring[j] ?? [];
    sum += bx * ay - ax * by;
  }
  return Math.abs(sum / 2);
}

// Pole of inaccessibility (the "polylabel" algorithm): the point of the largest polygon that is
// farthest from its edges. Longitudes are scaled so distances match what the map shows. tools/name_shapes.mjs runs it.
export function interiorPoint(geometry: Geometry): Point {
  const polygons = polygonsOf(geometry);
  const largest = polygons.reduce((a, b) => (area(b[0] ?? []) > area(a[0] ?? []) ? b : a));
  const [west, south, east, north] = boundsOf([{ type: 'Polygon', coordinates: largest }]);
  const scale = Math.cos((((south + north) / 2) * Math.PI) / 180);
  const polygon = largest.map((ring) => ring.map(([x = 0, y = 0]) => [x * scale, y]));

  const cell = (x: number, y: number, half: number) => {
    const distance = signedDistance(x, y, polygon);
    return { x, y, half, distance, reach: distance + half * Math.SQRT2 };
  };
  const width = (east - west) * scale;
  const height = north - south;
  const size = Math.min(width, height);
  let best = cell((west * scale + east * scale) / 2, (south + north) / 2, 0);
  const queue: ReturnType<typeof cell>[] = [];
  for (let x = west * scale; x < east * scale; x += size) {
    for (let y = south; y < north; y += size) queue.push(cell(x + size / 2, y + size / 2, size / 2));
  }
  const precision = size / 200;
  while (queue.length) {
    queue.sort((a, b) => a.reach - b.reach);
    const next = queue.pop()!;
    if (next.distance > best.distance) best = next;
    if (next.reach - best.distance <= precision) continue;
    const half = next.half / 2;
    for (const dx of [-half, half]) for (const dy of [-half, half]) queue.push(cell(next.x + dx, next.y + dy, half));
  }
  return [best.x / scale, best.y];
}
