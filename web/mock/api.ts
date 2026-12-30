// Development and test stand-in for the API of docs/api.md: made-up Articles, with counts
// derived from them. Never part of the production bundle.

import type { Area, Article, ArticlePage, Counts, Day, Entry, IdTally, Meta, Names, Pending, Source } from '../src/api-types.ts';

import { buildTree, isInside } from '../src/areas.ts';
import { has, NO_EVENT, readChoice } from '../src/choice.ts';
import { fold } from '../src/search.ts';

/** A stand-in for the search, which finds no Article of a sensitive kind: every eighth, here. */
const hasWords = ({ id, lang, title }: Article, q: string | null) =>
  !q || (id % 8 !== 0 && ['en', 'ur'].includes(lang) && fold(q).split(' ').every((word) => ` ${fold(title)}`.includes(` ${word}`)));

/** What a Subject finds, in place of the API's lists of words. */
const SUBJECTS: Record<string, string[]> = {
  roads: [],
  fog_snow: ['fog', 'دھند'],
  weather: [],
  earthquakes: [],
  power_gas: ['power cuts', 'بجلی کی طویل بندش'],
  prices: [],
  schools: [],
  polio: [],
};

export interface ShapeProperties {
  id: string;
  name: string;
  parent: string | null;
  level: Area['level'];
  point: [number, number];
  /** Tehsils only. */
  names?: Names;
}

export interface MockOptions {
  /** Whether the districts of English news passed their test. */
  tested?: boolean;
  /** The news languages that show tehsils. */
  tehsils?: string[];
  /** For areas that lie in another one than the shapes say: which. */
  parents?: Record<string, string>;
  /** Areas that aren't on the map any more, and where they lead. */
  retired?: Record<string, string>;
  pending?: Pending[];
}

export interface MockResponse {
  status: number;
  body: unknown;
}

const EVENTS: [string, string, number][] = [
  ['terrorism-and-militancy', 'Terrorism and militancy', 8],
  ['natural-disaster-and-weather', 'Natural disaster and weather', 7],
  ['accident', 'Accident', 9],
  ['protest-and-unrest', 'Protest and unrest', 7],
  ['courts-and-accountability', 'Courts and accountability', 11],
  ['crime', 'Crime', 14],
  ['health', 'Health', 6],
  ['public-services', 'Public services', 6],
  ['environment', 'Environment', 3],
  ['education', 'Education', 5],
  ['economy-and-development', 'Economy and development', 10],
  ['politics-and-governance', 'Politics and governance', 12],
  ['other', 'Other', 2],
];

const SPECIALS: [string, string][] = [
  ['PAKISTAN_WIDE', 'Pakistan-wide'],
  ['OUTSIDE_PAKISTAN', 'Outside Pakistan'],
  ['INDIAN_ADMINISTERED_KASHMIR', 'Indian-administered Kashmir'],
  ['UNPLACED', 'Unplaced'],
];

const LAST_DAY = '2026-12-28';
const DAYS = 14;

/** Days of December of which a Source's Articles are missing, though the made-up data has some. */
const MISSING: Record<string, [number, number][]> = {
  geo: [[18, 22]],
  app: [[17, 28]],
  roznama_dunya: [[19, 20], [22, 22]],
};

/** Area, Event type, Sources, and how many are usual: made up, not counted from the Articles. */
const STANDING_OUT: [string, string, number, number][] = [
  ['XJK.002', 'natural-disaster-and-weather', 11, 1.7],
  ['PAK.003.005', 'accident', 10, 1.4],
  ['PAK.003.005.003', 'accident', 8, 0.4],
  ['PAK.004.005.002', 'economy-and-development', 9, 2.2],
  ['PAK.004', 'health', 9, 3.1],
  ['PAK.005.003', 'public-services', 6, 0],
  ['PAK.002', 'protest-and-unrest', 6, 1.5],
  ['PAK.004.007', 'education', 5, 0.6],
];

