import { describe, expect, it } from 'vitest';
import type { Day, Source } from '../src/api-types.ts';
import { ALL } from '../src/choice.ts';
import { addDays } from '../src/dates.ts';
import { inView } from '../src/missing.ts';
import { columnsOf, joinsOf, gapsOf, ticksFor } from '../src/place/trend.ts';
import { NO_FILTERS } from '../src/url-state.ts';
import { meta } from './fixtures.ts';

/** Each day has other figures, so that a day lost or counted twice shows. */
const days = (from: string, count: number): Day[] =>
  Array.from({ length: count }, (_, i) => ({ day: addDays(from, i), reports: i + 1, articles: 2 * i + 3, no_event: i % 3 }));
const source = (id: string, more: Partial<Source> = {}): Source => ({
  id,
  name: id,
  lang: 'en',
  first_day: '2026-01-01',
  last_collected_at: null,
  state: 'ok',
  note: null,
  missing: [],
  ...more,
});
/** None of the days, unless a test is about today. */
const LATER = '2030-01-01';
const sum = (items: { reports: number; articles: number; no_event: number }[]) =>
  items.reduce((all, { reports, articles, no_event }) => [all[0]! + reports, all[1]! + articles, all[2]! + no_event], [0, 0, 0]);

describe('the columns', () => {
  it('are days up to about two months, then weeks', () => {
    expect(columnsOf(days('2026-12-15', 62), [], LATER)).toHaveLength(62);
    expect(columnsOf(days('2026-12-14', 63), [], LATER)).toHaveLength(9);
    expect(columnsOf([], [], LATER)).toEqual([]);
  });

  it('run from Monday to Sunday, across the end of a year', () => {
    const weeks = columnsOf(days('2026-12-14', 70), [], LATER); // a Monday
    expect(weeks.map(({ from, to }) => [from, to]).slice(1, 4)).toEqual([
      ['2026-12-21', '2026-12-27'],
      ['2026-12-28', '2027-01-03'],
      ['2027-01-04', '2027-01-10'],
    ]);
    expect(weeks.every((week) => week.length === 7 && !week.partial)).toBe(true);
  });

  it('mark the weeks that the range cuts off, at either end', () => {
    const weeks = columnsOf(days('2026-12-20', 71), [], LATER); // from a Sunday to a Sunday
    expect(weeks.map((week) => week.length)).toEqual([1, ...Array(10).fill(7)]);
    expect(weeks.map((week) => week.partial)).toEqual([true, ...Array(10).fill(false)]);
    expect(columnsOf(days('2026-12-21', 71), [], LATER).at(-1)).toMatchObject({ length: 1, partial: true, start: 70 });
    expect(columnsOf(days('2026-12-20', 3), [], LATER).some((day) => day.partial)).toBe(false);
  });

  it('add up to the days', () => {
    for (const count of [1, 62, 63, 100, 365]) {
      const all = days('2026-12-15', count);
      expect(sum(columnsOf(all, [], LATER)), String(count)).toEqual(sum(all));
    }
  });
});

describe('the column that is not over yet', () => {
  const notes = (from: string, count: number, today: string) =>
    columnsOf(days(from, count), [], today).flatMap((c) => (c.partial || c.ongoing ? [[c.from, c.partial, c.ongoing]] : []));

  it('is the day of today, and no other', () => {
    expect(notes('2026-12-15', 15, '2026-12-29')).toEqual([['2026-12-29', false, true]]);
    expect(notes('2026-12-15', 14, '2026-12-29')).toEqual([]); // nothing was read today yet
  });

  it('is the week that today is in, which the range does not cut off', () => {
    // From a Monday to Tuesday 23 February, then to the Monday, before today's first Article.
    expect(notes('2026-12-14', 72, '2027-02-23')).toEqual([['2027-02-22', false, true]]);
    expect(notes('2026-12-14', 71, '2027-02-23')).toEqual([['2027-02-22', false, true]]);
    expect(notes('2026-12-14', 77, '2027-02-28')).toEqual([['2027-02-22', false, true]]); // its Sunday is today
    expect(notes('2026-12-14', 77, '2027-03-01')).toEqual([]);
  });

  it('is said to be cut off as well where the range starts in it or ends before today', () => {
    expect(notes('2026-12-14', 72, '2027-02-26')).toEqual([['2027-02-22', true, true]]);
    expect(notes('2026-12-20', 66, '2027-02-23')).toEqual([['2026-12-20', true, false], ['2027-02-22', false, true]]);
  });
});

