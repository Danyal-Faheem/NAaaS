// Everything the map writes over the land, worked out from the camera. No browser needed, so tests can run it.

import type { Geometry, Position } from 'geojson';
import type { Area, Part } from '../api-types.ts';
import { leading } from '../events.ts';
import { boundsOf, boxTouches, contains, polygonsOf, type Point } from '../geometry.ts';
import { formatCount } from '../i18n/text.ts';
import { maxRadiusFor, type Detail } from './detail.ts';
import {
  circleBox,
  circleTouches,
  labelContents,
  lineOf,
  overlaps,
  placeLabels,
  radiusFor,
  symbolSize,
  type Box,
  type Label,
  type LabelContent,
  type Size,
} from './layout.ts';

/** Fewer Source-reports than this don't make the largest circle there is, or one report would look like many. */
const FULL_SIZE = 50;

export const isCrowded = (circles: Circle[]) => circles.length > 14;

export interface Camera {
  size: Size;
  scale: number;
  project: (point: Position) => Point;
}

export interface Circle {
  area: Area;
  x: number;
  y: number;
  radius: number;
  reports: number;
  count: string;
  /** The count is written in the circle, not beside it. */
  inside: boolean;
  symbol: string | null;
}

/** A tehsil's sign, of one size whatever its count: the numbers are too small to compare. */
export interface Ring {
  area: Area;
  x: number;
  y: number;
  radius: number;
  count: string;
  /** Where the tehsil's name would go, and how far from there the ring had to move, in pixels. */
  point: Point;
  dx: number;
  dy: number;
}

export interface Written extends Label {
  text: LabelContent;
}

export interface TehsilName {
  id: string;
  name: string;
  point: Point;
}

export const onScreen = ([x, y]: Point, size: Size) => x >= 0 && y >= 0 && x <= size.width && y <= size.height;

/** The circles in view, largest first: smaller ones are then drawn above larger ones. */
export function circlesIn(
  camera: Camera,
  detail: Detail,
  areas: Area[],
  interior: Map<string, Point>,
  tallies: Map<string, Part> | null,
  textWidth: (text: string, weight: number) => number,
): Circle[] {
  const { size, scale, project } = camera;
  // Against the whole country, so that a circle keeps its size as the map moves.
  const max = Math.max(FULL_SIZE, ...areas.map((area) => tallies?.get(area.id)?.reports ?? 0));
  const maxRadius = maxRadiusFor(size, scale, detail);
  const circles = areas
    .flatMap((area) => {
      const point = interior.get(area.id);
      const at = point && project(point);
      if (!at || !onScreen(at, size)) return [];
      const reports = tallies?.get(area.id)?.reports ?? 0;
      return [{ area, x: at[0], y: at[1], reports, radius: radiusFor(reports, max, maxRadius) }];
    })
    .sort((a, b) => b.reports - a.reports || a.area.id.localeCompare(b.area.id));
  return circles.map((item, i) => {
    const count = item.reports ? formatCount(item.reports) : '';
    const width = textWidth(count, 700);
    const text = { x: item.x - (width - 6) / 2, y: item.y - 5, width: width - 6, height: 10 };
    // A count goes outside if it is too wide, or a circle drawn above this one would cover it.
    const covered = circles.slice(i + 1).some((above) => above.radius > 0 && circleTouches(above, text));
    const symbol = leading(tallies?.get(item.area.id)?.by_event ?? [])?.id ?? null;
    return { ...item, count, inside: item.radius * 2 >= width && !covered, symbol };
  });
}

const RING = 4;
/** How far a ring may move, and in what steps. */
const SHIFT = { most: 60, step: 6 };

/**
 * A ring for each tehsil in view with Source-reports, the largest number first. It never lies on a circle, another ring
 * or the hatching: it moves to the closest spot of its tehsil that is clear, and is left out where there is none.
 */
export function ringsIn(
  { size, project }: Camera,
  circles: Circle[],
  tehsils: { area: Area; point: Point; geometry: Geometry }[],
  tallies: Map<string, Part> | null,
  kashmir: Position[][][],
): Ring[] {
  const forbidden = hatching(kashmir, project);
  const taken = circles.filter((c) => c.radius).map(({ x, y, radius }) => ({ x, y, radius }));
  const reports = (area: Area) => tallies?.get(area.id)?.reports ?? 0;
  const clear = (x: number, y: number) =>
    taken.every((other) => Math.hypot(other.x - x, other.y - y) > other.radius + RING + 3) && !forbidden(circleBox(x, y, RING));
  return tehsils
    .filter(({ area, point }) => reports(area) && onScreen(project(point), size))
    .sort((a, b) => reports(b.area) - reports(a.area) || a.area.id.localeCompare(b.area.id))
    .flatMap(({ area, point, geometry }) => {
      const [x, y] = project(point);
      let spot: Point | null = clear(x, y) ? [0, 0] : null;
      if (!spot) {
        const shape = polygonsOf(geometry).map((polygon) => polygon.map((ring) => ring.map(project)));
        let nearest = SHIFT.most;
        for (let dx = -SHIFT.most; dx <= SHIFT.most; dx += SHIFT.step) {
          for (let dy = -SHIFT.most; dy <= SHIFT.most; dy += SHIFT.step) {
            const away = Math.hypot(dx, dy);
            const at: Point = [x + dx, y + dy];
            if (away >= nearest || !onScreen(at, size) || !shape.some((polygon) => contains(...at, polygon)) || !clear(...at)) continue;
            spot = [dx, dy];
            nearest = away;
          }
        }
      }
      if (!spot) return [];
      const [dx, dy] = spot;
      const ring = { area, x: x + dx, y: y + dy, radius: RING, count: formatCount(reports(area)), point, dx, dy };
      taken.push(ring);
      return [ring];
    });
}

