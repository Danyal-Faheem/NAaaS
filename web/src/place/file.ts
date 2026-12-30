// The table of places on a place page as a file, in English like the file of Articles.

import type { Area, Counts, Meta } from '../api-types.ts';
import { lineage, type AreaTree } from '../areas.ts';
import { has, isAll } from '../choice.ts';
import { lastDay, type Query } from '../url-state.ts';
import { districtRows, type DistrictRow } from './districts.ts';

export type FileRow = Pick<DistrictRow, 'area' | 'reports' | 'articles' | 'by_event'> & Partial<Pick<DistrictRow, 'noDistrict'>>;

/** What the table has: the areas right inside, or every district, those at zero among them. */
export const rowsOf = (tree: AreaTree, counts: Counts, area: Area | null, districts: boolean): FileRow[] =>
  districts ? districtRows(tree, counts, area) : counts.parts.map((part) => ({ ...part, area: tree.byId.get(part.id)! })).toSorted((a, b) => b.reports - a.reports || b.articles - a.articles);

/**
 * One column for each Event type that is ticked, and a last row for what is placed in none of the areas, so that the rows add up
 * to the page's total. No name in the lists has a quotation mark.
 */
export function placesCsv(tree: AreaTree, meta: Meta, query: Query, rows: FileRow[], { total, by_event }: Pick<Counts, 'total' | 'by_event'>): string {
  const events = meta.event_types.filter(({ id }) => has(query.events, id));
  const reportsOf = (row: Pick<FileRow, 'by_event'>, id: string) => row.by_event.find((event) => event.id === id)?.reports ?? 0;
  const less = (whole: number, of: (row: FileRow) => number) => rows.reduce((rest, row) => rest - of(row), whole);
  return [
    ['place', 'province', 'place_id', 'source_reports', 'articles', ...events.map(({ name }) => `"${name}"`)],
    ...rows.map(({ area, noDistrict, reports, articles, by_event }) => [
      `"${area.name}${noDistrict ? ' (placed in no district)' : ''}"`,
      `"${lineage(tree, area.id)[0]!.name}"`,
      area.id,
      reports,
      articles,
      ...events.map(({ id }) => reportsOf({ by_event }, id)),
    ]),
    [
      '"(placed in none of these)"',
      '',
      '',
      less(total.reports, (row) => row.reports),
      less(total.articles, (row) => row.articles),
      ...events.map(({ id }) => less(reportsOf({ by_event }, id), (row) => reportsOf(row, id))),
    ],
    [],
  ]
    .map((line) => line.join(','))
    .join('\r\n');
}

/** Says what is inside, like the names that the API gives the files of Articles. */
export function placesFile(meta: Meta, query: Query, area: Area | null, inside: string): string {
  const name = area ? area.name.toLowerCase().replace(/[^a-z0-9]+/g, '-') : 'pakistan';
  const filtered = !isAll(query.events) || !isAll(query.sources) || !!query.q || !!query.subject;
  const from = query.from ?? meta.first_day ?? lastDay(meta);
  return `${['naaas', name, inside, ...(filtered ? ['filtered'] : []), from, 'to', query.to ?? lastDay(meta), query.lang ?? 'all-languages'].join('-')}.csv`;
}

/** With the mark that tells Excel it is UTF-8. */
export function save(name: string, text: string) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob(['\ufeff', text], { type: 'text/csv' }));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000); // the browser may still be asking where to put it
}
