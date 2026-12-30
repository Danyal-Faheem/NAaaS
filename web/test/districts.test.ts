import { describe, expect, it } from 'vitest';
import type { Area, Part } from '../src/api-types.ts';
import { buildTree, isInside } from '../src/areas.ts';
import { districtRows, withoutReports } from '../src/place/districts.ts';
import { placesCsv, placesFile, rowsOf } from '../src/place/file.ts';
import { parseSearch, queryOf } from '../src/url-state.ts';
import { counts, meta } from './fixtures.ts';

const tree = buildTree(meta.areas);
const of = (parts: { reports: number }[]) => parts.reduce((sum, { reports }) => sum + reports, 0);

it.each(['', '?event=crime', '?lang=ur&source=dawn', '?from=2026-12-27', '?events_only=true'])(
  'the rows, and what names only a larger area or none, add up to the total: %s',
  (query) => {
    const all = counts(query);
    const own = (level: number) =>
      all.areas.filter((part) => tree.byId.get(part.id)!.level === level && !['PAK.002', 'PAK.005.003'].some((city) => isInside(tree, part.id, city))).reduce((sum, part) => sum + part.not_specified, 0);
    const rows = districtRows(tree, all, null);
    expect(of(rows) + own(1) + own(2) + of(all.specials)).toBe(all.total.reports);
    for (const { by_event, reports, articles } of rows) {
      expect(of(by_event)).toBe(reports);
      expect(articles).toBeGreaterThanOrEqual(0);
    }
  },
);

describe('the cities that the news names as a whole', () => {
  const rows = districtRows(tree, counts(), null);
  const names = rows.map(({ area, noDistrict }) => area.name + (noDistrict ? '*' : ''));

  it('have a row: Karachi beside its districts, and Islamabad in place of them', () => {
    expect(names.filter((name) => /Karachi|Muzaffarabad|Islamabad/.test(name)).toSorted()).toEqual([
      'Central Karachi', 'East Karachi', 'Islamabad Capital Territory', 'Karachi*', 'Korangi Karachi', 'Malir Karachi', 'Muzaffarabad', 'South Karachi', 'West Karachi',
    ]);
    expect(rows.find((row) => row.noDistrict)!.area.level).toBe(2);
  });

  const without = (...ids: string[]) => {
    const areas = ids.map((id): Part => ({ id, reports: 1, articles: 1, no_event: 0, by_event: [], not_specified: 1 }));
    return withoutReports(tree, districtRows(tree, { ...counts(), areas }, null)).map(({ name }) => name);
  };

  it('are among those without a Source-report only when their row is at zero', () => {
    expect(without()).toHaveLength(163);
    expect(without().filter((name) => /Karachi|Islamabad/.test(name))).toHaveLength(7);
    expect(without()).not.toContain('Karachi'); // which is a division
    expect(without('PAK.002').filter((name) => /Karachi|Islamabad/.test(name))).toHaveLength(6);
    expect(without('PAK.005.003').filter((name) => /Karachi|Islamabad/.test(name))).toEqual(['Islamabad Capital Territory']);
  });
});

it("a province's rows are its own, with the same figures", () => {
  const row = (area: Area) => isInside(tree, area.id, 'PAK.005');
  expect(districtRows(tree, counts('?area=PAK.005'), tree.byId.get('PAK.005')!)).toEqual(
    districtRows(tree, counts(), null).filter(({ area }) => row(area)),
  );
  expect(districtRows(tree, counts('?area=PAK.004'), tree.byId.get('PAK.004')!).some((r) => r.noDistrict)).toBe(false);
});

describe('the file', () => {
  const part: Part = { id: 'PAK.004.005.002', reports: 7, articles: 9, no_event: 2, by_event: [{ id: 'crime', reports: 5 }, { id: 'health', reports: 2 }], not_specified: 7 };
  const lines = (search: string) => {
    const query = queryOf(parseSearch(search), 'en', meta);
    const total = { reports: 10, articles: 14, no_event: 2 };
    const given = { ...counts(), areas: [part], total, by_event: [{ id: 'crime', reports: 8, articles: 10, no_event: 0 }, { id: 'health', reports: 2, articles: 2, no_event: 0 }] };
    return placesCsv(tree, meta, query, rowsOf(tree, given, null, true), given).split('\r\n');
  };

  it('has a line for every district, those at zero among them, and a column for every Event type', () => {
    const [heads, first] = lines('');
    expect(heads!.split(',').slice(0, 5)).toEqual(['place', 'province', 'place_id', 'source_reports', 'articles']);
    expect(heads!.split('"').filter((_, i) => i % 2)).toEqual(meta.event_types.map(({ name }) => name));
    const events = meta.event_types.map(({ id }) => ({ crime: 5, health: 2 })[id] ?? 0);
    expect(first).toBe(['"Lahore"', '"Punjab"', 'PAK.004.005.002', 7, 9, ...events].join(','));
    expect(lines('').filter((line) => /,0,0,0/.test(line) && !/Lahore|none of these/.test(line))).toHaveLength(163);
    expect(lines('')).toContain(`"Karachi (placed in no district)","Sindh",PAK.005.003,0,0,${events.map(() => 0).join(',')}`);
    const rest = meta.event_types.map(({ id }) => (id === 'crime' ? 3 : 0));
    expect(lines('').slice(-2)).toEqual([['"(placed in none of these)"', '', '', 3, 5, ...rest].join(','), '']);
  });

  it('has only the Event types that are ticked', () => {
    const name = (id: string) => `"${meta.event_types.find((event) => event.id === id)!.name}"`;
    expect(lines('?event=crime')[0]).toBe(`place,province,place_id,source_reports,articles,${name('crime')}`);
    expect(lines('?not_event=crime')[0]).not.toContain(name('crime'));
  });

  it('of the provinces has what their table has', () => {
    const rows = rowsOf(tree, counts(), null, false);
    expect(rows.map(({ area }) => area.id).toSorted()).toEqual(counts().parts.map(({ id }) => id).toSorted());
    expect(rows.map(({ reports }) => reports)).toEqual(rows.map(({ reports }) => reports).toSorted((a, b) => b - a));
  });

  it('adds up to the total of the page, for provinces, divisions and districts', () => {
    for (const [area, districts] of [[null, false], [null, true], ['PAK.004', false], ['PAK.004', true], ['PAK.004.005', false]] as const) {
      const given = counts(area ? `?area=${area}` : '');
      const rows = rowsOf(tree, given, area && tree.byId.get(area)!, districts);
      const figures = placesCsv(tree, meta, queryOf(parseSearch(''), 'en', meta), rows, given).split('\r\n').slice(1, -1).map((line) => line.split(',').slice(3).map(Number));
      expect(figures.every((line) => line.every((n) => n >= 0)), `${area} ${districts}`).toBe(true);
      expect(figures.reduce((sum, [reports]) => sum + reports!, 0), `${area} ${districts}`).toBe(given.total.reports);
    }
  });

  it('says in its name what is inside', () => {
    const name = (search: string, area: string | null, inside: string, lang: 'en' | null = 'en') =>
      placesFile(meta, { ...queryOf(parseSearch(search), 'en', meta), lang }, area ? tree.byId.get(area)! : null, inside);
    expect(name('', null, 'districts')).toBe('naaas-pakistan-districts-2026-12-22-to-2026-12-28-en.csv');
    expect(name('?event=crime&from=2026-12-20&to=2026-12-21', 'PAK.004', 'divisions', null)).toBe('naaas-punjab-divisions-filtered-2026-12-20-to-2026-12-21-all-languages.csv');
  });
});