function source(id: string, name: string, lang: string, state: Source['state'] = 'ok'): Source {
  const collected = { ok: '2026-12-28T15:00:00Z', quiet: '2026-12-27T03:30:00Z' };
  const note = state === 'blocked' ? 'The Source has refused requests since 25 Dec.' : null;
  const missing = (MISSING[id] ?? []).map(([from, to]) => ({ from: `2026-12-${from}`, to: `2026-12-${to}` }));
  return { id, name, lang, first_day: '2026-12-15', last_collected_at: state === 'ok' || state === 'quiet' ? collected[state] : '2026-12-25T11:00:00Z', state, note, missing };
}

const SOURCES: Source[] = [
  source('dawn', 'Dawn', 'en'),
  source('geo', 'Geo News', 'en'),
  source('tribune', 'Express Tribune', 'en'),
  source('the_news', 'The News', 'en'),
  source('app', 'APP', 'en', 'quiet'),
  source('the_nation', 'The Nation', 'en'),
  source('express_urdu', 'Express Urdu', 'ur'),
  source('independent_urdu', 'Independent Urdu', 'ur'),
  source('roznama_dunya', 'Roznama Dunya', 'ur'),
  source('jang', 'Jang', 'ur', 'blocked'),
  source('aaj', 'Aaj', 'ur'),
  source('khabrain', 'Khabrain', 'ur'),
];
/** In a language that isn't placed, and in one of which only the surest Articles are: every fourth, each in the next of these. */
const SUREST = { lang: 'ps', areas: ['PAK.003.001.001', 'PAK.003.007.005', 'PAK.003'] };
const LISTED_ONLY = [source('awami_awaz', 'Awami Awaz', 'sd'), source('khyber_pashto', 'Khyber News Pashto', 'ps')];

/** Names in the other languages of the portal. Balochi has none, and the others not for every area. */
const NAMES: Record<string, Names> = {
  Balochistan: { ur: 'بلوچستان', sd: 'بلوچستان', ps: 'بلوچستان', pnb: 'بلوچستان' },
  'Islamabad Capital Territory': { ur: 'وفاقی دارالحکومت اسلام آباد' },
  'Khyber Pakhtunkhwa': { ur: 'خیبر پختونخوا', sd: 'خيبر پختونخوا', ps: 'خيبر پښتونخوا', pnb: 'خیبر پختونخوا' },
  Punjab: { ur: 'پنجاب', sd: 'پنجاب', ps: 'پنجاب', pnb: 'پنجاب' },
  Sindh: { ur: 'سندھ', sd: 'سنڌ', ps: 'سند', pnb: 'سندھ' },
  'Azad Jammu and Kashmir': { ur: 'آزاد جموں و کشمیر', sd: 'آزاد ڪشمير', ps: 'ازاد کشمير', pnb: 'ازاد کشمیر' },
  'Gilgit-Baltistan': { ur: 'گلگت بلتستان', sd: 'گلگت بلتستان', ps: 'ګيلګيت بلتيستان', pnb: 'گلگت بلتستان' },
  Lahore: { ur: 'لاہور', sd: 'لاهور', ps: 'لاهور', pnb: 'لہور' },
  Karachi: { ur: 'کراچی', sd: 'ڪراچي', pnb: 'کراچی' },
  Peshawar: { ur: 'پشاور', sd: 'پشاور', ps: 'پېښور', pnb: 'پشاور' },
  Quetta: { ur: 'کوئٹہ', sd: 'ڪوئيٽا', ps: 'کوټه', pnb: 'کوئٹا' },
  Rawalpindi: { ur: 'راولپنڈی', sd: 'راولپنڊي', ps: 'راولپنډۍ', pnb: 'راولپنڈی' },
  Multan: { ur: 'ملتان', sd: 'ملتان', ps: 'مولتان', pnb: 'ملتان' },
  Faisalabad: { ur: 'فیصل آباد', sd: 'فيصل آباد', ps: 'فيصل آباد', pnb: 'فیصل آباد' },
  Hyderabad: { ur: 'حیدرآباد', sd: 'حيدرآباد', pnb: 'حیدر آباد' },
  Islamabad: { ur: 'اسلام آباد', sd: 'اسلام آباد', ps: 'اسلام آباد', pnb: 'اسلام آباد' },
  Sukkur: { ur: 'سکھر', sd: 'سکر', pnb: 'سکھر' },
  Nowshera: { ur: 'نوشہرہ', sd: 'نوشهره', ps: 'نوښار', pnb: 'نوشہرہ' },
};

