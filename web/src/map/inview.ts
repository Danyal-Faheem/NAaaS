// Which Admin areas the map shows, for the Article list that follows it.

import type { Geometry } from 'geojson';
import { childrenOf, isInside, type AreaTree } from '../areas.ts';
import type { Area } from '../api-types.ts';
import { boxTouches, contains, polygonsOf, type Point } from '../geometry.ts';
import { areasAt, type Detail } from './detail.ts';
import { onScreen, type Camera } from './scene.ts';

type Shape = { geometry: Geometry };

/** The areas drawn whose circle has its centre on screen, whatever its count, and the one under the middle of the map. */
export function areasSeen(
  { size, project }: Camera,
  middle: Point,
  areas: Area[],
  interior: Map<string, Point>,
  shapes: Map<string, Shape>,
): Set<string> {
  const seen = areas.filter(({ id }) => {
    const point = interior.get(id);
    if (point && onScreen(project(point), size)) return true;
    const shape = shapes.get(id);
    return shape !== undefined && polygonsOf(shape.geometry).some((polygon) => contains(...middle, polygon));
  });
  return new Set(seen.map((area) => area.id));
}

/**
 * The fewest areas that stand for those seen. One with all its parts in view stands for them, and with it the Articles
 * that name none of its parts. Null when that is all of the chosen area, or of the country.
 */
export function areasListed(tree: AreaTree, detail: Detail, seen: Set<string>, selected: Area | null): string[] | null {
  const drawn = new Set(areasAt(tree, detail).map((area) => area.id));
  // Not drawn in parts, so there is nothing to narrow it to.
  if (selected && ![...drawn].some((id) => id !== selected.id && isInside(tree, id, selected.id))) return null;
  const cover = (id: string | null): { all: boolean; ids: string[] } => {
    if (id !== null && drawn.has(id)) return { all: seen.has(id), ids: seen.has(id) ? [id] : [] };
    const parts = childrenOf(tree, id).map((area) => cover(area.id));
    const all = parts.length > 0 && parts.every((part) => part.all);
    return { all, ids: all && id !== null ? [id] : parts.flatMap((part) => part.ids) };
  };
  const { all, ids } = cover(selected?.id ?? null);
  return all ? null : ids;
}

/** Whether any part of an area's shape is on screen. */
export function isVisible({ size, project }: Camera, { geometry }: Shape): boolean {
  const screen = { x: 0, y: 0, ...size };
  return polygonsOf(geometry).some((polygon) => boxTouches(screen, polygon.map((ring) => ring.map(project))));
}

/** How many zoom levels beyond the view that shows an area the reader can go before it is no longer chosen. */
const LEAVES = 1;

/** Whether the reader's move left the chosen area behind. A view of the whole country always does. */
export const hasLeft = (zoom: number, fits: { area: number; country: number }, visible: boolean) =>
  !visible || zoom < Math.max(fits.area - LEAVES, fits.country + 0.1);
