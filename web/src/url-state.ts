// The one parser and serialiser for the page address, and for the filters of an API request, which
// have the same names there (docs/api.md).

import type { Lang, Meta, NewsLanguage, Subject } from './api-types.ts';
import { known } from './areas.ts';
import { ALL, isAll, NO_EVENT, readChoice, within, writeChoice, type Choice } from './choice.ts';
import { dayOf, isDay, lastDays } from './dates.ts';
import { isUi, textOf, type Ui } from './i18n/text.ts';
import { isSearch } from './search.ts';

/** A range that moves on with the news: so many days up to the last one we have, or all of them. */
export type Span = 2 | 7 | 'all';
/** The range of an address that names none, on every page, so that a number is the same wherever it stands. */
const USUAL_DAYS = 7;
export const RANGES: Span[] = [2, USUAL_DAYS, 'all'];

export interface Filters {
  from: string | null;
  to: string | null;
  /** Event types, and `NO_EVENT`. */
  events: Choice;
  /** Of the Sources that have the news shown. */
  sources: Choice;
  /** Words that must be in the headline. */
  q: string | null;
  /** A ready-made search. The page has this or `q`, though the API takes both. */
  subject: string | null;
}

/** What the API is asked for. */
export interface Query extends Filters {
  /** Null for all languages. */
  lang: Lang | null;
  area: string | null;
  /** The areas in view on the map, for the Article list only; null or absent for no limit. */
  within?: string[] | null;
  /** Where `from` comes from, for the words on the page: null where the reader set the dates. */
  days?: Span | null;
}

/** A choice of news language: one of them, or 'all'. */
export type News = Lang;

/** The news languages. An API that lists none has the first two. */
export const languagesOf = (meta: Meta): NewsLanguage[] =>
  meta.languages ?? [
    { id: 'en', placed: true },
    { id: 'ur', placed: true },
  ];

/** The Subjects that the page has a name for. An older API has none. */
export const subjectsOf = (meta: Meta): Subject[] => (meta.subjects ?? []).filter(({ id }) => id in textOf('en').subjects);

/** What the page address says. */
export interface ViewState extends Filters {
  /** Null only in an address the app hasn't written yet. */
  ui: Ui | null;
  /** The news language the reader chose; null for the portal's default. */
  lang: News | null;
  area: string | null;
  /** Null for the usual ones, and beside dates that the reader set. */
  days: Span | null;
  /** On the pages of Pakistan and the provinces: the table has every district in place of the next level. */
  level: 'district' | null;
}

export const NO_FILTERS: Filters = { from: null, to: null, events: ALL, sources: ALL, q: null, subject: null };
export const EMPTY_STATE: ViewState = { ui: null, ...NO_FILTERS, lang: null, area: null, days: null, level: null };

export function parseSearch(search: string): ViewState {
  const params = new URLSearchParams(search);
  const day = (name: string) => {
    const value = params.get(name);
    return value !== null && isDay(value) ? value : null;
  };
  const events = readChoice(params, 'event');
  // As addresses had it before there was a box for the Articles that report none.
  if (params.get('events_only') === 'true' && !events.only && !events.ids.includes(NO_EVENT)) events.ids.push(NO_EVENT);
  const ui = params.get('ui');
  const lang = params.get('lang');
  const [from, to] = [day('from'), day('to')];
  const q = (params.get('q') ?? '').trim();
  return {
    ui: isUi(ui) ? ui : null,
    from,
    to,
    days: from || to ? null : (RANGES.find((days) => String(days) === params.get('days')) ?? null),
    events,
    sources: readChoice(params, 'source'),
    q: isSearch(q) ? q : null,
    subject: params.get('subject') || null,
    lang: lang !== null && /^[a-z]{2,3}$/.test(lang) ? lang : null,
    area: params.get('area') || null,
    level: params.get('level') === 'district' ? 'district' : null,
  };
}

function write(params: URLSearchParams, state: Filters & { lang: string | null; area: string | null }) {
  if (state.from) params.set('from', state.from);
  if (state.to) params.set('to', state.to);
  writeChoice(params, 'event', state.events);
  writeChoice(params, 'source', state.sources);
  if (state.q) params.set('q', state.q);
  if (state.subject) params.set('subject', state.subject);
  if (state.lang) params.set('lang', state.lang);
  if (state.area) params.set('area', state.area);
  return params;
}

export function toParams(query: Query, extra: Record<string, string> = {}): URLSearchParams {
  const params = write(new URLSearchParams(), query);
  for (const area of query.within ?? []) params.append('within', area);
  for (const [name, value] of Object.entries(extra)) params.set(name, value);
  return params;
}

export function toSearch(state: ViewState): string {
  const start = { ...(state.ui && { ui: state.ui }), ...(state.days && { days: String(state.days) }) };
  const params = write(new URLSearchParams(start), state);
  if (state.level) params.set('level', state.level);
  const query = params.toString();
  return query ? `?${query}` : '';
}

/** The boxes of the Event types: every Article is under exactly one. */
export const eventBoxes = (meta: Meta): string[] => [...meta.event_types.map((e) => e.id), NO_EVENT];

// The API answers 422 to unknown values, so drop them from stale or hand-edited links.
export function knownOnly<T extends ViewState>(state: T, meta: Meta): T {
  const events = new Set(eventBoxes(meta));
  const sources = new Set(meta.sources.map((s) => s.id));
  const languages = new Set(['all', ...languagesOf(meta).map((l) => l.id)]);
  const areas = new Set(meta.areas.map((a) => a.id));
  const specials = new Set(meta.specials.map((s) => s.id));
  const subject = subjectsOf(meta).find((s) => s.id === state.subject)?.id ?? null;
  return {
    ...state,
    events: within(state.events, events),
    sources: within(state.sources, sources),
    subject,
    q: subject ? null : state.q, // the search box can say only one of them
    lang: state.lang && languages.has(state.lang) ? state.lang : null,
    area: state.area && (specials.has(state.area) ? state.area : known((id) => areas.has(id), meta, state.area)),
  };
}

/** The range of an address; null where it has dates of its own. */
export const daysOf = (state: ViewState): Span | null => (state.from || state.to ? null : (state.days ?? USUAL_DAYS));

/** The last day that has news. An Article that a publisher dates in the future must not take a range along. */
export function lastDay(meta: Meta): string {
  const today = dayOf(Date.now());
  return meta.last_day && meta.last_day < today ? meta.last_day : today;
}

/**
 * What to ask the API for an address and the news shown. A range that moves on has no end: a page that stays open past
 * midnight then still hears of new Articles.
 */
export function queryOf(state: ViewState, news: News, meta: Meta): Query {
  const days = daysOf(state);
  const from = days && days !== 'all' && meta.last_day ? lastDays(lastDay(meta), days).from : state.from;
  return { ...state, days, from, lang: news === 'all' ? null : news };
}

/** Whether anything narrows the view more than the usual address does. */
export const hasFilters = (state: ViewState): boolean =>
  Boolean(state.from || state.to || state.days === 2 || !isAll(state.events) || !isAll(state.sources) || state.q || state.subject);

/** The address without them. All days stay, since the usual range would hide more. */
export const clearFilters = <T extends ViewState>(state: T): T => ({
  ...state,
  ...NO_FILTERS,
  days: state.days === 'all' ? 'all' : null,
});