// How often a place turns up, relative to an ordinary district.
const WEIGHTS: Record<string, number> = {
  'PAK.002.001.001': 70,
  'PAK.002': 6,
  'PAK.004': 40,
  'PAK.005': 24,
  'PAK.003': 22,
  'PAK.001': 14,
  'XJK.002': 3,
  'XJK.003': 3,
  'PAK.004.005.002': 60,
  'PAK.004.005': 8,
  'PAK.004.007.004': 22,
  'PAK.004.003.002': 10,
  'PAK.004.006.003': 9,
  'PAK.005.003': 45,
  'PAK.005.003.005': 10,
  'PAK.005.003.002': 6,
  'PAK.005.002.002': 8,
  PAKISTAN_WIDE: 70,
  OUTSIDE_PAKISTAN: 90,
  INDIAN_ADMINISTERED_KASHMIR: 9,
  UNPLACED: 60,
};

const EN_TITLES = [
  'Police register case after overnight incident in {place}',
  'Officials in {place} announce new measures for residents',
  'Residents of {place} protest over long power cuts',
  'Court adjourns hearing in high-profile {place} case until next week',
  'Heavy fog disrupts traffic on main roads near {place}',
  'Health department reports rise in seasonal illness in {place}',
  '{place} administration reviews security arrangements',
];

const UR_TITLES = [
  '{place} میں رات گئے پیش آنے والے واقعے کا مقدمہ درج کر لیا گیا',
  '{place} کے شہریوں کا بجلی کی طویل بندش کے خلاف احتجاج',
  '{place} کی عدالت نے اہم مقدمے کی سماعت آئندہ ہفتے تک ملتوی کر دی',
  'شدید دھند کے باعث {place} کی اہم شاہراہوں پر ٹریفک متاثر',
  '{place} میں موسمی بیماریوں کے مریضوں کی تعداد میں اضافہ',
  '{place} کی انتظامیہ نے سیکیورٹی انتظامات کا جائزہ لیا، حکام کو مزید ہدایات جاری',
];

const LISTED_TITLES: Record<string, string[]> = {
  sd: [
    'ڪراچي ۾ ٽريفڪ جي روانيءَ لاءِ نئون منصوبو تيار',
    'سکر ۾ شهرين جو بجليءَ جي ڊگهي بندش خلاف احتجاج ۽ ڌرڻو',
    'ڳوٺن ۾ پيئڻ جي صاف پاڻيءَ جي کوٽ، انتظاميه نوٽيس ورتو',
  ],
  ps: [
    'په ښار کې د برېښنا د اوږدې بندېدا پر ضد احتجاج وشو',
    'محکمې د قضيې اورېدنه تر راتلونکې اونۍ وځنډوله',
    'د ګڼې دوړې له امله پر لویو لارو ټرافیک ورو شو',
  ],
};

/** The headlines of these days are there in a language that no Source is in: made up, as if a model had translated them. */
const TRANSLATED = {
  days: { from: '2026-12-22', to: LAST_DAY },
  titles: {
    pnb: [
      '{place} وچ بجلی دی لمی بندش دے خلاف لوکاں دا احتجاج',
      '{place} دی عدالت نے وڈے مقدمے دی سماعت اگلے ہفتے تیکر ملتوی کر دتی',
      'دھند پاروں {place} دیاں وڈیاں سڑکاں تے ٹریفک متاثر',
    ],
  } as Record<string, string[]>,
};

