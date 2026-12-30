import { readFileSync } from 'node:fs';
import { describe, expect, it, vi } from 'vitest';
import { age, formatDateTime, formatDay, formatRange, publishedTime } from '../src/dates.ts';
import { en } from '../src/i18n/en.ts';
import {
  byName,
  format,
  formatCount,
  langOf,
  LANGUAGES,
  languageName,
  listOf,
  nameLang,
  nameOf,
  setPageLanguage,
  sourceReports,
  tallyText,
  textOf,
  UIS,
  type Ui,
} from '../src/i18n/text.ts';
import { areaLabel } from '../src/areas.ts';
import { meta } from './fixtures.ts';

/** Every text with its path. What English takes from the API is left out: only other languages list it. */
function texts(node: object, path = ''): [string, string][] {
  return Object.entries(node).flatMap(([key, value]: [string, unknown]): [string, string][] => {
    if (path === '' && key === 'names') return [];
    if (path === 'status.' && key === 'notes') return [];
    return typeof value === 'string' ? [[path + key, value]] : texts(value as object, `${path}${key}.`);
  });
}

const english = new Map(texts(en));
const others = UIS.filter((ui) => ui !== 'en');
const placeholders = (text: string) => [...text.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
/** Every text of a language, with those that English takes from the API. */
const everything = (ui: Ui) => [
  ...texts(textOf(ui)),
  ...Object.entries(textOf(ui).names),
  ...Object.entries(textOf(ui).status.notes),
];

/** Letters of the other languages, or of an Arabic keyboard: they look right, but aren't how this one is written. */
const FOREIGN: Record<string, RegExp> = {
  ur: /[يىكهڪګۍېټډړښږڼٻڄڃڦ]/,
  sd: /[یےہھكٹڈڑںګۍېټډړښږڼ]/,
  ps: /[ےہھكڪگٹڈڑںٻڄڃڦ]/,
  pnb: /[يىكهڪګۍېټډړښږڼٻڄڃڦ]/,
  bal: /[يىكهڪګۍېټډړښږڼٻڄڃڦ]/,
};

describe.each(others)('the texts in %s', (ui) => {
  const own = new Map(texts(textOf(ui)));

  it('have the same keys as in English', () => {
    expect([...own.keys()].sort()).toEqual([...english.keys()].sort());
  });

  it('are never empty', () => {
    for (const [path, text] of everything(ui)) expect(text.trim(), path).not.toBe('');
  });

  it('have the same placeholders as in English', () => {
    for (const [path, text] of english) {
      // The API gives its reasons in English only.
      const expected = placeholders(text).filter((name) => path !== 'error.refused' || name !== 'detail');
      expect(placeholders(own.get(path)!), path).toEqual(expected);
    }
  });

  it('have no Latin letters but names and keys, and Western digits', () => {
    for (const [path, text] of everything(ui)) {
      const rest = text.replace(/\{\w+\}/g, '').replace(/NAaaS|MIT|OFL|Ctrl/g, '');
      expect(rest, path).not.toMatch(/[A-Za-z\u0660-\u0669\u06f0-\u06f9]/);
      if (path !== 'placeTitle') expect(text, path).toMatch(/\p{Script=Arabic}|^\{\w+\}([:،] \{\w+\})*[.۔]?$|^، $/u);
    }
  });

  it("are in the language's own letters", () => {
    for (const [path, text] of everything(ui)) expect(text, path).not.toMatch(FOREIGN[ui]!);
  });

  it('name every Event type, special area and Source state, and the twelve months', () => {
    const { names, status, months, languages } = textOf(ui);
    for (const { id } of [...meta.event_types, ...meta.specials]) expect(names[id], id).toBeTruthy();
    expect(Object.keys(status.notes).sort()).toEqual(Object.keys(status.states).sort());
    for (const { id } of meta.subjects!) expect(textOf(ui).subjects[id], id).toBeTruthy();
    expect(months.split(' ')).toHaveLength(12);
    expect(Object.keys(languages).sort()).toEqual([...UIS].sort());
  });

  it('spell no month as another language does', () => {
    const own = textOf(ui).months.split(' ');
    const foreign = others.flatMap((other) => textOf(other).months.split(' ')).filter((month) => !own.includes(month));
    for (const [path, text] of everything(ui)) expect(text.split(/\P{L}+/u).filter((word) => foreign.includes(word)), path).toEqual([]);
  });

  // Sources are added more often than texts.
  it('leave a Source that they have no name for its English one, marked as such', () => {
    const source = { id: 'new', name: 'New Source' };
    expect(nameOf(ui, source)).toBe('New Source');
    expect(nameLang(ui, source)).toBe('en');
  });
});

it('without JavaScript the page says so in every portal language', () => {
  const html = readFileSync(new URL('../index.html', import.meta.url), 'utf8');
  expect([...html.matchAll(/<p lang="(\w+)" dir="rtl">./g)].map((line) => line[1])).toEqual(others);
});

describe('names and numbers', () => {
  const lahore = { id: 'PAK.004.005', level: 2 as const, name: 'Lahore', names: { ur: 'لاہور', sd: 'لاهور' }, parent: 'PAK.004' };
  it('are in the portal language, and in English where there is no other', () => {
    expect(areaLabel('en', lahore)).toBe('Lahore division');
    expect(areaLabel('ur', lahore)).toBe('لاہور ڈویژن');
    expect(areaLabel('ur', { ...lahore, level: 3 })).toBe('ضلع لاہور');
    expect(areaLabel('ur', { ...lahore, names: {} })).toBe('Lahore ڈویژن');
    expect(nameOf('en', { id: 'geo', name: 'Geo News' })).toBe('Geo News');
    expect(nameOf('ur', { id: 'geo', name: 'Geo News' })).toBe('جیو نیوز');
    expect(nameOf('ur', { id: 'new', name: 'New Source' })).toBe('New Source');
  });

  it('of an area are its own in the language, else in Urdu, else in English, and marked as what they are', () => {
    const { names, ...bare } = lahore;
    expect([nameOf('sd', lahore), nameLang('sd', lahore)]).toEqual(['لاهور', undefined]);
    expect([nameOf('ps', lahore), nameLang('ps', lahore)]).toEqual([names.ur, 'ur']);
    expect([nameOf('bal', lahore), nameLang('bal', lahore)]).toEqual([names.ur, 'ur']);
    expect([nameOf('ps', bare), nameLang('ps', bare)]).toEqual(['Lahore', 'en']);
    expect(nameOf('en', lahore)).toBe('Lahore');
  });

  it('mark English in the Urdu portal', () => {
    expect(langOf('ur', 'Lahore')).toBe('en');
    expect(langOf('ur', 'لاہور')).toBeUndefined();
    expect(langOf('ur', '1,234')).toBeUndefined();
    expect(langOf('en', 'Lahore')).toBeUndefined();
  });

  it('have Western digits and the right plural', () => {
    expect([1, 1234].map((n) => sourceReports('en', n))).toEqual(['1 Source-report', '1,234 Source-reports']);
    expect([0, 1, 2590].map((n) => sourceReports('ur', n))).toEqual(['0 میڈیا رپورٹس', '1 میڈیا رپورٹ', '2,590 میڈیا رپورٹس']);
    expect(formatCount(1234567)).toBe('1,234,567');
  });

  it('tell the Articles without an event apart from those a count came from', () => {
    const text = (reports: number, articles: number, no_event: number) =>
      (['en', 'ur'] as const).map((ui) => tallyText(ui, { reports, articles, no_event }));
    expect(text(500, 900, 310)).toEqual([
      '500 Source-reports from 590 Articles, plus 310 that report no event',
      '590 خبروں سے 500 میڈیا رپورٹس، اس کے علاوہ 310 خبروں میں کسی واقعے کا ذکر نہیں',
    ]);
    expect(text(1, 2, 1)).toEqual([
      '1 Source-report from 1 Article, plus 1 that reports no event',
      '1 خبر سے 1 میڈیا رپورٹ، اس کے علاوہ 1 خبر میں کسی واقعے کا ذکر نہیں',
    ]);
    expect(text(3, 4, 0)[0]).toBe('3 Source-reports from 4 Articles');
  });

  it('are listed in the order of the names shown', () => {
    const items = [{ id: 'geo', name: 'Geo News' }, { id: 'dawn', name: 'Dawn' }, { id: 'app', name: 'APP' }];
    expect(byName('en', items).map((s) => s.id)).toEqual(['app', 'dawn', 'geo']);
    expect(byName('ur', items).map((s) => s.id)).toEqual(['app', 'geo', 'dawn']); // ا ج ڈ
  });

  it('fill a text', () => expect(format('{a} of {b}, {a}', { a: '1', b: '2' })).toBe('1 of 2, 1'));
});

describe('dates in Urdu', () => {
  it('have Urdu months, Western digits and Pakistan time', () => {
    expect(formatDay('ur', '2024-09-11')).toBe('11 ستمبر 2024');
    expect(formatDateTime('ur', '2026-12-31T19:00:00Z')).toBe('1 جنوری 2027، 00:00');
    expect(formatRange('ur', { from: '2026-12-19', to: '2026-12-28' })).toBe('19 تا 28 دسمبر 2026');
    expect(formatRange('ur', { from: '2026-12-21', to: '2026-12-21' })).toBe('21 دسمبر 2026');
    expect(formatDateTime('ur', 'soon')).toBe('تاریخ نامعلوم');
  });

  it('say how long ago', () => {
    const at = (published_at: string) =>
      publishedTime('ur', { published_at, time_known: true, day: '2026-12-28' }, Date.parse('2026-12-28T12:00:00Z'));
    expect(at('2026-12-28T12:00:00Z').text).toBe('ابھی ابھی');
    expect(at('2026-12-28T11:55:00Z').text).toBe('5 منٹ پہلے');
    expect(at('2026-12-28T11:00:00Z').text).toBe('1 گھنٹہ پہلے');
    expect(at('2026-12-28T09:00:00Z')).toMatchObject({ text: '3 گھنٹے پہلے', full: '28 دسمبر 2026، 14:00 پاکستانی وقت' });
  });
});

describe('dates in the other languages', () => {
  // By hand, as browsers have no words for some of these languages.
  it.each([
    ['sd', '11 سيپٽمبر 2024', '5 منٽ اڳ', '1 ڪلاڪ اڳ', '3 ڪلاڪ اڳ'],
    ['ps', '11 سپټمبر 2024', '5 دقیقې مخکې', '1 ساعت مخکې', '3 ساعته مخکې'],
    ['pnb', '11 ستمبر 2024', '5 منٹ پہلاں', '1 گھنٹہ پہلاں', '3 گھنٹے پہلاں'],
    ['bal', '11 ستمبر 2024', '5 منٹ پیسر', '1 ساھت پیسر', '3 ساھت پیسر'],
  ] as const)('in %s', (ui, day, minutes, hour, hours) => {
    const now = Date.parse('2026-12-28T12:00:00Z');
    expect(formatDay(ui, '2024-09-11')).toBe(day);
    expect(age(ui, '2026-12-28T11:55:00Z', now)).toBe(minutes);
    expect(age(ui, '2026-12-28T11:00:00Z', now)).toBe(hour);
    expect(age(ui, '2026-12-28T09:00:00Z', now)).toBe(hours);
  });
});

it('a list of names has the words of its language', () => {
  expect(listOf('en', ['A', 'B', 'C'])).toBe('A, B and C');
  expect(listOf('ps', ['الف', 'ب', 'ج'])).toBe('الف، ب او ج');
  expect(listOf('sd', ['الف'])).toBe('الف');
});

it('a language that the portal lacks has its English name', () => {
  expect(languageName('en', 'ar')).toBe('Arabic');
  expect(languageName('sd', 'ar')).toBe('Arabic');
});

it('each language has a name for the switch in its own letters', () => {
  expect(Object.values(LANGUAGES).map(({ name, dir }) => [name, dir])).toEqual([
    ['English', 'ltr'],
    ['اردو', 'rtl'],
    ['سنڌي', 'rtl'],
    ['پښتو', 'rtl'],
    ['پنجابی', 'rtl'],
    ['بلوچی', 'rtl'],
  ]);
});

it('the page says which language and direction it is in, and which letters', () => {
  const root = { dataset: {} } as HTMLElement;
  vi.stubGlobal('document', { documentElement: root });
  const said = UIS.map((ui) => {
    setPageLanguage(ui);
    return [root.lang, root.dir, root.dataset.script];
  });
  vi.unstubAllGlobals();
  expect(said).toEqual([
    ['en', 'ltr', 'latin'],
    ['ur', 'rtl', 'nastaliq'],
    ['sd', 'rtl', 'naskh'],
    ['ps', 'rtl', 'naskh'],
    ['pnb', 'rtl', 'nastaliq'],
    ['ur', 'rtl', 'nastaliq'], // most of the Balochi portal's text is Urdu
  ]);
});
