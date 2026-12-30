// The answers of the pilot, from a fixed set of Articles in memory. They follow the rules of the full version, question by question.

const OUTSIDE = 'OUTSIDE_PAKISTAN';
const NO_EVENT = 'NO_EVENT';
const NOTHING = 'none';
const DISTRICT = 3;
const TEHSIL = 4;
const DAY = 86_400_000;

export class BadRequest extends Error {}
const refuse = (detail) => {
  throw new BadRequest(detail);
};

const by = (...keys) => (a, b) => {
  for (const key of keys) {
    const [x, y] = [key(a), key(b)];
    if (x < y) return -1;
    if (x > y) return 1;
  }
  return 0;
};

const addDays = (day, n) => new Date(Date.parse(`${day}T00:00:00Z`) + n * DAY).toISOString().slice(0, 10);
const daysFrom = (from, to) => Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / DAY);
const todayInPakistan = () => new Date(Date.now() + 5 * 3_600_000).toISOString().slice(0, 10);

const LETTERS = new Map(
  [
    ['يىېۍێݔ', 'ی'],
    ['كڪ', 'ک'],
    ['ګ', 'گ'],
    ['هھۃةە', 'ہ'],
    ['ۆۏ', 'و'],
    ['ںڻڼݨ', 'ن'],
    ['ټٽ', 'ٹ'],
    ['ډڊ', 'ڈ'],
    ['ړڙ', 'ڑ'],
  ].flatMap(([from, to]) => [...from].map((letter) => [letter, to])),
);
for (let n = 0; n < 10; n++) for (const zero of [0x06f0, 0x0660]) LETTERS.set(String.fromCodePoint(zero + n), String(n));