/** The Article as a list in this language has it. Every second Article of those days is translated. */
function inLanguage(article: Article, lang: string | undefined): Article | null {
  if (!lang || article.lang === lang) return article;
  const titles = TRANSLATED.titles[lang];
  const { from, to } = TRANSLATED.days;
  if (!titles || !article.place || article.id % 2 || article.day < from || article.day > to) return null;
  const { name, names } = article.place;
  const title = titles[article.id % titles.length]!.replace('{place}', names?.[lang] ?? names?.ur ?? name);
  return { ...article, translated: { lang, title } };
}

function random(seed: number) {
  return () => {
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function weighted<T>(next: () => number, items: T[], weight: (item: T) => number): T {
  let roll = next() * items.reduce((sum, item) => sum + weight(item), 0);
  for (const item of items) {
    roll -= weight(item);
    if (roll < 0) return item;
  }
  return items[items.length - 1] as T;
}

/** The words that tell apart the headlines of one entry. */
const REWORDED: Record<string, string[]> = {
  en: ['{title}', '{title}, officials say', 'Update: {title}'],
  ur: ['{title}', '{title}، حکام', 'تازہ ترین: {title}'],
};

/** An Article and `size - 1` like it, each from another Source and a little older. The third is placed in the country. */
function likeIt(first: Article, size: number, id: number): Article[] {
  const others = SOURCES.filter((s) => s.lang === first.lang && s.id !== first.source);
  return others.slice(0, size - 1).map((src, i) => {
    const published = Date.parse(first.published_at) - (i + 1) * 47 * 60000;
    const [wide, name] = SPECIALS[0]!;
    return {
      ...first,
      id: id + i,
      title: REWORDED[first.lang]![i % 3]!.replace('{title}', first.title),
      url: `https://example.org/articles/${id + i}`,
      source: src.id,
      published_at: new Date(published).toISOString().replace('.000Z', 'Z'),
      day: new Date(published + 5 * 3600000).toISOString().slice(0, 10),
      place: i === 1 ? { id: wide, name, names: {} } : first.place,
    };
  });
}

/** Articles, and for those that share an entry, a number that they share. */
function makeArticles(areas: Area[], tehsils: string[]): { articles: Article[]; story: Map<number, number> } {
  const next = random(7);
  const places = [
    ...areas,
    ...SPECIALS.map(([id, name]) => ({ id, name, names: {}, level: 0, parent: null })),
  ];
  const made: Article[] = Array.from({ length: 2400 }, (_, index) => {
    const src = weighted(next, SOURCES, (s) => (s.state === 'ok' ? 4 : 1));
    const found = weighted(next, places, (p) => WEIGHTS[p.id] ?? (p.level === 3 ? 1.5 : 0.4));
    const place = found.level === 4 && !tehsils.includes(src.lang) ? places.find((p) => p.id === found.parent)! : found;
    const event = weighted(next, EVENTS, (e) => e[2])[0];
    const age = Math.floor(next() * DAYS);
    // 19:00 UTC is midnight in Pakistan, so every instant here falls on `day` there.
    const dayStart = Date.parse(`${LAST_DAY}T00:00:00Z`) - age * 86400000;
    const published = new Date(dayStart - 5 * 3600000 + Math.floor(next() * 86400) * 1000);
    const titles = src.lang === 'ur' ? UR_TITLES : EN_TITLES;
    const label = src.lang === 'ur' ? (NAMES[place.name]?.ur ?? 'ملک') : place.level ? place.name : 'the country';
    return {
      id: index + 1,
      title: (titles[Math.floor(next() * titles.length)] as string).replace('{place}', label),
      lang: src.lang,
      url: `https://example.org/articles/${index + 1}`,
      source: src.id,
      published_at: published.toISOString().replace('.000Z', 'Z'),
      time_known: true,
      day: new Date(dayStart).toISOString().slice(0, 10),
      event,
      place: { id: place.id, name: place.name, names: place.names },
    };
  });
  const story = new Map<number, number>();
  const sizes = [2, 3, 6];
  for (const first of made.filter((a) => a.id % 20 === 1)) {
    const more = likeIt(first, sizes[Math.floor(first.id / 20) % 3]!, made.length + 1);
    for (const a of [first, ...more]) story.set(a.id, first.id);
    made.push(...more);
  }
  // Some Sources give no time: only the day is known, stored as its midnight in Pakistan. Picked by id, as the
  // Articles without an event are, not by another random number, so the rest of the made-up data stays as it is.
  const articles = made.map((one) => {
    const a = one.id % 4 ? one : { ...one, event: null }; // about a quarter report no event
    if (a.id % 9) return a;
    const midnight = new Date(Date.parse(`${a.day}T00:00:00+05:00`)).toISOString().replace('.000Z', 'Z');
    return { ...a, time_known: false, published_at: midnight };
  });
  const listed = LISTED_ONLY.flatMap(({ id, lang }, n) =>
    Array.from({ length: 35 - 15 * n }, (_, i) => ({ source: id, lang, i })),
  );
  for (const { source, lang, i } of listed) {
    const id = articles.length + 1;
    const place = lang === SUREST.lang && i % 4 === 0 ? areas.find((a) => a.id === SUREST.areas[(i / 4) % 3]) : undefined;
    const published_at = new Date(Date.parse(`${LAST_DAY}T14:00:00Z`) - i * 7 * 3600000).toISOString().replace('.000Z', 'Z');
    articles.push({
      id,
      title: LISTED_TITLES[lang]![i % LISTED_TITLES[lang]!.length]!,
      lang,
      url: `https://example.org/articles/${id}`,
      source,
      published_at,
      time_known: true,
      day: new Date(Date.parse(published_at) + 5 * 3600000).toISOString().slice(0, 10),
      ...(place ? { event: 'crime', place: { id: place.id, name: place.name } } : { event: null, place: null }),
    });
  }
  return { articles, story };
}

const OUTSIDE = 'OUTSIDE_PAKISTAN';

const withArea = (params: URLSearchParams, area: string) => new URLSearchParams([...params, ['area', area]]);

class BadRequest extends Error {}

/** `notShown`: the tehsils that aren't on offer. */
export function createMock(shapes: ShapeProperties[], options: MockOptions = {}, notShown: ShapeProperties[] = []) {
  const tehsils = options.tehsils ?? [];
  const areas: Area[] = shapes.map((p) => ({
    id: p.id,
    level: p.level,
    name: p.name,
    names: p.names ?? NAMES[p.name] ?? {},
    parent: p.parent,
    ...(p.level === 4 && { shown: Object.fromEntries(tehsils.map((lang) => [lang, ['surest', false] as const])) }),
  }));
  const { articles, story } = makeArticles(areas, tehsils);
  articles.sort((a, b) => b.published_at.localeCompare(a.published_at) || b.id - a.id);
  const areaIds = new Set(areas.map((a) => a.id));
  const tree = buildTree(areas);
  const specialIds = new Set(SPECIALS.map(([id]) => id));

  const meta: Meta = {
    first_day: '2026-12-15',
    last_day: LAST_DAY,
    boundary_version: { name: 'HDX COD-AB Pakistan', valid_on: '2024-09-11', licence: 'CC BY-IGO 3.0' },
    event_types: EVENTS.map(([id, name]) => ({ id, name })),
    specials: SPECIALS.map(([id, name]) => ({ id, name })),
    subjects: Object.keys(SUBJECTS).map((id) => ({ id, languages: ['en', 'ur'] })),
    sources: [...SOURCES, ...LISTED_ONLY],
    languages: [
      { id: 'en', placed: true, tested: options.tested ?? true, searched: true, translated: null },
      ...LISTED_ONLY.map(({ lang }) => ({ id: lang, placed: lang === SUREST.lang, surest: lang === SUREST.lang, searched: false, translated: null })),
      { id: 'ur', placed: true, searched: true, translated: null },
      ...Object.keys(TRANSLATED.titles).map((id) => ({
        id,
        placed: true,
        searched: false,
        translated: { ...TRANSLATED.days, articles: articles.filter((a) => inLanguage(a, id)).length },
      })),
    ].sort((a, b) => (a.id < b.id ? -1 : 1)),
    articles: { processed: articles.length, waiting: 120, failed: 0 },
    gaps: [{ from: '2026-12-19', to: '2026-12-22' }],
    areas,
    retired: options.retired ?? {},
    not_shown: Object.fromEntries(notShown.map((p) => [p.id, p.parent!])),
    pending: options.pending ?? [],
  };

  const inside = (article: Article, area: string) =>
    article.place !== null && isInside(tree, article.place.id, area);

  /** Every fifth Article also names an area: picked by its id, so the rest of the made-up data stays as it is. */
  const names = (article: Article, area: string) => {
    const named = article.id % 5 ? null : areas[(article.id * 37) % areas.length]!.id;
    return !inside(article, area) && named !== null && isInside(tree, named, area);
  };

  const leftOut = (params: URLSearchParams) => params.get('exclude_outside_pakistan') === 'true';

  function filtered(params: URLSearchParams): { area: string | null; rows: Article[] } {
    const day = (name: string) => {
      const value = params.get(name);
      if (value !== null && !/^\d{4}-\d\d-\d\d$/.test(value)) throw new BadRequest(`bad ${name}: ${value}`);
      return value;
    };
    const known = (name: string, values: string[], ok: (value: string) => boolean) => {
      for (const value of values) if (!ok(value)) throw new BadRequest(`unknown ${name}: ${value}`);
      return values;
    };
    const from = day('from');
    const to = day('to');
    if (from && to && from > to) throw new BadRequest("'from' is after 'to'");
    const isEvent = (v: string) => v === NO_EVENT || EVENTS.some(([id]) => id === v);
    const isSource = (v: string) => meta.sources.some((s) => s.id === v);
    for (const [name, ok] of [['event', isEvent], ['source', isSource]] as const) {
      known(name, params.getAll(name), (v) => v === 'none' || ok(v));
      known(`not_${name}`, params.getAll(`not_${name}`), ok);
    }
    const [events, sources] = [readChoice(params, 'event'), readChoice(params, 'source')];
    const [lang] = known('lang', params.getAll('lang'), (v) => meta.languages!.some((l) => l.id === v));
    const [area = null] = known('area', params.getAll('area'), (v) => areaIds.has(v) || specialIds.has(v));
    const within = known('within', params.getAll('within'), (v) => areaIds.has(v));
    const [subject] = known('subject', params.getAll('subject'), (v) => v in SUBJECTS);
    const [mentioned] = known('mentioned', params.getAll('mentioned'), (v) => areaIds.has(v));
    const rows = articles.flatMap((a) => inLanguage(a, lang) ?? []).filter(
      (a) =>
        (!within.length || within.some((id) => inside(a, id))) &&
        (!mentioned || names(a, mentioned)) &&
        (!from || a.day >= from) &&
        (!to || a.day <= to) &&
        hasWords(a, params.get('q')) &&
        (!subject || SUBJECTS[subject]!.some((words) => hasWords(a, words))) &&
        (params.get('events_only') !== 'true' || a.event !== null) &&
        has(events, a.event ?? NO_EVENT) &&
        has(sources, a.source) &&
        (area ? inside(a, area) : !leftOut(params) || a.place?.id !== OUTSIDE),
    );
    return { area, rows };
  }

  /** The day's counts, for every day of the made-up data within the range. */
  function timeline(params: URLSearchParams): { days: Day[] } {
    const rows = filtered(params).rows.filter((a) => a.place);
    const [from, to] = [params.get('from') ?? '', params.get('to') ?? '9'];
    const days = Array.from({ length: DAYS }, (_, i) =>
      new Date(Date.parse(`${LAST_DAY}T00:00:00Z`) - (DAYS - 1 - i) * 86400000).toISOString().slice(0, 10),
    );
    return {
      days: days
        .filter((day) => day >= from && day <= to)
        .map((day) => ({ day, ...tally(rows.filter((a) => a.day === day)) })),
    };
  }

  // Every Source-report key holds its shown area, so sums over areas never count one twice.
  const tally = (rows: Article[]) => ({
    reports: new Set(rows.filter((a) => a.event).map((a) => `${a.source}|${a.place?.id}|${a.event}|${a.day}`)).size,
    articles: rows.length,
    no_event: rows.filter((a) => !a.event).length,
  });

  const grouped = (rows: Article[], key: (a: Article) => string): IdTally[] => {
    const groups = new Map<string, Article[]>();
    for (const row of rows) groups.set(key(row), [...(groups.get(key(row)) ?? []), row]);
    return [...groups].map(([id, group]) => ({ id, ...tally(group) }));
  };

  function counts(params: URLSearchParams): Counts {
    const { area, rows: listed } = filtered(params);
    const rows = listed.filter((a) => a.place);
    const isArea = area !== null && areaIds.has(area);
    const children = areas.filter((a) => a.parent === (isArea ? area : null));
    const own = (id: string) => rows.filter((a) => a.place!.id === id);
    const part = (one: Area) => {
      const here = rows.filter((r) => inside(r, one.id));
      return {
        id: one.id,
        ...tally(here),
        not_specified: areas.some((a) => a.parent === one.id) ? tally(own(one.id)).reports : 0,
        by_event: EVENTS.map(([id]) => ({ id, reports: tally(here.filter((r) => r.event === id)).reports })).filter((e) => e.reports),
      };
    };
    let notSpecified: Article[] = [];
    if (isArea) notSpecified = own(area);
    else if (area) notSpecified = rows;
    return {
      area,
      total: tally(rows),
      parts: children.map(part),
      not_specified: tally(notSpecified),
      areas: areas
        .filter((a) => !area || (a.id !== area && isInside(tree, a.id, area)))
        .map(part)
        .filter((p) => p.articles),
      specials: area
        ? []
        : SPECIALS.filter(([id]) => !leftOut(params) || id !== OUTSIDE).map(([id]) => ({ id, ...tally(own(id)) })),
      left_out:
        area || !leftOut(params) ? [] : [{ id: OUTSIDE, ...tally(filtered(withArea(params, OUTSIDE)).rows) }],
      by_event: grouped(
        rows.filter((a) => a.event),
        (a) => a.event as string,
      ),
      by_source: grouped(rows, (a) => a.source),
      not_placed: listed.length - rows.length,
    };
  }

  function page(params: URLSearchParams): ArticlePage {
    const since = params.get('new_since');
    const last = since === null ? 0 : Number(/^m(\d+)$/.exec(since)?.[1] ?? NaN);
    if (Number.isNaN(last)) throw new BadRequest('unknown mark');
    const all = filtered(params).rows;
    const rows = since === null ? all : all.filter((a) => a.id > last);
    const limit = Number(params.get('limit') ?? 50);
    if (!Number.isInteger(limit) || limit < 1 || limit > 200) throw new BadRequest('limit must be 1 to 200');
    const cursor = params.get('cursor');
    const start = cursor === null ? 0 : Number(/^o(\d+)$/.exec(cursor)?.[1] ?? NaN);
    if (Number.isNaN(start)) throw new BadRequest('unknown cursor');
    const end = start + limit;
    const entries = new Map<number, Entry & { also: Article[] }>(); // by story, or by Article where it has none
    for (const row of rows) {
      const key = story.get(row.id) ?? -row.id;
      const entry = entries.get(key);
      if (entry) entry.also.push(row);
      else entries.set(key, { ...row, also: [] });
    }
    return {
      total: rows.length,
      entries: entries.size,
      items: [...entries.values()].slice(start, end),
      next: end < entries.size ? `o${end}` : null,
      mark: cursor === null && since === null ? `m${articles.length}` : null,
    };
  }

  function standout(params: URLSearchParams) {
    const area = params.get('area');
    if (area && !areaIds.has(area)) throw new BadRequest(`unknown area: ${area}`);
    const asked = params.get('to');
    const to = asked && asked < LAST_DAY ? asked : LAST_DAY;
    const rows = STANDING_OUT.filter(([id]) => !area || isInside(tree, id, area)).map(([id, event, sources, usual]) => {
      const about = articles.filter((a) => inside(a, id) && a.place);
      const { place, event: _, ...headline } = about.find((a) => a.lang === params.get('ui')) ?? about[0]!;
      return { area: id, event, sources, articles: sources, usual, headline };
    });
    type Row = (typeof rows)[number];
    const within = (one: Row, other: Row) => one !== other && one.event === other.event && isInside(tree, one.area, other.area);
    return {
      from: new Date(Date.parse(`${to}T00:00:00Z`) - 86400000).toISOString().slice(0, 10),
      to,
      sources: 12,
      windows: 6,
      too_few_days: false,
      unread: false,
      rows: rows
        .filter((row) => !rows.some((other) => within(row, other)))
        .map((row) => ({
          ...row,
          inside: rows.filter((other) => within(other, row)).map((other) => ({ ...other, headline: other.headline.id === row.headline.id ? null : other.headline })),
        })),
    };
  }

  /** What is new in some places: everything of the last two days, or since a mark of a list. */
  function newIn(params: URLSearchParams) {
    const places = [...new Set(params.getAll('place'))];
    const unknown = places.find((id) => !areaIds.has(id));
    if (!places.length || places.length > 8 || unknown) throw new BadRequest(`unknown place: ${unknown}`);
    const since = params.get('since');
    const last = since === null ? null : Number(/^m(\d+)$/.exec(since)?.[1] ?? NaN);
    if (Number.isNaN(last)) throw new BadRequest('unknown mark');
    const known = last !== null && last <= articles.length;
    const from = new Date(Date.parse(`${LAST_DAY}T00:00:00Z`) - 86400000).toISOString().slice(0, 10);
    const lang = params.get('lang');
    const recent = articles.filter((a) => a.day >= from && a.event && a.place && (!lang || a.lang === lang) && (!known || a.id > last));
    return {
      mark: `m${articles.length}`,
      since_known: known,
      from,
      to: LAST_DAY,
      places: places.map((area) => {
        const here = recent.filter((a) => inside(a, area));
        const events = [...new Set(here.map((a) => a.event!))].map((event) => {
          const found = here.filter((a) => a.event === event);
          const [latest] = found.toSorted((a, b) => b.published_at.localeCompare(a.published_at));
          const { id, title, lang, url, source, published_at, time_known, day } = found.find((a) => a.lang === params.get('ui')) ?? latest!;
          return {
            event,
            sources: new Set(found.map((a) => a.source)).size,
            articles: found.length,
            last_at: latest!.published_at,
            time_known: latest!.time_known,
            headline: event === 'crime' ? null : { id, title, lang, url, source, published_at, time_known, day },
          };
        });
        const order = (e: (typeof events)[number]) => (e.event === 'other' ? 0 : e.sources);
        return { area, events: events.sort((a, b) => order(b) - order(a) || b.last_at.localeCompare(a.last_at)).slice(0, 3) };
      }),
    };
  }

  return function handle(url: URL): MockResponse {
    try {
      if (url.pathname === '/api/meta') return { status: 200, body: meta };
      if (url.pathname === '/api/counts') return { status: 200, body: counts(url.searchParams) };
      if (url.pathname === '/api/timeline') return { status: 200, body: timeline(url.searchParams) };
      if (url.pathname === '/api/change') return { status: 200, body: { change: null, reason: 'too_few_sources' } };
      if (url.pathname === '/api/standout') return { status: 200, body: standout(url.searchParams) };
      if (url.pathname === '/api/new') return { status: 200, body: newIn(url.searchParams) };
      if (url.pathname === '/api/articles') return { status: 200, body: page(url.searchParams) };
      return { status: 404, body: { detail: 'Not found' } };
    } catch (error) {
      if (error instanceof BadRequest) return { status: 422, body: { detail: error.message } };
      throw error;
    }
  };
}
