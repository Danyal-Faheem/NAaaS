import { describe, expect, it } from 'vitest';
import type { Day } from '../src/api-types.ts';
import { buildTree, isInside } from '../src/areas.ts';
import { articles, ask, counts, meta } from './fixtures.ts';

const tree = buildTree(meta.areas);
const sum = (items: { reports: number }[]) => items.reduce((total, item) => total + item.reports, 0);

// The mock is what the interface is developed against, so hold it to the contract.
describe('mock API', () => {
  it('has parts, Not specified and specials that add up to the total', () => {
    for (const area of [null, ...meta.areas.map((a) => a.id)]) {
      const result = counts(area ? `?area=${area}` : '');
      expect(sum(result.parts) + result.not_specified.reports + sum(result.specials), String(area)).toBe(
        result.total.reports,
      );
    }
  });

  it('keeps the sum with foreign news left out, and only while no area is chosen', () => {
    for (const filters of ['', '&event=crime', '&lang=ur', '&source=dawn&from=2026-12-22']) {
      const everything = counts(`?${filters}`);
      const home = counts(`?exclude_outside_pakistan=true${filters}`);
      const [outside] = home.left_out;
      expect(sum(home.parts) + home.not_specified.reports + sum(home.specials), filters).toBe(home.total.reports);
      expect(home.total.reports + outside!.reports, filters).toBe(everything.total.reports);
      expect(home.total.articles + outside!.articles, filters).toBe(everything.total.articles);
      expect(home.specials.map((s) => s.id)).not.toContain('OUTSIDE_PAKISTAN');
      expect(articles(`?exclude_outside_pakistan=true${filters}`).total).toBe(home.total.articles + home.not_placed!);
    }
    expect(counts('?area=OUTSIDE_PAKISTAN&exclude_outside_pakistan=true')).toEqual(counts('?area=OUTSIDE_PAKISTAN'));
  });

  it('gives a date-only Article its day and no time of day', () => {
    const unknown = articles('?limit=200').items.filter((a) => !a.time_known);
    expect(unknown.length).toBeGreaterThan(0);
    for (const a of unknown) expect(new Date(Date.parse(a.published_at) + 5 * 3600000).toISOString()).toBe(`${a.day}T00:00:00.000Z`);
  });

  it('pages through every Article once', () => {
    const first = articles('?area=PAK.004&limit=200');
    const idsOf = (page: typeof first) => page.items.flatMap((a) => [a.id, ...a.also!.map((other) => other.id)]);
    const ids = idsOf(first);
    let entries = first.items.length;
    for (let cursor = first.next; cursor; ) {
      const page = articles(`?area=PAK.004&limit=200&cursor=${cursor}`);
      ids.push(...idsOf(page));
      entries += page.items.length;
      cursor = page.next;
    }
    expect(ids).toHaveLength(first.total);
    expect(new Set(ids).size).toBe(first.total);
    expect(entries).toBe(first.entries);
  });

  it('has entries of 2, 3 and 6 Sources in both languages, newest first', () => {
    for (const lang of ['en', 'ur']) {
      const pages = ['16', '20', '24', '28'].map((day) => articles(`?limit=200&lang=${lang}&from=2026-12-${day}`));
      const groups = pages.flatMap((page) => page.items).map(({ also, ...first }) => [first, ...also!]);
      expect(new Set(groups.map((g) => g.length)), lang).toEqual(new Set([1, 2, 3, 6]));
      for (const group of groups) {
        expect(new Set(group.map((a) => a.source)).size).toBe(group.length);
        expect(new Set(group.map((a) => a.lang)).size).toBe(1);
        expect(group.map((a) => a.published_at)).toEqual(group.map((a) => a.published_at).toSorted().reverse());
      }
      expect(groups.some((g) => new Set(g.map((a) => a.place!.id)).size > 1), lang).toBe(true);
    }
  });

  it('has days that add up to the total under the same filters', () => {
    for (const query of ['', '?area=PAK.004&event=crime', '?lang=ur&exclude_outside_pakistan=true', '?from=2026-12-20&to=2026-12-22']) {
      const { days } = ask(`/api/timeline${query}`).body as { days: Day[] };
      expect(days).toHaveLength(query.includes('from') ? 3 : 14);
      const { total } = counts(query);
      expect(sum(days), query).toBe(total.reports);
      expect(days.reduce((all, day) => all + day.articles, 0), query).toBe(total.articles);
    }
  });

  it('lists Articles that name an area but are counted elsewhere', () => {
    const page = articles('?mentioned=PAK.004&limit=200');
    expect(page.total).toBeGreaterThan(5);
    expect(page.items.some((item) => item.place && isInside(tree, item.place.id, 'PAK.004'))).toBe(false);
  });

  it('answers 422 to unknown values', () => {
    for (const query of ['event=nope', 'source=nope', 'lang=fr', 'area=PAK.999', 'subject=nope', 'from=today', 'from=2026-12-28&to=2026-12-20']) {
      expect(ask(`/api/counts?${query}`).status, query).toBe(422);
    }
  });
});
