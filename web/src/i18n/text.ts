// The portal's languages, and the helpers that put names and numbers into their text.

import type { Lang, Names, Tally } from '../api-types.ts';
import { en, type Messages, type Plural } from './en.ts';

interface Language {
  /** In the language itself. */
  name: string;
  dir: 'ltr' | 'rtl';
  /** The style of its letters, which decides the font and the size. Sindhi and Pashto are printed in Naskh. */
  script: 'latin' | 'nastaliq' | 'naskh';
  /** What most of the text is written in, where that is another language. */
  written?: string;
  /** No fluent reader has checked its wording. About says so. */
  draft: boolean;
  load: () => Promise<Messages>;
}

export const LANGUAGES = {
  en: { name: 'English', dir: 'ltr', script: 'latin', draft: false, load: async () => en },
  ur: { name: 'اردو', dir: 'rtl', script: 'nastaliq', draft: true, load: async () => (await import('./ur.ts')).ur },
  sd: { name: 'سنڌي', dir: 'rtl', script: 'naskh', draft: true, load: async () => (await import('./sd.ts')).sd },
  ps: { name: 'پښتو', dir: 'rtl', script: 'naskh', draft: true, load: async () => (await import('./ps.ts')).ps },
  pnb: { name: 'پنجابی', dir: 'rtl', script: 'nastaliq', draft: true, load: async () => (await import('./pnb.ts')).pnb },
  bal: {
    name: 'بلوچی',
    dir: 'rtl',
    script: 'nastaliq',
    written: 'ur',
    draft: true,
    load: async () => (await import('./bal.ts')).bal,
  },
} satisfies Record<string, Language>;

/** A language of the portal. */
export type Ui = keyof typeof LANGUAGES;

export const UIS = Object.keys(LANGUAGES) as Ui[];
export const isUi = (value: string | null | undefined): value is Ui => UIS.includes(value as Ui);

/** The texts that have arrived. English comes with the page, so that a failure can always be told. */
const texts = new Map<Ui, Messages>([['en', en]]);

export async function loadText(ui: Ui): Promise<void> {
  if (!texts.has(ui)) texts.set(ui, await LANGUAGES[ui].load());
}

export const isLoaded = (ui: Ui) => texts.has(ui);
export const textOf = (ui: Ui): Messages => texts.get(ui) ?? en;

// Browsers know the words of some of the languages only, and use another language's for the rest without saying so.
// The words are therefore all in the texts. The digits are Western in every language.
const number = new Intl.NumberFormat('en-US');
/** For a language whose order a browser doesn't know, Urdu's is the nearest. */
const orders = new Map(UIS.map((ui) => [ui, new Intl.Collator([ui, 'ur', 'en'])]));

export const formatCount = (value: number) => number.format(value);

/** For labels and titles; `Fill` does the same for text on the page. */
export const format = (template: string, values: Record<string, string>) =>
  template.replace(/\{(\w+)\}/g, (_, name: string) => values[name] ?? '');

/** All the languages have one form for 1 and another for the rest. */
export const pluralForm = (forms: Plural, count: number) => (count === 1 ? forms.one : forms.other);

export const plural = (forms: Plural, count: number) => format(pluralForm(forms, count), { n: formatCount(count) });

export const sourceReports = (ui: Ui, count: number) => plural(textOf(ui).sourceReports, count);

/** Within a sentence: "English", "all languages". */
export function languageName(ui: Ui, news: Lang): string {
  if (news === 'all') return textOf(ui).allLanguages;
  // News can be in a language that the portal isn't. English is the one language whose words every browser has.
  return textOf(ui).languages[news] ?? new Intl.DisplayNames('en', { type: 'language' }).of(news) ?? news;
}

/** "English news", "All languages" */
export const newsName = (ui: Ui, news: Lang) =>
  news === 'all' ? textOf(ui).news.all : format(textOf(ui).news.one, { language: languageName(ui, news) });

export const showNews = (ui: Ui, news: Lang) =>
  news === 'all' ? textOf(ui).news.showAll : format(textOf(ui).news.show, { language: languageName(ui, news) });

/** "Sindhi, Pashto and Balochi", or with "or" */
export function listOf(ui: Ui, names: string[], by: 'and' | 'or' = 'and'): string {
  const { [by]: pair, comma } = textOf(ui);
  const last = names.at(-1) ?? '';
  return names.length < 2 ? last : format(pair, { a: names.slice(0, -1).join(comma), b: last });
}

/** "500 Source-reports from 590 Articles, plus 310 that report no event" */
export function tallyText(ui: Ui, { reports, articles, no_event }: Tally): string {
  const t = textOf(ui);
  const from = articles - no_event;
  const counted = format(pluralForm(t.tally, from), { reports: sourceReports(ui, reports), n: formatCount(from) });
  if (!no_event) return counted;
  return format(pluralForm(t.plusNoEvent, no_event), { counted, n: formatCount(no_event) });
}

/** An Admin area, Event type, special area or Source, as the API gives it. */
export interface Nameable {
  id: string;
  name: string;
  /** Of an Admin area, in the other languages of the portal. */
  names?: Names;
}

/** The name and its language: the portal's, or else Urdu, which more readers know than English. Null for English only. */
function otherName(ui: Ui, { id, names }: Nameable): { text: string; lang: Ui } | null {
  if (ui === 'en') return null;
  const own = names?.[ui] ?? textOf(ui).names[id];
  if (own) return { text: own, lang: ui };
  return names?.ur ? { text: names.ur, lang: 'ur' } : null;
}

export const ownName = (ui: Ui, item: Nameable): string | null =>
  ui === 'en' ? item.name : (otherName(ui, item)?.text ?? null);

export const nameOf = (ui: Ui, item: Nameable): string => ownName(ui, item) ?? item.name;

/** The `lang` of that name, where it isn't the portal's. */
export function nameLang(ui: Ui, item: Nameable): Ui | undefined {
  const lang = otherName(ui, item)?.lang;
  return lang ? (lang === ui ? undefined : lang) : langOf(ui, item.name);
}

/** In the order of the names shown. */
export const byName = <T extends Nameable>(ui: Ui, items: T[]): T[] =>
  items.toSorted((a, b) => orders.get(ui)!.compare(nameOf(ui, a), nameOf(ui, b)));

export const isArabic = (text: string) => /\p{Script=Arabic}/u.test(text);

/** The `lang` of a name in the portal: English names stand in where there is no other. */
export const langOf = (ui: Ui, text: string): 'en' | undefined =>
  ui !== 'en' && /\p{Script=Latin}/u.test(text) && !isArabic(text) ? 'en' : undefined;

/** How a text of the data is set: its font by the script of its language. News can be in one that the portal isn't. */
export function styleOf(lang: Lang): { className: string; lang: string; dir: 'ltr' | 'rtl' } {
  const { script, dir } = isUi(lang) ? LANGUAGES[lang] : { script: 'naskh', dir: 'rtl' as const };
  return { className: script, lang, dir };
}

/** The language that a headline is set in. Sources in Urdu and the like publish some in English. */
export const headlineLang = (lang: Lang, title: string): Lang => (isArabic(title) ? lang : 'en');

/** Tells the browser and the style sheet which language the page is in. */
export function setPageLanguage(ui: Ui): void {
  const shown = isLoaded(ui) ? ui : 'en';
  const { written, dir, script }: Language = LANGUAGES[shown];
  const root = document.documentElement;
  root.lang = written ?? shown;
  root.dir = dir;
  root.dataset.script = script;
}
