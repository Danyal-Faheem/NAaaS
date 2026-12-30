// Every district of the country or a province in one table, from the counts of a place page.

import type { Area, Pair, Part } from '../api-types.ts';
import { canonical, isInside, lineage, type AreaTree } from '../areas.ts';

/**
 * A city that the news names as a whole, so its division gets a row for what names none of its districts. (Islamabad has
 * one row for all of its levels anyway.) By a general rule, such as a division with more news of its own than any of its
 * districts, Muzaffarabad would get one too.
 */
const KARACHI = 'PAK.005.003';

export interface DistrictRow extends Pick<Part, 'reports' | 'articles' | 'by_event'> {
  area: Area;
  province: Area;
  /** Karachi, without what is counted in its districts. */
  noDistrict: boolean;
}

/**
 * The districts without a Source-report. While Karachi's own row has some, a district of it isn't among them: the news is
 * full of the city.
 */
export function withoutReports(tree: AreaTree, rows: DistrictRow[]): Area[] {
  const karachi = rows.some(({ noDistrict, reports }) => noDistrict && reports > 0);
  return rows.filter(({ area, noDistrict, reports }) => !reports && !noDistrict && !(karachi && isInside(tree, area.id, KARACHI))).map(({ area }) => area);
}

/** The Source-reports of the two periods of a comparison, by the row of that table. */
export function districtPairs(tree: AreaTree, pairs: Pair[], province: Area | null): Map<string, Omit<Pair, 'id'>> {
  const of = (period: 'now' | 'before') => {
    const areas = pairs.map((pair) => ({ id: pair.id, reports: pair[period], articles: 0, by_event: [] }));
    return new Map(districtRows(tree, { areas }, province).map((row) => [row.area.id, row.reports]));
  };
  const [now, before] = [of('now'), of('before')];
  return new Map([...now].map(([id, reports]) => [id, { now: reports, before: before.get(id)! }]));
}

/** One row for each district, those at zero among them, and one for Karachi. Most Source-reports first. */
export function districtRows(tree: AreaTree, counts: { areas: Pick<Part, 'id' | 'reports' | 'articles' | 'by_event'>[] }, province: Area | null): DistrictRow[] {
  const found = new Map(counts.areas.map((part) => [part.id, part]));
  const row = (id: string, { reports, articles, by_event }: Pick<Part, 'reports' | 'articles' | 'by_event'>, noDistrict = false) => ({
    area: tree.byId.get(id)!,
    province: lineage(tree, id)[0]!,
    noDistrict,
    reports,
    articles,
    by_event,
  });
  const none = { reports: 0, articles: 0, by_event: [] };
  const districts = [...tree.byId.values()].filter(({ id, level }) => level === 3 && (!province || isInside(tree, id, province.id)));
  const rows = [...new Set(districts.map(({ id }) => canonical(tree, id)))].map((id) => row(id, found.get(id) ?? none));
  if (!province || isInside(tree, KARACHI, province.id)) {
    const all = found.get(KARACHI) ?? none;
    const parts = rows.filter(({ area }) => area.parent === KARACHI);
    const less = (whole: number, of: (part: DistrictRow) => number) => parts.reduce((rest, part) => rest - of(part), whole);
    const own = {
      reports: less(all.reports, (part) => part.reports),
      articles: less(all.articles, (part) => part.articles),
      by_event: all.by_event
        .map(({ id, reports }) => ({ id, reports: less(reports, (part) => part.by_event.find((e) => e.id === id)?.reports ?? 0) }))
        .filter(({ reports }) => reports > 0),
    };
    rows.push(row(KARACHI, own, true));
  }
  return rows.sort((a, b) => b.reports - a.reports || b.articles - a.articles || (a.area.id < b.area.id ? -1 : 1));
}
