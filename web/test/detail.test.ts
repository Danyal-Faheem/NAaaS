import { describe, expect, it } from 'vitest';
import { canonical, isTerminal } from '../src/areas.ts';
import { areasAt, detailFor, detailInside, type Detail } from '../src/map/detail.ts';
import { counts, features, meta } from './fixtures.ts';
import { country, cameraOver, tree, viewOf } from './view.ts';

const tallies = new Map(counts().areas.map((a) => [a.id, a]));
const desktop = { width: 804, height: 497 };
const phone = { width: 390, height: 410 };

describe('the level drawn', () => {
  it.each([desktop, phone, { width: 1284, height: 770 }])('goes from provinces to tehsils and back as the map zooms, %o', (size) => {
    const levels: Detail[] = [];
    let detail: Detail | null = null;
    const steps = Array.from({ length: 50 }, (_, i) => i * 0.1);
    for (const by of [...steps, ...steps.reverse()]) {
      detail = detailFor(size, cameraOver(country, size, by).scale, detail);
      if (levels.at(-1) !== detail) levels.push(detail);
    }
    expect(levels).toEqual([1, 2, 3, 4, 3, 2, 1]);
  });

  it('does not flicker at a limit', () => {
    const at = Math.sqrt(300_000 / (desktop.width * desktop.height));
    expect(detailFor(desktop, at * 0.99, 2)).toBe(2);
    expect(detailFor(desktop, at * 1.01, 3)).toBe(3);
    expect(detailFor(desktop, at * 0.9, 2)).toBe(3);
    expect(detailFor(desktop, at * 1.1, 3)).toBe(2);
  });

  it('shows the parts of any area that is chosen', () => {
    for (const size of [desktop, phone]) {
      for (const area of meta.areas) {
        if (canonical(tree, area.id) !== area.id) continue;
        expect(viewOf(area.id, size, tallies).detail, area.name).toBeGreaterThanOrEqual(detailInside(tree, area));
      }
    }
  });
});

describe('the counts drawn', () => {
  it('lose nothing at any level: circles, what stops above them, and the special values make the total', () => {
    const { total, specials } = counts();
    const sum = (numbers: number[]) => numbers.reduce((a, b) => a + b, 0);
    for (const detail of [1, 2, 3, 4] as const) {
      const areas = areasAt(tree, detail);
      const drawn = sum(areas.map((a) => tallies.get(a.id)?.reports ?? 0));
      const larger = meta.areas.filter((a) => a.level < Math.min(detail, 3) && !isTerminal(tree, a.id));
      const above = sum(larger.map((a) => tallies.get(a.id)?.not_specified ?? 0));
      expect(drawn + above + sum(specials.map((s) => s.reports)), String(detail)).toBe(total.reports);
    }
  });

  it('keep Islamabad at every level', () => {
    for (const detail of [1, 2, 3, 4] as const) {
      const islamabad = areasAt(tree, detail).filter((a) => a.id.startsWith('PAK.002'));
      expect(islamabad.map((a) => a.id)).toEqual(['PAK.002']);
    }
  });

  it('stop at districts: a tehsil has a ring at most', () => {
    expect(areasAt(tree, 4).filter((a) => a.level > 3)).toEqual([]);
    const districts = new Set(meta.areas.filter((a) => a.level === 3).map((a) => a.id));
    const tehsils = features('tehsils').map((f) => f.properties);
    expect(tehsils).toHaveLength(574);
    for (const { parent } of tehsils) expect(districts.has(parent!)).toBe(true);
  });
});
