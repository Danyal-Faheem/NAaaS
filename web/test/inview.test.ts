import { describe, expect, it } from 'vitest';
import { buildTree, childrenOf, isInside } from '../src/areas.ts';
import type { Area } from '../src/api-types.ts';
import { areasAt, type Detail } from '../src/map/detail.ts';
import { areasListed, areasSeen, hasLeft, isVisible } from '../src/map/inview.ts';
import { counts, meta } from './fixtures.ts';
import { cameraOver, country, interior, shapes, tree, viewOf } from './view.ts';

const [PUNJAB, LAHORE_DIVISION, LAHORE, ISLAMABAD, SINDH] = ['PAK.004', 'PAK.004.005', 'PAK.004.005.002', 'PAK.002', 'PAK.005'];
const area = (id: string): Area => tree.byId.get(id)!;
const drawnIn = (detail: Detail, ...ids: string[]) =>
  areasAt(tree, detail)
    .map((a) => a.id)
    .filter((id) => ids.some((one) => isInside(tree, id, one)));
const listed = (detail: Detail, seen: string[], selected: string | null = null) =>
  areasListed(tree, detail, new Set(seen), selected ? area(selected) : null);

describe('the areas that the list is limited to', () => {
  it('are none when the whole country is in view, at any level', () => {
    for (const detail of [1, 2, 3, 4] as const) expect(listed(detail, areasAt(tree, detail).map((a) => a.id))).toBeNull();
  });

  it('are an area itself once all its parts are in view, and else the parts', () => {
    expect(listed(3, drawnIn(3, PUNJAB))).toEqual([PUNJAB]);
    expect(listed(3, drawnIn(3, LAHORE_DIVISION))).toEqual([LAHORE_DIVISION]);
    const some = drawnIn(3, LAHORE_DIVISION).slice(1);
    expect(listed(3, some)).toEqual(some);
  });

  it('are inside the area that the parents say, not the ids', () => {
    const moved = buildTree(meta.areas.map((a) => (a.id === LAHORE ? { ...a, parent: 'PAK.005.003' } : a)));
    const inside = (id: string) => areasListed(moved, 3, new Set([LAHORE]), moved.byId.get(id)!);
    expect(inside(SINDH)).toEqual([LAHORE]);
    expect(inside(PUNJAB)).toEqual([]);
    const alone = buildTree(meta.areas.map((a) => (a.parent === PUNJAB ? { ...a, parent: SINDH } : a)));
    expect(areasListed(alone, 3, new Set([LAHORE]), alone.byId.get(PUNJAB)!)).toBeNull(); // nothing is left to narrow it to
  });

  it('can be of several levels', () => {
    const other = childrenOf(tree, SINDH).at(-1)!.id;
    const one = drawnIn(3, other)[0]!;
    expect(listed(3, [...drawnIn(3, LAHORE_DIVISION), one])!.sort()).toEqual([LAHORE_DIVISION, one].sort());
  });

  it('have Islamabad as itself at every level', () => {
    for (const detail of [1, 2, 3, 4] as const) expect(listed(detail, [ISLAMABAD])).toEqual([ISLAMABAD]);
    expect(listed(3, drawnIn(3, PUNJAB, ISLAMABAD))!.sort()).toEqual([ISLAMABAD, PUNJAB]);
  });

  it('are an empty list with nothing in view', () => expect(listed(2, [])).toEqual([]));

  it('stay inside a chosen area, and are none when all of it is in view', () => {
    const inside = drawnIn(3, PUNJAB);
    expect(listed(3, [...inside, ...drawnIn(3, SINDH)], PUNJAB)).toBeNull();
    expect(listed(3, [...drawnIn(3, LAHORE_DIVISION), ...drawnIn(3, SINDH)], PUNJAB)).toEqual([LAHORE_DIVISION]);
    expect(listed(3, drawnIn(3, SINDH), PUNJAB)).toEqual([]);
  });

  it('are none for a chosen area that the map draws no parts of', () => {
    expect(listed(4, [], LAHORE)).toBeNull();
    expect(listed(1, [SINDH], LAHORE_DIVISION)).toBeNull();
    expect(listed(4, [], ISLAMABAD)).toBeNull();
  });
});

const size = { width: 804, height: 631 };
const tallies = new Map(counts().areas.map((a) => [a.id, a]));
const seenFrom = (camera: Parameters<typeof areasSeen>[0], middle: [number, number], detail: Detail) =>
  areasSeen(camera, middle, areasAt(tree, detail), interior, shapes);

describe('the areas in view', () => {
  it('are all of an area right after it is chosen, on a computer and a phone', () => {
    for (const at of [size, { width: 390, height: 410 }]) {
      expect(areasListed(tree, 1, seenFrom(cameraOver(country, at), [70, 30], 1), null)).toBeNull();
      for (const one of areasAt(tree, 1)) {
        const { camera, detail } = viewOf(one.id, at, tallies);
        expect(areasListed(tree, detail, seenFrom(camera, [0, 0], detail), one), one.name).toBeNull();
      }
    }
  });

  it('have the area under the middle of the map, even with its circle out of view', () => {
    const [x, y] = interior.get(LAHORE)!;
    const corner: [number, number] = [x + 0.12, y];
    const camera = cameraOver([corner[0] - 0.05, y - 0.05, corner[0] + 0.05, y + 0.05], size);
    expect([...seenFrom(camera, corner, 4)]).toEqual([LAHORE]);
  });

  it('are none out at sea', () => {
    expect(seenFrom(cameraOver([60, 20, 63, 22], size), [61.5, 21], 3).size).toBe(0);
  });
});

describe('a chosen area is left', () => {
  it('by zooming out more than a level beyond its own view, or to the whole country', () => {
    const fits = { area: 8, country: 5 };
    expect(hasLeft(7.1, fits, true)).toBe(false);
    expect(hasLeft(6.9, fits, true)).toBe(true);
    expect(hasLeft(5, { area: 5.9, country: 5 }, true)).toBe(true);
    expect(hasLeft(5.5, { area: 5.9, country: 5 }, true)).toBe(false);
  });

  it('by moving it out of view', () => {
    const shape = shapes.get(LAHORE)!;
    expect(isVisible(viewOf(LAHORE, size, tallies).camera, shape)).toBe(true);
    expect(isVisible(viewOf(LAHORE, size, tallies, 3).camera, shape)).toBe(true); // it fills the map
    expect(isVisible(viewOf(SINDH, size, tallies).camera, shape)).toBe(false);
    expect(hasLeft(9, { area: 8, country: 5 }, false)).toBe(true);
  });

  it('never by choosing it: every area fits closer than the whole country', () => {
    for (const { id, name } of meta.areas.filter((a) => a.level === 1)) {
      const [a, all] = [viewOf(id, size, tallies).camera.scale, cameraOver(country, size).scale];
      expect(Math.log2(all / a), name).toBeGreaterThan(0.2);
    }
  });
});
