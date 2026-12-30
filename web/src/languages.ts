// Which language the portal is in, and which news it shows.

import type { Lang, Meta, NewsLanguage, Source } from './api-types.ts';
import { ALL, has, isAll, isNothing, only, within, type Choice } from './choice.ts';
import { isArabic, isUi, languageName, listOf, type Ui } from './i18n/text.ts';
import { EMPTY_STATE, knownOnly, languagesOf, parseSearch, queryOf, subjectsOf, toSearch, type News, type Query, type ViewState } from './url-state.ts';

/** The Sources that have news in a language, or that headlines can be translated from. The boxes to tick are those. */
export const sourcesIn = (meta: Meta, news: News): Source[] =>
  news === 'all' || translatedInto(meta, news) ? meta.sources : meta.sources.filter((s) => s.lang === news);

/** Whether the ticked boxes leave a Source of the language. With all of them ticked, or none, they say nothing about that. */
function leaves(meta: Meta, sources: Choice): (lang: Lang) => boolean {
  if (isAll(sources) || isNothing(sources)) return () => true;
  const left = new Set(meta.sources.filter((s) => has(sources, s.id)).map((s) => s.lang));
  return (lang) => left.has(lang);
}

/** Of the news asked for: whether any of it is placed, whether only its surest is, and the languages of which none is. */
export function asked(meta: Meta, { lang, sources }: Pick<Query, 'lang' | 'sources'>): { placed: boolean; surest: boolean; listedOnly: Lang[] } {
  const left = leaves(meta, sources);
  const languages = languagesOf(meta).filter(({ id }) => (lang ? id === lang : left(id)));
  return {
    placed: languages.some((l) => l.placed),
    surest: languages.length > 0 && languages.every((l) => l.surest),
    listedOnly: languages.filter((l) => !l.placed).map((l) => l.id),
  };
}

/** The languages in the news asked for that aren't placed: "Sindhi" */
export const unplacedNames = (ui: Ui, meta: Meta, query: Pick<Query, 'lang' | 'sources'>) =>
  languageNames(ui, asked(meta, query).listedOnly);

export const languageNames = (ui: Ui, languages: Lang[], by?: 'and' | 'or') =>
  listOf(ui, languages.map((lang) => languageName(ui, lang)), by);

/** Whether news of this language is placed, or at least its surest. */
export const isPlaced = (meta: Meta, lang: Lang) => asked(meta, { lang, sources: ALL }).placed;

/** The languages whose headlines a search knows. An API that doesn't say has the first two. */
const searched = (meta: Meta): Lang[] =>
  languagesOf(meta).flatMap(({ id, searched }) => ((searched ?? ['en', 'ur'].includes(id)) ? [id] : []));

/** The languages whose headlines a Subject can be found in: those that it has words in, and that a search knows. */
const heldBy = (meta: Meta, subject: string): Lang[] => {
  const own = subjectsOf(meta).find((s) => s.id === subject)?.languages ?? [];
  return searched(meta).filter((id) => own.includes(id));
};

/**
 * The languages of the headlines in which a search or a Subject looks, and whether the news asked for has any of them. Where it hasn't,
 * these are all that there are. A translated headline isn't searched, but its original is.
 */
export function searchedIn(meta: Meta, { lang, sources, subject }: Pick<Query, 'lang' | 'sources'> & Partial<Pick<Query, 'subject'>>): { languages: Lang[]; any: boolean } {
  const all = subject ? heldBy(meta, subject) : searched(meta);
  const left = leaves(meta, sources);
  const own = lang && !translatedInto(meta, lang) ? [lang] : all;
  const languages = all.filter((id) => own.includes(id) && left(id));
  return languages.length ? { languages, any: true } : { languages: all, any: false };
}

/** The language's translated headlines, or null where it has none. */
export const translatedInto = (meta: Meta, lang: Lang | null): NewsLanguage['translated'] =>
  languagesOf(meta).find((l) => l.id === lang)?.translated ?? null;

/** What the news asked for is written in, of the languages that models place. A translated headline is of news in another. */
export function writtenIn(meta: Meta, { lang, sources }: Pick<Query, 'lang' | 'sources'>): Lang[] {
  const left = leaves(meta, sources);
  const languages = [...new Set(meta.sources.map((s) => s.lang))].filter((id) => left(id) && isPlaced(meta, id));
  return lang && !translatedInto(meta, lang) ? languages.filter((id) => id === lang) : languages;
}

/** A page address with its portal language settled. */
export type Address = ViewState & { ui: Ui };

/**
 * The news a portal shows until its reader chooses: its own language, if we collect from any Source in it or have
 * headlines translated into it in the days that the page shows by itself. This is the one place to
 * change that rule. A Source that is only out of reach for now, or whose collector is off, still counts, or an outage would
 * change what every address shows.
 */
export const defaultNews = (ui: Ui, meta: Meta): News =>
  meta.sources.some((s) => s.lang === ui && s.state !== 'blocked') ||
  (translatedInto(meta, ui)?.to ?? '') >= (queryOf(EMPTY_STATE, 'all', meta).from ?? '~')
    ? ui
    : 'all';

/** Whether a search for a word in these letters can find a headline of this language. */
const canHold = (meta: Meta, news: News, q: string) => news === 'all' || (searched(meta).includes(news) && isArabic(q) === (news !== 'en'));

/**
 * The news shown: the reader's choice, else the portal's default, unless that can't have the word that is searched, or the
 * Subject, or the Sources that a link names. Those are then shown in their own language.
 */