/** One form for the letters and digits that English and Urdu headlines write in several ways. */
export const fold = (text) =>
  [
    ...text
      .normalize('NFKD')
      .replace(/(?<=[\u0600-\u06ff])['\u2018\u2019]+|['\u2018\u2019]+(?=[\u0600-\u06ff])/g, ' ')
      .replace(/[\u0300-\u036f\u0610-\u061a\u0640\u064b-\u065f\u0670\u06d6-\u06ed\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff'\u2018\u2019]/g, '')
      .toLowerCase(),
  ]
    .map((letter) => LETTERS.get(letter) ?? letter)
    .join('')
    .replace(/([a-z])-([0-9])/g, '$1$2')
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim();

const MOST_WORDS = 6;

/** Whether a headline has the words of a search, each at the beginning of one of its own. `words` begins and ends with a space. */
function searchFor(text) {
  const words = fold(text).split(' ').filter(Boolean).map((word) => word.slice(0, 100));
  if ([...words.join('')].length < 2 || words.length > MOST_WORDS) refuse(`'q' needs two letters or digits, and has at most ${MOST_WORDS} words`);
  const wanted = words.map((word) => ` ${word}${[...word].length > 1 ? '' : ' '}`);
  const joined = words.length === 2 ? ` ${words.join('')}` : null;
  return (title) => wanted.every((word) => title.includes(word)) || (joined !== null && title.includes(joined));
}

/** `removed`: addresses that aren't shown any more, since the news was packed. */
export function createApi({ since, days, langs, places, meta, news }, removed = new Set()) {
  const lastDay = addDays(since, days - 1);
  const dayAt = Array.from({ length: days }, (_, n) => addDays(since, n));
  const sources = meta.sources.map((s) => s.id);
  const events = meta.event_types.map((e) => e.id);
  const subjects = meta.subjects.map((s) => s.id);
  const areas = new Map(meta.areas.map((a) => [a.id, a]));
  const specials = new Map(meta.specials.map((s) => [s.id, s.name]));
  const children = new Map();
  for (const { id, parent } of meta.areas) children.set(parent, [...(children.get(parent) ?? []), id]);

  /** The area, then its parents up to the province. */
  const chains = new Map();
  for (const id of areas.keys()) {
    const chain = [];
    for (let at = id; at; at = areas.get(at).parent) chain.push(at);
    chains.set(id, chain);
  }
  /** The area and everything in it. */
  const insides = new Map();
  const inside = (id) => {
    if (!insides.has(id)) {
      const out = [id];
      for (const one of out) out.push(...(children.get(one) ?? []));
      insides.set(id, new Set(out));
    }
    return insides.get(id);
  };

  /** Newest first, as the file has them. */
  const rows = news.title.map((title, n) => ({
    n,
    title,
    url: news.url[n],
    words: ` ${news.words[n]} `,
    lang: langs[news.lang[n]],
    source: sources[news.source[n]],
    day: dayAt[news.day[n]],
    at: news.at[n],
    time_known: news.time_known[n] === 1,
    shown: places[news.shown[n]],
    event: news.event[n] < 0 ? null : events[news.event[n]],
    entry: news.entry[n] < 0 ? null : news.entry[n],
    text: news.text[n],
    length: news.length[n],
    names: news.names[n].map((place) => places[place]),
    subjects: news.subjects[n],
  })).filter((a) => !removed.has(a.url));

  function read(params) {
    const date = (name) => {
      const value = params.get(name) || null;
      if (value !== null && !(/^\d{4}-\d\d-\d\d$/.test(value) && !Number.isNaN(Date.parse(value)) && addDays(value, 0) === value)) refuse(`Not a day: ${name}`);
      return value;
    };
    const known = (name, ok) => {
      const values = params.getAll(name);
      for (const value of values) if (!ok(value)) refuse(`Unknown ${name}: ${value}`);
      return values;
    };
    const isEvent = (id) => id === NO_EVENT || events.includes(id);
    const isSource = (id) => sources.includes(id);
    const isArea = (id) => areas.has(id);
    const yes = (name) => ['true', '1', 'on', 'yes'].includes(params.get(name));
    const q = params.get('q');
    if (q && q.length > 100) refuse("'q' is too long");
    const filters = {
      from: date('from'),
      to: date('to'),
      event: known('event', (id) => id === NOTHING || isEvent(id)),
      not_event: known('not_event', isEvent),
      source: known('source', (id) => id === NOTHING || isSource(id)),
      not_source: known('not_source', isSource),
      lang: known('lang', (id) => langs.includes(id)).at(-1) ?? null,
      area: known('area', (id) => isArea(id) || specials.has(id)).at(-1) ?? null,
      within: known('within', isArea),
      mentioned: known('mentioned', isArea).at(-1) ?? null,
      subject: known('subject', (id) => subjects.includes(id)).at(-1) ?? null,
      events_only: yes('events_only'),
      exclude_outside: yes('exclude_outside_pakistan'),
      search: q ? searchFor(q) : null,
    };
    if (filters.from && filters.to && filters.from > filters.to) refuse("'from' is after 'to'");
    return filters;
  }

  /** The Articles that pass, newest first. */
  function select(f) {
    const tests = [];
    const [event, notEvent, source, notSource] = [f.event, f.not_event, f.source, f.not_source].map((values) => new Set(values));
    if (f.from) tests.push((a) => a.day >= f.from);
    if (f.to) tests.push((a) => a.day <= f.to);
    if (event.size) tests.push((a) => event.has(a.event ?? NO_EVENT));
    if (notEvent.size) tests.push((a) => !notEvent.has(a.event ?? NO_EVENT));
    if (f.events_only) tests.push((a) => a.event !== null);
    if (source.size) tests.push((a) => source.has(a.source));
    if (notSource.size) tests.push((a) => !notSource.has(a.source));
    if (f.lang) tests.push((a) => a.lang === f.lang);
    if (f.area) {
      const here = areas.has(f.area) ? inside(f.area) : new Set([f.area]);
      tests.push((a) => here.has(a.shown));
    } else if (f.exclude_outside) tests.push((a) => a.shown !== OUTSIDE);
    if (f.within.length) {
      const view = new Set(f.within.flatMap((id) => [...inside(id)]));
      tests.push((a) => view.has(a.shown));
    }
    if (f.mentioned) {
      const here = inside(f.mentioned);
      // An Article can name a tehsil that the map doesn't show.
      const named = (id) => here.has(id) || here.has(areas.get(id)?.parent ?? meta.not_shown[id]);
      tests.push((a) => !here.has(a.shown) && a.names.some(named));
    }
    if (f.subject) {
      const bit = 1 << subjects.indexOf(f.subject);
      tests.push((a) => a.subjects & bit);
    }
    if (f.search) tests.push((a) => f.search(a.words));
    return rows.filter((a) => tests.every((test) => test(a)));
  }

  /** Source-reports: one Source, shown area, Event type and day, with the Articles in each. */
  function reportsOf(found) {
    const reports = new Map();
    for (const { source, shown, event, day } of found) {
      const key = `${source}|${shown}|${event}|${day}`;
      const report = reports.get(key);
      if (report) report.articles++;
      else reports.set(key, { source, shown, event, day, articles: 1 });
    }
    return [...reports.values()];
  }

  const zero = () => ({ reports: 0, articles: 0, no_event: 0 });
  const add = (total, { event, articles }) => {
    if (event) total.reports++;
    else total.no_event += articles;
    total.articles += articles;
    return total;
  };
  const tally = (reports) => reports.reduce(add, zero());
  function grouped(reports, key) {
    const groups = new Map();
    for (const report of reports) {
      const id = key(report);
      if (!groups.has(id)) groups.set(id, zero());
      add(groups.get(id), report);
    }
    return groups;
  }

  function counts(f) {
    const reports = reportsOf(select(f));
    const own = grouped(reports, (r) => r.shown);
    const totals = new Map();
    const special = [];
    for (const [shown, row] of own) if (!areas.has(shown)) special.push({ id: shown, ...row });
    for (const report of reports) {
      for (const id of chains.get(report.shown) ?? []) {
        if (!totals.has(id)) totals.set(id, { id, ...zero(), not_specified: 0, by: new Map() });
        const total = totals.get(id);
        add(total, report);
        if (report.event) total.by.set(report.event, (total.by.get(report.event) ?? 0) + 1);
      }
    }
    const written = new Map(
      [...totals].map(([id, { by: found, ...total }]) => [
        id,
        {
          ...total,
          not_specified: children.has(id) ? (own.get(id)?.reports ?? 0) : 0,
          by_event: events.filter((e) => found.has(e)).map((e) => ({ id: e, reports: found.get(e) })),
        },
      ]),
    );
    const total = tally(reports);
    const isSpecial = f.area !== null && !areas.has(f.area);
    const around = f.area && !isSpecial ? inside(f.area) : null;
    const byEvent = grouped(reports.filter((r) => r.event), (r) => r.event);
    return {
      area: f.area,
      total,
      not_placed: 0,
      parts: isSpecial ? [] : (children.get(f.area) ?? []).map((id) => written.get(id) ?? { id, ...zero(), not_specified: 0, by_event: [] }),
      not_specified: isSpecial ? total : (own.get(f.area) ?? zero()),
      specials: f.area ? [] : special.sort(by((s) => s.id)),
      left_out: f.exclude_outside && !f.area ? [{ id: OUTSIDE, ...tally(reportsOf(select({ ...f, area: OUTSIDE }))) }] : [],
      areas: [...written.values()].filter(({ id }) => !f.area || (around?.has(id) && id !== f.area)).sort(by((a) => a.id)),
      by_event: events.filter((e) => byEvent.has(e)).map((id) => ({ id, ...byEvent.get(id) })),
      by_source: [...grouped(reports, (r) => r.source)].map(([id, t]) => ({ id, ...t })).sort(by((s) => -s.reports, (s) => s.id)),
    };
  }

  function timeline(f) {
    const found = grouped(reportsOf(select(f)), (r) => r.day);
    return dayAt
      .filter((day) => day >= meta.first_day && day <= meta.last_day && (!f.from || day >= f.from) && (!f.to || day <= f.to))
      .map((day) => ({ day, ...(found.get(day) ?? zero()) }));
  }

  const MOST_DAYS = 31;
  const FEWEST_SOURCES = 20;
  function change(f) {
    const none = (reason) => ({ change: null, reason });
    if (!f.from) return none('all_days');
    const last = meta.last_day;
    const to = f.to && f.to < last ? f.to : last;
    const length = daysFrom(f.from, to) + 1;
    if (length < 1) return none('no_news');
    if (length > MOST_DAYS) return none('too_long');
    const yesterday = addDays(todayInPakistan(), -1); // today isn't over
    const end = to < yesterday ? to : yesterday;
    const start = addDays(end, 1 - length);
    const first = addDays(start, -length);
    if (first < since) return none('before_the_site');
    const held = meta.sources.filter((s) => s.first_day && s.first_day <= first && !s.missing.some((run) => run.to >= first && run.from <= end));
    if (held.length < FEWEST_SOURCES) return none('too_few_sources');
    const compared = new Set(
      held
        .filter((s) => (!f.lang || s.lang === f.lang) && (!f.source.length || f.source.includes(s.id)) && !f.not_source.includes(s.id))
        .map((s) => s.id),
    );
    if (!compared.size) return none('no_source_chosen');
    const [ofEvent, ofArea] = [new Map(), new Map()];
    const count = (totals, id, present) => {
      if (!totals.has(id)) totals.set(id, { id, now: 0, before: 0 });
      totals.get(id)[present ? 'now' : 'before']++;
    };
    for (const report of reportsOf(select({ ...f, from: first, to: end }).filter((a) => compared.has(a.source)))) {
      if (!report.event) continue;
      count(ofEvent, report.event, report.day >= start);
      for (const area of chains.get(report.shown) ?? []) count(ofArea, area, report.day >= start);
    }
    return {
      reason: null,
      change: {
        now: { from: start, to: end },
        before: { from: first, to: addDays(start, -1) },
        sources: compared.size,
        by_event: events.filter((e) => ofEvent.has(e)).map((e) => ofEvent.get(e)),
        areas: [...ofArea.values()].sort(by((a) => a.id)),
      },
    };
  }

  const instant = (seconds) => new Date(seconds * 1000).toISOString().replace('.000Z', 'Z');

  function item(a) {
    const area = areas.get(a.shown);
    return {
      id: a.n + 1,
      title: a.title,
      lang: a.lang,
      url: a.url,
      source: a.source,
      published_at: instant(a.at),
      time_known: a.time_known,
      day: a.day,
      event: a.event,
      place: { id: a.shown, name: area?.name ?? specials.get(a.shown), names: area?.names ?? {} },
      translated: null,
    };
  }

  const SHORTENED = 0.75;
  function reprint(now, a) {
    const order_known = a.day !== now.day || (a.time_known && now.time_known);
    const differs = a.title !== now.title || a.text !== now.text;
    return { changed: order_known && differs && now.length >= SHORTENED * a.length, order_known };
  }

  function articles(f, params) {
    const limit = Number(params.get('limit') ?? 50);
    if (!Number.isInteger(limit) || limit < 1 || limit > 200) refuse("'limit' is from 1 to 200");
    const cursor = params.get('cursor');
    if (cursor !== null && !/^\d{1,9}$/.test(cursor)) refuse('Unknown cursor');
    const found = select(f);
    const under = new Map();
    const items = []; // the newest of each entry, or the Article itself
    for (const a of found) {
      if (a.entry === null) items.push(a);
      else if (under.has(a.entry)) under.get(a.entry).push(a);
      else {
        under.set(a.entry, []);
        items.push(a);
      }
    }
    const rest = cursor === null ? items : items.filter((a) => a.n > Number(cursor));
    const page = rest.slice(0, limit);
    return {
      total: found.length,
      entries: items.length,
      items: page.map((first) => {
        const newest = new Map(); // by Source
        for (const a of [first, ...(first.entry === null ? [] : under.get(first.entry))]) {
          const now = newest.get(a.source);
          if (now) now.shown.earlier.push({ ...item(a), ...reprint(now.a, a) });
          else newest.set(a.source, { a, shown: { ...item(a), earlier: [] } });
        }
        const [top, ...also] = [...newest.values()].map(({ shown }) => shown);
        return { ...top, also };
      }),
      next: rest.length > limit ? String(page.at(-1).n) : null,
      mark: null, // nothing new ever comes
    };
  }

  // What stands out: more Sources than usual on two days
  const WINDOW = 2;
  const BEFORE = 7;
  const FEWEST = 3;
  const MORE = 4;
  const TIMES = 2;
  const LEFT_OUT = ['crime', 'other'];
  const EXACT = 1e-9; // the API counts in fractions
  const COMMON = new Set('after and for killed over pakistan افراد اور بحق جاری جاں فیصلہ لیے میں پاکستان پنجاب کرنے کیلئے'.split(' '));

  function cellOf(shown) {
    let area = areas.get(shown);
    if (area?.level === TEHSIL) area = areas.get(area.parent);
    while (area?.parent && children.get(area.parent).length === 1 && areas.get(area.parent).name.startsWith(area.name)) area = areas.get(area.parent);
    return area?.id ?? null;
  }

  const wordsOf = (title) =>
    new Set((title.toLowerCase().match(/[\p{L}\p{N}_]+/gu) ?? []).filter((word) => ([...word].length > 2 || /^\p{Nd}+$/u.test(word)) && !COMMON.has(word)));
  function alike(one, other) {
    const [a, b] = [wordsOf(one.title), wordsOf(other.title)];
    const both = [...a].filter((word) => b.has(word)).length;
    return one.lang === other.lang && both > 0 && 2 * both >= Math.min(a.size, b.size);
  }

  function headline(found, languages) {
    const carriers = new Map();
    const entry = (a) => a.entry ?? `alone ${a.n}`;
    for (const a of found) carriers.set(entry(a), (carriers.get(entry(a)) ?? new Set()).add(a.source));
    const [best] = found.toSorted(by((a) => languages.indexOf(a.lang), (a) => -carriers.get(entry(a)).size, (a) => a.n));
    const { id, title, lang, url, source, published_at, time_known, day } = item(best);
    return { id, title, lang, url, source, published_at, time_known, day };
  }

  /** The numbers of the rows, two by two, whose Articles mostly also name the place of the other. */
  function sameNews(standing, present) {
    const same = new Set();
    const placesOf = ({ area }) => {
      const here = inside(area);
      return new Set([...here, ...Object.keys(meta.not_shown).filter((id) => here.has(meta.not_shown[id]))]);
    };
    const all = standing.map((row) => ({ row, places: placesOf(row) }));
    const share = (one, other) => {
      const own = present.filter((a) => a.event === one.row.event && one.places.has(a.shown));
      return 2 * own.filter((a) => a.names.some((id) => other.places.has(id))).length >= one.row.articles;
    };
    for (const one of all) {
      for (const other of all) {
        if (one !== other && one.row.event === other.row.event && share(one, other) && share(other, one)) same.add(`${one.row.area}|${other.row.area}|${one.row.event}`);
      }
    }
    return same;
  }

  function nested(standing, same) {
    const at = new Map(standing.map((row) => [`${row.area}|${row.event}`, row]));
    const top = [];
    for (const row of standing) {
      const around = chains.get(row.area).map((area) => at.get(`${area}|${row.event}`)).filter(Boolean);
      const largest = around.at(-1);
      largest.inside ??= [];
      if (largest === row) top.push(row);
      else largest.inside.push(row);
    }
    const above = [];
    for (const row of top.toSorted(by((r) => -r.sources))) {
      const over = above.find((r) => r.event === row.event && same.has(`${r.area}|${row.area}|${row.event}`));
      if (!over) above.push(row);
      else {
        over.inside.push(row, ...row.inside);
        delete row.inside;
      }
    }
    const left = top.filter((row) => row.inside);
    for (const row of left) {
      row.inside.sort(by((r) => -r.sources, (r) => r.area));
      const told = [row.headline];
      for (const smaller of row.inside) {
        if (told.some((other) => alike(smaller.headline, other))) smaller.headline = null;
        else told.push(smaller.headline);
      }
    }
    return left;
  }

  function standout(params) {
    const area = params.get('area');
    if (area !== null && !areas.has(area)) refuse(`Unknown area: ${area}`);
    const asked = read(new URLSearchParams(params.get('to') ? { to: params.get('to') } : {})).to;
    let to = asked && asked < meta.last_day ? asked : meta.last_day;
    if (to < since) to = since;
    let from = addDays(to, 1 - WINDOW);
    if (from < since) from = since;
    let first = addDays(from, -WINDOW * BEFORE);
    if (first < since) first = since;
    const back = (day) => Math.trunc(daysFrom(day, to) / WINDOW);
    const recent = rows.filter((a) => a.day >= first && a.day <= to);
    const windows = new Map([[0, new Set()]]);
    for (const a of recent) windows.set(back(a.day), (windows.get(back(a.day)) ?? new Set()).add(a.source));
    for (const n of [...windows.keys()]) if (n && addDays(from, -WINDOW * n) < since) windows.delete(n);
    const now = windows.get(0).size;
    const before = [...windows.keys()].filter((n) => n && windows.get(n).size * 2 >= now);

    const standing = [];
    if (before.length >= FEWEST) {
      const measure = (found) => {
        const reporting = new Map();
        for (const { a } of found) reporting.set(back(a.day), (reporting.get(back(a.day)) ?? new Set()).add(a.source));
        const usual = (before.reduce((sum, n) => sum + (reporting.get(n)?.size ?? 0) / windows.get(n).size, 0) / before.length) * now;
        const present = found.filter(({ a }) => back(a.day) === 0);
        return { sources: reporting.get(0)?.size ?? 0, articles: present.length, usual, present };
      };
      const cells = new Map();
      for (const a of recent) {
        const cell = a.event && !LEFT_OUT.includes(a.event) ? cellOf(a.shown) : null;
        if (!cell) continue;
        for (const larger of chains.get(cell)) {
          const key = `${larger}|${a.event}`;
          if (!cells.has(key)) cells.set(key, { area: larger, event: a.event, found: [] });
          cells.get(key).found.push({ cell, a });
        }
      }
      const told = new Set();
      for (const level of [DISTRICT, 2, 1]) {
        // A row tells its reports only to larger areas, so the order within one level doesn't matter.
        for (const one of [...cells.values()].filter((c) => areas.get(c.area).level === level)) {
          const left = one.found.filter(({ cell }) => !told.has(`${cell}|${one.event}`));
          const [every, rest] = [measure(one.found), measure(left)];
          if (rest.sources < MORE) continue;
          if (![rest, every].every((t) => t.sources - t.usual >= MORE - EXACT && t.sources >= TIMES * t.usual - EXACT)) continue;
          for (const { cell } of left) told.add(`${cell}|${one.event}`);
          standing.push({ area: one.area, event: one.event, sources: every.sources, articles: every.articles, usual: every.usual, present: rest.present });
        }
      }
      standing.sort(by((r) => Math.round((r.usual - r.sources) * 1e9), (r) => -r.sources, (r) => r.area, (r) => r.event));
    }
    const languages = [...new Set([params.get('ui') ?? 'en', 'ur', 'en'])];
    const listed = standing
      .filter((row) => !area || chains.get(row.area).includes(area))
      .map(({ present, usual, ...row }) => ({ ...row, usual: Number(usual.toFixed(2)), headline: headline(present.map(({ a }) => a), languages) }));
    const same = sameNews(listed, rows.filter((a) => a.day >= from && a.day <= to));
    return {
      from,
      to,
      sources: now,
      windows: before.length,
      too_few_days: before.length < FEWEST,
      unread: false,
      rows: nested(listed, same),
    };
  }

  const answers = {
    '/api/meta': () => meta,
    '/api/counts': (params) => counts(read(params)),
    '/api/timeline': (params) => ({ days: timeline(read(params)) }),
    '/api/change': (params) => change(read(params)),
    '/api/standout': standout,
    '/api/articles': (params) => articles(read(params), params),
  };
  /** Null for an address that there isn't. */
  return (path, params) => (Object.hasOwn(answers, path) ? answers[path](params) : null);
}
