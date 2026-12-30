// Shapes of docs/api.md.

/** A news language, as an ISO 639 code: any that `Meta.languages` lists. */
export type Lang = string;
export type Level = 1 | 2 | 3 | 4;
/** An area's name in the other languages of the portal, by language. One without a name is left out. */
export type Names = Record<string, string>;

export interface Area {
  id: string;
  level: Level;
  name: string;
  names?: Names;
  parent: string | null;
  /** Tehsils only: for which news languages they are shown, and whether that was tested. */
  shown?: Record<Lang, [which: 'all' | 'surest', tested: boolean]>;
}

/** A run of days, both ends included. */
export interface Days {
  from: string;
  to: string;
}

export interface Source {
  id: string;
  name: string;
  lang: Lang;
  /** The day from which we hold it properly, not that of its oldest stray Article. */
  first_day: string | null;
  last_collected_at: string | null;
  state: 'ok' | 'quiet' | 'limited' | 'unreachable' | 'blocked' | 'stopped' | 'paused';
  note: string | null;
  /** Days on which we hold few or none of its Articles, for a cause we know. */
  missing: Days[];
}

export interface Named {
  id: string;
  name: string;
}

export interface NewsLanguage {
  id: Lang;
  placed: boolean;
  /** Only the Articles whose text names their place beyond doubt have one; the others are listed only. */
  surest?: boolean;
  /** Where a looser rule places more of them: in an area, or in the country as a whole. It is wrong more often. */
  looser?: ('area' | 'country')[];
  /** Its districts reached the mark of the language in a test. */
  tested?: boolean;
  /** Words are searched in its headlines. */
  searched?: boolean;
  /** The days whose headlines a model translated into the language, and how many Articles; null for none. */
  translated?: (Days & { articles: number }) | null;
}

export interface Subject {
  id: string;
  languages: Lang[];
}

export interface Meta {
  first_day: string | null;
  last_day: string | null;
  /** `corrected`: the day of our last correction of it. */
  boundary_version: { name: string; valid_on: string; licence: string; corrected?: string };
  event_types: Named[];
  specials: Named[];
  /** The ready-made searches, each with the news languages that it has words in. */
  subjects?: Subject[];
  sources: Source[];
  /** The news languages. Those not `placed` are listed only: no model picks places or Event types for them. */
  languages?: NewsLanguage[];
  articles: { processed: number; waiting: number; failed: number };
  /** Runs of days on which the collector was off for part or all of the day. */
  gaps: Days[];
  areas: Area[];
  /** Areas that the map no longer has, each with the one that it leads to. */
  retired?: Record<string, string>;
  /** Tehsils that no news language shows, each with its district. */
  not_shown?: Record<string, string>;
  pending?: Pending[];
}

/** An official area that the map doesn't draw yet. It has no counts of its own: its news counts in the area that it leads to. */
export interface Pending {
  id: string;
  level: Level;
  name: string;
  names: Names;
  /** Other names to find it by. */
  also: string[];
  leads_to: string;
  /** The day of an official text that names it, and where that text is. */
  named_on: string;
  source: string;
}

export interface Tally {
  reports: number;
  articles: number;
  /** How many of `articles` report no event, so they are listed but never counted as a Source-report. */
  no_event: number;
}

export interface IdTally extends Tally {
  id: string;
}

/** The counts of one Publication date. */
export interface Day extends Tally {
  day: string;
}

export interface EventTally {
  id: string;
  reports: number;
}

export interface Part extends IdTally {
  not_specified: number;
  /** In the glossary's order, without zeros. */
  by_event: EventTally[];
}

/** How many Source-reports of an Event type or area there were in the chosen days, and in as many before them. */
export interface Pair {
  id: string;
  now: number;
  before: number;
}

/** Of /api/change: counted in the Sources that were collected on every day of both periods. */
export interface Change {
  now: Days;
  before: Days;
  sources: number;
  by_event: Pair[];
  /** Every Admin area with a Source-report in either period, at every level. */
  areas: Pair[];
}

export interface Counts {
  area: string | null;
  total: Tally;
  parts: Part[];
  not_specified: Tally;
  specials: IdTally[];
  /** Outside Pakistan, when the request left it out of the total; otherwise empty. */
  left_out: IdTally[];
  /** Every Admin area with Articles, at every level; with `area` set, those inside it. */
  areas: Part[];
  by_event: IdTally[];
  by_source: IdTally[];
  /** Articles that pass the filters but are only listed: in no count, since they have no place. */
  not_placed?: number;
}

export interface Article {
  id: number;
  title: string;
  lang: Lang;
  url: string;
  source: string;
  published_at: string;
  /** False when only the day is known. */
  time_known: boolean;
  day: string;
  event: string | null;
  /** Null in a language that no model places. An Article that reports no event still has a place. */
  place: { id: string; name: string; names?: Names } | null;
  /** The headline in the language asked for, where the Article isn't in it. A model wrote it, not the publisher. */
  translated?: { lang: Lang; title: string } | null;
}

/** The newest version of a Source's report. The older ones are at addresses of their own. */
export interface Report extends Article {
  /** The newest first. `changed`: the newest has another headline or text, and isn't just shorter. `order_known`: false if nobody can say which came first. */
  earlier?: (Article & { changed: boolean; order_known: boolean })[];
}

/** The newest Article of those with nearly the same text, and the others, each from another Source. */
export interface Entry extends Report {
  also?: Report[];
}

export interface ArticlePage {
  /** Articles, however many share an entry. */
  total: number;
  entries?: number;
  items: Entry[];
  next: string | null;
  /** Says what this list held, to ask later what is new. Only a list's first page has one. */
  mark: string | null;
}
