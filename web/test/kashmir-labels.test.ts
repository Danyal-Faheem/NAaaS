// Real shapes: no name or count may be written across Indian-administered Kashmir, in any view of the map.
import { describe, expect, it } from 'vitest';
import type { Part } from '../src/api-types.ts';
import { isInside } from '../src/areas.ts';
import { boxTouches } from '../src/geometry.ts';
import { leaderEnd, overlaps } from '../src/map/layout.ts';
import type { Box } from '../src/map/layout.ts';
import { namesInTransit } from '../src/map/scene.ts';
import { counts, meta } from './fixtures.ts';
import { kashmir, tree, viewOf } from './view.ts';

const IDS = ['PAK.004', 'PAK.005', 'PAK.003', 'PAK.002', 'PAK.001', 'XJK.002', 'XJK.003'];
// Real counts for a day, a week, two weeks and another week: they set the circles' sizes, and so the room for names.
const COUNTS = [
  [319, 188, 113, 61, 21, 25, 6],
  [186, 111, 69, 40, 17, 17, 5],
  [974, 498, 325, 225, 106, 48, 21],
  [269, 152, 89, 75, 29, 18, 9],
].map(
  (row) =>
    new Map<string, Part>(
      IDS.map((id, i) => [
        id,
        { id, reports: row[i]!, articles: row[i]!, no_event: 0, not_specified: 0, by_event: [{ id: 'crime', reports: row[i]! }] },
      ]),
    ),
);
const SIZES = [[1284, 770], [804, 590], [804, 497], [644, 540], [644, 395], [420, 560], [390, 410], [390, 343], [360, 410], [360, 320]] as const;

function checkNames({ circles, names, forbidden }: ReturnType<typeof viewOf>) {
  const labels = [...names.values()];
  for (const label of labels) expect(forbidden(label), label.text.name).toBe(false);
  for (const [i, a] of labels.entries()) for (const b of labels.slice(i + 1)) expect(overlaps(a, b)).toBe(false);
  for (const c of circles) {
    const label = names.get(c.area.id);
    if (!label?.leader) continue;
    // A name joined by a line must not sit against the hatching, where it would read as the name of that ground.
    const near = { x: label.x - 20, y: label.y - 20, width: label.width + 40, height: label.height + 40 };
    if (label.x + label.width > c.x + c.radius) expect(forbidden(near), c.area.name).toBe(false);
    // Nor may its line run through another name.
    const end = leaderEnd(c, label);
    for (let k = 0; k < 50; k++) {
      const dot = { x: c.x + ((end.x - c.x) * k) / 50, y: c.y + ((end.y - c.y) * k) / 50, width: 1, height: 1 };
      for (const other of labels) if (other !== label) expect(overlaps(dot, other)).toBe(false);
    }
  }
}

describe('names on the country map', () => {
  const cases = SIZES.flatMap(([width, height]) =>
    COUNTS.flatMap((tallies, i) => (['en', 'ur'] as const).map((ui) => [width, height, i, ui, tallies] as const)),
  );
  it.each(cases)('are all there at %ix%i with counts %i in %s, and off Kashmir', (width, height, _, ui, tallies) => {
    const view = viewOf(null, { width, height }, tallies, 0, undefined, ui);
    expect(view.detail).toBe(1);
    expect(view.circles).toHaveLength(7);
    checkNames(view);
    expect(view.circles.filter((c) => !view.names.get(c.area.id)?.text.name).map((c) => c.area.name)).toEqual([]);
  });
});

describe('the largest circle', () => {
  const largest = (reports: number) => {
    const tallies = new Map([['PAK.004', { ...COUNTS[0]!.get('PAK.004')!, reports }]]);
    return viewOf(null, { width: 804, height: 590 }, tallies).circles[0]!.radius;
  };
  it('grows to full size only from 50 Source-reports', () => {
    expect(largest(1)).toBeLessThan(largest(50) / 5);
    expect(largest(25)).toBeLessThan(largest(50));
    expect(largest(1000)).toBe(largest(50));
  });
});

describe('names in closer views', () => {
  const tallies = new Map(counts().areas.map((a) => [a.id, a]));
  const near = meta.areas.filter((a) => ['XJK.002', 'XJK.003', 'PAK.003', 'PAK.004'].some((one) => isInside(tree, a.id, one))).map((a) => a.id);
  it.each([[804, 497], [390, 410]] as const)('stay off Kashmir at %ix%i', (width, height) => {
    for (const id of near) checkNames(viewOf(id, { width, height }, tallies));
    // On the way in, between one level and the next.
    for (const by of [0.6, 1.2, 1.8, 2.6]) for (const id of ['XJK.002', 'PAK.004']) checkNames(viewOf(id, { width, height }, tallies, by));
  });
});

describe('names while the map zooms', () => {
  const tallies = new Map(counts().areas.map((a) => [a.id, a]));
  /** The names placed in one view, moved with their circles to where another view draws those. */
  const carried = (from: ReturnType<typeof viewOf>, to: ReturnType<typeof viewOf>) => {
    const before = new Map(from.circles.map((c) => [c.area.id, c]));
    return new Map<string, Box>(
      to.circles.flatMap((c) => {
        const label = from.names.get(c.area.id);
        const start = before.get(c.area.id);
        if (!label || !start) return [];
        return [[c.area.id, { ...label, x: label.x + c.x - start.x, y: label.y + c.y - start.y }] as [string, Box]];
      }),
    );
  };

  it.each([[804, 497], [390, 410]] as const)('stay off Kashmir and off each other at %ix%i', (width, height) => {
    let hidden = 0;
    for (const id of ['XJK.002', 'XJK.003', 'PAK.004', 'PAK.003']) {
      for (const by of [-0.6, -0.3, 0.3, 0.6]) {
        const from = viewOf(id, { width, height }, tallies);
        const to = viewOf(id, { width, height }, tallies, by);
        const labels = carried(from, to);
        const clear = namesInTransit(to.camera, to.circles, labels, kashmir);
        hidden += labels.size - clear.size;
        const left = [...clear].map((area) => labels.get(area)!);
        for (const box of left) expect(to.forbidden(box)).toBe(false);
        for (const [i, a] of left.entries()) for (const b of left.slice(i + 1)) expect(overlaps(a, b)).toBe(false);
      }
    }
    // Without the check these would have been drawn over something.
    expect(hidden).toBeGreaterThan(0);
  });
});

describe('boxTouches', () => {
  const square = [[[10, 10], [20, 10], [20, 20], [10, 20], [10, 10]]];
  it.each([
    ['an edge crossing it', { x: 0, y: 12, width: 100, height: 2 }, true],
    ['a box inside', { x: 12, y: 12, width: 2, height: 2 }, true],
    ['a box around it', { x: 0, y: 0, width: 50, height: 50 }, true],
    ['a corner touching', { x: 18, y: 18, width: 10, height: 10 }, true],
    ['a box beside it', { x: 21, y: 10, width: 5, height: 5 }, false],
  ])('%s', (_, box, touches) => expect(boxTouches(box, square)).toBe(touches));
});