/** No name or count may be written across Indian-administered Kashmir or the Line of Control. */
function hatching(kashmir: Position[][][], project: Camera['project']): (box: Box) => boolean {
  const hatched = kashmir.map((polygon) => polygon.map((ring) => ring.map(project)));
  const edges = hatched.map((polygon) => {
    const [west, south, east, north] = boundsOf([{ type: 'Polygon', coordinates: polygon }]);
    return { x: west, y: south, width: east - west, height: north - south };
  });
  return (box) => hatched.some((polygon, i) => overlaps(box, edges[i]!) && boxTouches(box, polygon));
}

/**
 * The names that can stay up while the map moves. Each keeps its distance from its circle, so as the map zooms it may
 * drift over the hatching, another circle or another name; it is then hidden until names are placed again.
 */
export function namesInTransit(
  camera: Camera,
  circles: Pick<Circle, 'area' | 'x' | 'y' | 'radius'>[],
  labels: Map<string, Box>,
  kashmir: Position[][][],
): Set<string> {
  const forbidden = hatching(kashmir, camera.project);
  const kept: Box[] = [];
  const clear = new Set<string>();
  const boxes = circles.filter((c) => c.radius).map((c) => ({ id: c.area.id, box: circleBox(c.x, c.y, c.radius) }));
  for (const [id, box] of labels) {
    if (kept.some((other) => overlaps(box, other)) || boxes.some((c) => c.id !== id && overlaps(box, c.box))) continue;
    if (forbidden(box)) continue;
    kept.push(box);
    clear.add(id);
  }
  return clear;
}

/** Names for the circles, then for the rings, for areas without Articles and for other tehsils, each where there is still room. */
export function namesIn(
  { size, project }: Camera,
  detail: Detail,
  circles: Circle[],
  rings: Ring[],
  tehsils: TehsilName[],
  kashmir: Position[][][],
  reserved: Box[],
  textWidth: (text: string, weight: number) => number,
  nameOf: (area: Area) => string,
): Map<string, Written> {
  const crowded = isCrowded(circles);
  const forbidden = hatching(kashmir, project);

  const taken = [...reserved, ...rings.map((r) => circleBox(r.x, r.y, r.radius))];
  for (const c of circles) if (c.radius) taken.push(circleBox(c.x, c.y, Math.max(c.radius, c.inside ? 0 : 3)));
  const names = new Map<string, Written>();
  const write = (wanted: { id: string; x: number; y: number; radius: number; contents: LabelContent[] }[], close = crowded) => {
    const requests = wanted.map((w) => ({ ...w, sizes: w.contents.map((c) => c.size) }));
    const labels = placeLabels(requests, taken, size, forbidden, close);
    for (const [i, label] of labels.entries()) {
      if (label) names.set(wanted[i]!.id, { ...label, text: wanted[i]!.contents[label.choice]! });
    }
  };
  const named = circles.map((c) => ({
    id: c.area.id,
    x: c.x,
    y: c.y,
    radius: c.radius,
    contents: labelContents(
      { name: nameOf(c.area), count: c.inside ? '' : c.count, symbol: c.symbol },
      textWidth,
      symbolSize(size, crowded),
      crowded,
    ),
  }));
  write(named.filter((n) => n.radius));
  write(
    rings.map(({ area, x, y, radius, count }) => {
      const contents = labelContents({ name: nameOf(area), count, symbol: null }, textWidth, 0);
      return { id: area.id, x, y, radius, contents };
    }),
    false, // few enough to have their names further off
  );
  write(named.filter((n) => !n.radius));
  if (detail === 4) {
    write(
      tehsils.flatMap(({ id, name, point }) => {
        const at = project(point);
        if (!onScreen(at, size)) return [];
        const text = { symbol: null, name, count: '', disc: 0, size: { width: textWidth(name, 400), height: lineOf(name) } };
        return [{ id, x: at[0], y: at[1], radius: 0, contents: [text] }];
      }),
    );
  }
  return names;
}
