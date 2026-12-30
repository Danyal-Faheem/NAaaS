import type { Area, Article, ArticlePage, Change, Counts, Day } from '../api-types.ts';
import { fetchArticles, fetchChange, fetchCounts, fetchJson, fetchMentions, fetchTimeline } from '../api.ts';
import type { Ui } from '../i18n/text.ts';
import { stacked } from '../page.tsx';
import { toParams, type Query } from '../url-state.ts';
import { useLoad, useMore } from '../useData.ts';

/** How many entries a list starts with, and how many each press of its button adds. */
const SHORT = { first: 5, more: 10 };
/** In one column there is more below the list. Beside the page it has as many as on the map page. */
const latest = (of: keyof typeof SHORT) => (stacked() ? SHORT[of] : undefined);

export interface PlaceData {
  query: Query;
  /** The day it was in Pakistan when this was asked for, whose news wasn't over yet. */
  today: string;
  counts: Counts;
  days: Day[];
  /** The counts of a district's division or a tehsil's district, some of which name no smaller area. */
  above: Counts | null;
  page: ArticlePage;
  /** Against the period before; null where there is nothing to compare. */
  change: Change | null;
}

/**
 * Everything about one place at once, so that all parts of its page describe the same filters. It loads again when the day
 * in Pakistan changes, since a day that was half over then would look complete.
 */
export function usePlace(query: Query, area: Area | null, today: string) {
  const above = area && area.level >= 3 ? area.parent : null;
  const loaded = useLoad<PlaceData>(`${today} ${toParams(query)}`, async (signal) => {
    const [counts, days, larger, page, change] = await Promise.all([
      fetchCounts(query, signal),
      fetchTimeline(query, signal),
      above === null ? null : fetchCounts({ ...query, area: above }, signal),
      fetchArticles(query, null, signal, latest('first')),
      fetchChange(query, signal).catch(() => null), // the page is of use without it
    ]);
    return { query, today, counts, days, above: larger, page, change };
  });
  const data = loaded.error ? null : loaded.data;
  const more = useMore(data, (of, cursor, signal) => fetchArticles(of.query, cursor, signal, latest('more')));
  return { ...loaded, data, more };
}

/** The Articles that name the area but are counted elsewhere. They load apart: the page is of use without them. */
export function useMentions(query: Query & { area: string }, today: string) {
  const loaded = useLoad(`${today} ${toParams(query)}`, async (signal) => ({
    query,
    page: await fetchMentions(query, null, signal, SHORT.first),
  }));
  const data = loaded.error ? null : loaded.data;
  const more = useMore(data, (of, cursor, signal) => fetchMentions(of.query, cursor, signal, SHORT.more));
  return { ...loaded, data, more };
}

/** Of /api/standout. The days are null only while we have no news at all. */
export interface StandingOut {
  from: string | null;
  to: string | null;
  too_few_days: boolean;
  /** Too many Articles of the two days wait for a result: a row can be missing. */
  unread?: boolean;
  rows: (StandingRow & {
    headline: Headline;
    /** Areas in it that stand out by the same Event type. No headline where it would only repeat one above. */
    inside: (StandingRow & { headline: Headline | null })[];
  })[];
}

export interface StandingRow {
  area: string;
  event: string;
  sources: number;
  /** How many Sources would be usual, among as many as there are now. */
  usual: number;
}

type Headline = Pick<Article, 'title' | 'lang' | 'url'>;

/** Where more Sources than usual report the same Event type, in the area or the whole country. */
export function useStandOut(area: string | null, to: string | null, today: string, ui: Ui) {
  const params = new URLSearchParams({ ui, ...(area && { area }), ...(to && { to }) });
  const loaded = useLoad(`${today} ${params}`, (signal) => fetchJson<StandingOut>(`/api/standout?${params}`, signal));
  return { ...loaded, data: loaded.error ? null : loaded.data };
}

/** Of /api/new. */
export interface NewIn {
  mark: string;
  /** False without a mark, or with one that the API no longer knows: then it is all of the last two days. */
  since_known: boolean;
  /** The first day looked at. */
  from: string;
  places: {
    area: string;
    events: {
      event: string;
      sources: number;
      /** When the latest Article was published. */
      last_at: string;
      time_known: boolean;
      /** Null where every one is about a crime or a sensitive subject. */
      headline: Pick<Article, 'title' | 'lang' | 'url'> | null;
    }[];
  }[];
}

/** What is new in some places since a mark, or of the last two days, in every language. */
export function useNewIn(places: string[], since: string | null, ui: Ui, today: string) {
  const params = new URLSearchParams([...places.map((id) => ['place', id]), ...(since ? [['since', since]] : []), ['ui', ui]]);
  const loaded = useLoad(`${today} ${params}`, (signal) => fetchJson<NewIn>(`/api/new?${params}`, signal));
  return { ...loaded, data: loaded.error ? null : loaded.data };
}
