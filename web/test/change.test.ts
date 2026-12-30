import { describe, expect, it } from 'vitest';
import { buildTree } from '../src/areas.ts';
import { loadText, textOf, UIS } from '../src/i18n/text.ts';
import { direction } from '../src/place/change.ts';
import { districtPairs } from '../src/place/districts.ts';
import { meta } from './fixtures.ts';

describe('whether a difference is clear', () => {
  it.each([
    [50, 26, null], // 24, and three times the root of 76 is 26.2
    [54, 26, 'more'],
    [26, 54, 'fewer'],
    [14, 2, 'more'], // exactly three times the root of 16
    [10, 0, 'more'],
    [0, 10, 'fewer'],
    [9, 0, null], // fewer than ten in both periods
    [0, 0, null],
    [500, 500, null],
  ] as const)('%i now and %i before: %s', (now, before, way) => expect(direction(now, before)).toBe(way));
});

it('gives Karachi a row of its own for what is in none of its districts, in both periods', () => {
  const tree = buildTree(meta.areas);
  const central = [...tree.byId.values()].find((area) => area.parent === 'PAK.005.003')!.id;
  const pairs = districtPairs(tree, [{ id: 'PAK.005.003', now: 9, before: 4 }, { id: central, now: 3, before: 1 }], null);
  expect([pairs.get('PAK.005.003'), pairs.get(central)]).toEqual([{ now: 6, before: 3 }, { now: 3, before: 1 }]);
});

it('has its texts in all six languages', async () => {
  for (const ui of UIS) {
    await loadText(ui);
    const { about, place } = textOf(ui);
    const { line, ...words } = place.change;
    for (const text of [about.change, line.one, line.other, ...Object.values(words)]) expect(text, ui).toBeTruthy();
    for (const text of [line.one, line.other]) expect(text, ui).toMatch(/\{days\}.*\{before\}.*\{n\}/);
    if (ui !== 'en') expect(words.column, ui).not.toBe(textOf('en').place.change.column);
  }
});