describe('the marks where Sources join', () => {
  const sources = [
    source('before'),
    source('first', { first_day: '2026-12-15' }),
    source('a', { first_day: '2026-12-17' }),
    source('b', { first_day: '2026-12-17' }),
    source('c', { first_day: '2026-12-18' }),
    source('later', { first_day: '2027-06-01' }),
    source('never', { first_day: null }),
  ];
  const all = days('2026-12-15', 70);

  it('are one for each day, and none on the first day of the chart', () => {
    expect(joinsOf(all, sources)).toEqual([{ index: 2, count: 2 }, { index: 3, count: 1 }]);
    expect(joinsOf(days('2026-12-17', 5), sources)).toEqual([{ index: 1, count: 1 }]);
  });

  it('are named in the details of their day or week', () => {
    const joined = (count: number) =>
      columnsOf(all.slice(0, count), sources, LATER).flatMap((c) => (c.joined.length ? [[c.from, ...c.joined.map((s) => s.id)]] : []));
    expect(joined(10)).toEqual([['2026-12-17', 'a', 'b'], ['2026-12-18', 'c']]);
    expect(joined(70)).toEqual([['2026-12-15', 'a', 'b', 'c']]); // in the first week, but after the first day
  });
});

describe('the days marked', () => {
  const sources = [
    source('dawn', { missing: [{ from: '2026-12-17', to: '2026-12-18' }, { from: '2026-12-21', to: '2026-12-21' }] }),
    source('jang', { lang: 'ur', missing: [{ from: '2026-12-10', to: '2026-12-15' }, { from: '2026-12-18', to: '2026-12-19' }] }),
    source('geo'),
  ];
  const all = days('2026-12-15', 8);
  const marked = (filter: { sources?: string[] }, news: 'en' | 'ur' | 'all') =>
    gapsOf(all, inView({ ...meta, sources }, { ...NO_FILTERS, sources: filter.sources ? { only: true, ids: filter.sources } : ALL }, news)).map(({ start, length }) => [start, length]);

  it('are those that any Source in view misses, as runs', () => {
    expect(marked({}, 'all')).toEqual([[0, 1], [2, 3], [6, 1]]);
    expect(marked({}, 'en')).toEqual([[2, 2], [6, 1]]);
    expect(marked({}, 'ur')).toEqual([[0, 1], [3, 2]]);
    expect(marked({ sources: ['jang', 'geo'] }, 'all')).toEqual([[0, 1], [3, 2]]);
    expect(marked({ sources: ['geo'] }, 'all')).toEqual([]);
  });

  it('are those that any Source misses where the headlines are translated from all', () => {
    const translated = { from: '2026-12-15', to: '2026-12-22', articles: 9 };
    const languages = [{ id: 'pnb', placed: true, translated }];
    const inPunjabi = inView({ ...meta, sources, languages }, NO_FILTERS, 'pnb');
    expect(inPunjabi.map((s) => s.id)).toEqual(['dawn', 'jang', 'geo']);
  });

  it('say how many Sources are missing, each once in a week', () => {
    expect(columnsOf(all, sources, LATER).map((c) => c.missing.length)).toEqual([1, 0, 1, 2, 1, 0, 1, 0]);
    expect(columnsOf(days('2026-12-15', 63), sources, LATER)[0]!.missing.map((s) => s.id)).toEqual(['dawn', 'jang']);
  });
});

it('the axis has round whole numbers up to the largest column', () => {
  expect(ticksFor(0)).toEqual([0, 1]);
  expect(ticksFor(3)).toEqual([0, 1, 2, 3]);
  expect(ticksFor(34)).toEqual([0, 10, 20, 30, 40]);
  expect(ticksFor(147)).toEqual([0, 50, 100, 150]);
  for (let most = 1; most < 3000; most += 1) {
    const ticks = ticksFor(most);
    expect(ticks.at(-1)).toBeGreaterThanOrEqual(most);
    expect(ticks.length).toBeLessThanOrEqual(5);
  }
});