export function newsFor(state: Address, meta: Meta): News {
  if (state.lang) return state.lang;
  const usual = defaultNews(state.ui, meta);
  const { q, subject, sources } = state;
  const cannot = subject ? usual !== 'all' && !heldBy(meta, subject).includes(usual) : q && !canHold(meta, usual, q);
  if (cannot) return 'all';
  const named = sources.only ? meta.sources.filter((s) => sources.ids.includes(s.id)) : [];
  const usually = new Set(sourcesIn(meta, usual));
  if (named.every((s) => usually.has(s))) return usual;
  return new Set(named.map((s) => s.lang)).size === 1 ? named[0]!.lang : 'all';
}

/** The Subjects to offer: not those that none of the news shown can have, as in a language without words for them. */
export const offered = (state: Address, meta: Meta): string[] =>
  subjectsOf(meta).flatMap(({ id }) => {
    const news = newsFor({ ...state, subject: id }, meta);
    return searchedIn(meta, { lang: news === 'all' ? null : news, sources: state.sources, subject: id }).any ? [id] : [];
  });

/** Whether news in all languages can have more than this: not where only Sources are ticked that are in it already. */
export function moreInAll({ sources }: Address, news: News, meta: Meta): boolean {
  const ticked = (choice: News) => sourcesIn(meta, choice).filter((s) => has(sources, s.id)).length;
  return news !== 'all' && (translatedInto(meta, news) !== null || ticked('all') > ticked(news));
}

/** The address with these Sources ticked, for this news. What would be shown anyway isn't written, so it goes on following the portal. */
export function withSources(state: Address, sources: Choice, news: News, meta: Meta): Address {
  const usual = { ...state, sources, lang: null };
  return newsFor(usual, meta) === news ? usual : { ...usual, lang: news };
}

/** The address after a choice of news. Its Sources are other boxes, so they start ticked, but for those that the reader has chosen from. */
export function withNews(state: Address, choice: News, meta: Meta): Address {
  const offered = new Set(sourcesIn(meta, choice).map((s) => s.id));
  const next = withSources(state, isNothing(state.sources) ? ALL : within(state.sources, offered), choice, meta);
  const daysOf = (news: News) => (news === 'all' ? null : translatedInto(meta, news));
  const [before, after] = [daysOf(newsFor(state, meta)), daysOf(choice)];
  // Headlines were translated for a few days only. The page goes there if its own days are later, and comes back from there.
  if (after && (queryOf(next, choice, meta).from ?? '') > after.to) return { ...next, days: null, from: after.from, to: after.to };
  return before && !after && state.from === before.from && state.to === before.to ? { ...next, from: null, to: null } : next;
}

/** The address in another portal language. The boxes are about the news they were ticked for, so they stay only with that. */
export function withUi(state: Address, ui: Ui, meta: Meta | null): Address {
  const fresh = { ...state, ui, sources: ALL };
  return !meta || newsFor(fresh, meta) === newsFor(state, meta) ? { ...state, ui } : fresh;
}

/** The address without what the page doesn't know, and without Sources left out that the news shown doesn't have anyway. */
export function tidied(address: Address, meta: Meta): Address {
  const state = knownOnly(address, meta);
  if (state.sources.only) return state;
  return { ...state, sources: within(state.sources, new Set(sourcesIn(meta, newsFor(state, meta)).map((s) => s.id))) };
}

/**
 * The address with only this Source, or with all of them. A chosen language that the Source doesn't publish in would
 * leave nothing, unless its headlines are translated into it, so the Source's own takes its place. That is no choice of
 * the reader's, and isn't saved as one.
 */
export function withOnly(state: Address, source: Source | null, meta: Meta): Address {
  if (!source) return withSources(state, ALL, newsFor(state, meta), meta);
  const { lang } = state;
  const leftOut = lang !== null && lang !== 'all' && lang !== source.lang && !translatedInto(meta, lang);
  return { ...state, sources: only(source.id), lang: leftOut ? source.lang : lang };
}

/** What the reader chose on an earlier visit. */
export interface Saved {
  ui: string | null;
  news: string | null;
}

/** Browsers call Punjabi `pa`, which is mostly the Indian one in the Gurmukhi script. */
const portalOf = (browser = '') => (/^pa\b.*-(Arab|PK)\b/.test(browser) ? 'pnb' : browser.split('-')[0]);

/** The address to start from. The saved news choice is for bare visits only: a link shows what its sender saw. */
export function opened(search: string, saved: Saved, browser: string | undefined): Address {
  const state = parseSearch(search);
  const first = portalOf(browser);
  const ui = state.ui ?? (isUi(saved.ui) ? saved.ui : isUi(first) ? first : 'en');
  const bare = toSearch(state) === '';
  return { ...state, ui, lang: bare ? parseSearch(`?lang=${saved.news}`).lang : state.lang };
}

/** The address of this page. */
export const here = () => opened(location.search, readSaved(), navigator.languages[0]);

const key = (name: keyof Saved) => `naaas-${name}`;

export function readSaved(): Saved {
  try {
    return { ui: localStorage.getItem(key('ui')), news: localStorage.getItem(key('news')) };
  } catch {
    return { ui: null, news: null }; // storage can be blocked
  }
}

export function save(name: keyof Saved, value: string | null): void {
  try {
    if (value === null) localStorage.removeItem(key(name));
    else localStorage.setItem(key(name), value);
  } catch {
    // Then the choice lasts as long as the address.
  }
}
