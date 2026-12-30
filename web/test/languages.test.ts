import { describe, expect, it, vi } from 'vitest';
import type { Meta, Source } from '../src/api-types.ts';
import { fetchArticles, fetchCounts, fetchNewCount } from '../src/api.ts';
import { ALL, isAll, NOTHING, only, type Choice } from '../src/choice.ts';
import { asked, defaultNews, moreInAll, newsFor, offered, opened, searchedIn, sourcesIn, tidied, withNews, withOnly, withSources, withUi, type Address } from '../src/languages.ts';
import { clearFilters, hasFilters, toSearch, type Query } from '../src/url-state.ts';
import { meta } from './fixtures.ts';

const nothing = { ui: null, news: null };
const open = (search: string, saved = {}, browser = 'en-GB') => opened(search, { ...nothing, ...saved }, browser);
const news = (address: Address, of: Meta = meta) => newsFor(address, of);
const withStates = (lang: string, state: Source['state']): Meta => ({
  ...meta,
  sources: meta.sources.map((s) => (s.lang === lang ? { ...s, state } : s)),
});

it('a word that the news of the portal cannot have is searched in all news', () => {
  const news = (search: string) => newsFor(opened(search, { ui: null, news: null }, 'en'), meta);
  expect(['?ui=en&q=fog', '?ui=ur&q=دھند', '?ui=ur&q=fog', '?ui=en&q=دھند', '?ui=sd&q=fog'].map(news)).toEqual(['en', 'ur', 'all', 'all', 'all']);
  expect(news('?ui=ur&lang=ur&q=fog')).toBe('ur'); // the reader's own choice stays
});

describe('the languages that a search knows', () => {
  const sindhiToo: Meta = { ...meta, languages: meta.languages!.map((l) => (l.id === 'sd' ? { ...l, searched: true } : l)) };
  const none = { lang: null, sources: ALL };

  it('are those that the API names, of the news asked for', () => {
    expect(searchedIn(meta, none)).toEqual({ languages: ['en', 'ur'], any: true });
    expect(searchedIn(sindhiToo, none).languages).toEqual(['en', 'sd', 'ur']);
    expect(searchedIn(meta, { ...none, lang: 'ur' })).toEqual({ languages: ['ur'], any: true });
    expect(searchedIn(meta, { ...none, sources: only('dawn') })).toEqual({ languages: ['en'], any: true });
    expect(searchedIn(meta, { ...none, lang: 'pnb' }).any).toBe(true); // translated from them
    for (const query of [{ ...none, lang: 'sd' }, { ...none, sources: only('awami_awaz') }]) {
      expect(searchedIn(meta, query)).toEqual({ languages: ['en', 'ur'], any: false });
      expect(searchedIn(sindhiToo, query)).toEqual({ languages: ['sd'], any: true });
    }
  });

  it('are English and Urdu for an API that names none', () => {
    const languages = meta.languages!.map(({ searched: _, ...l }) => l);
    expect(searchedIn({ ...meta, languages }, none).languages).toEqual(['en', 'ur']);
  });

  it('decide which news a portal searches', () => {
    expect(news(open('?ui=sd&q=مينهن'))).toBe('all');
    expect(news(open('?ui=sd&q=مينهن'), sindhiToo)).toBe('sd');
    expect(news(open('?ui=sd&q=fog'), sindhiToo)).toBe('all');
  });
});

describe('a Subject', () => {
  const withSubjects = (languages: string[], searchedToo: string[] = []): Meta => ({
    ...meta,
    subjects: [{ id: 'roads', languages }, { id: 'polio', languages: ['en'] }],
    languages: meta.languages!.map((l) => ({ ...l, searched: l.searched || searchedToo.includes(l.id) })),
  });
  const today = withSubjects(['en', 'ur', 'sd', 'ps']);
  const later = withSubjects(['en', 'ur', 'sd', 'ps'], ['sd', 'ps']);

  it('is looked for in the news of the portal, or in all news where that cannot have it', () => {
    const roads = ['?ui=en', '?ui=ur', '?ui=sd', '?ui=pnb'].map((ui) => open(`${ui}&subject=roads`));
    expect(roads.map((address) => news(address, today))).toEqual(['en', 'ur', 'all', 'all']);
    expect(roads.map((address) => news(address, later))).toEqual(['en', 'ur', 'sd', 'all']);
    expect(news(open('?ui=ur&subject=polio'), today)).toBe('all'); // no words for it in Urdu
    expect(news(open('?ui=sd&lang=sd&subject=roads'), today)).toBe('sd'); // the reader's own choice stays
  });

  it('opens in all news where a search knows the language of the portal, but the API does not name it for the Subject', () => {
    const tooFew = withSubjects(['en', 'ur'], ['sd', 'ps']);
    for (const ui of ['sd', 'ps']) {
      expect(news(open(`?ui=${ui}&subject=roads`), tooFew)).toBe('all');
      expect(offered(open(`?ui=${ui}`), tooFew)).toEqual(['roads', 'polio']);
      expect(offered(open(`?ui=${ui}&lang=${ui}`), tooFew)).toEqual([]);
    }
  });

  it('has the languages that it has words in and a search knows', () => {
    const none = { lang: null, sources: ALL };
    expect(searchedIn(today, { ...none, subject: 'roads' })).toEqual({ languages: ['en', 'ur'], any: true });
    expect(searchedIn(later, { ...none, subject: 'roads' }).languages).toEqual(['en', 'ps', 'sd', 'ur']);
    expect(searchedIn(today, { ...none, subject: 'polio' }).languages).toEqual(['en']);
    expect(searchedIn(today, { ...none, lang: 'ur', subject: 'polio' })).toEqual({ languages: ['en'], any: false });
    expect(searchedIn(today, { ...none, lang: 'pnb', subject: 'polio' }).any).toBe(true); // through the original's headline
  });

  it('is offered unless none of the news shown can have it', () => {
    const offers = (search: string, of: Meta) => offered(open(search), of);
    expect(offers('?ui=ur', today)).toEqual(['roads', 'polio']);
    expect(offers('?ui=en&lang=ur', today)).toEqual(['roads']);
    expect(offers('?ui=sd', today)).toEqual(['roads', 'polio']);
    expect(offers('?ui=sd&lang=sd', today)).toEqual([]);
    expect(offers('?ui=sd&lang=sd', later)).toEqual(['roads']);
    expect(offers('?ui=en&source=awami_awaz', today)).toEqual([]);
    expect(offers('?ui=en', { ...meta, subjects: undefined })).toEqual([]);
  });
});

describe('the portal language', () => {
  it.each([
    ['the address first', '?ui=en', 'ur', 'ur-PK', 'en'],
    ['then the saved choice', '', 'ur', 'en-GB', 'ur'],
    ["then the browser's first language", '', null, 'ur-PK', 'ur'],
    ['with Punjabi as it is written in Pakistan', '', null, 'pa-Arab-PK', 'pnb'],
    ['or as spoken there', '', null, 'pa-PK', 'pnb'],
    ['but not in another script', '', null, 'pa-Guru-IN', 'en'],
    ['then English', '', null, 'fr-FR', 'en'],
    ['an unknown one in the address is ignored', '?ui=fr', null, 'ur', 'ur'],
    ['an unknown saved one is ignored', '', 'fr', 'ur', 'ur'],
  ])('is %s', (_, search, ui, browser, expected) => expect(open(search, { ui }, browser).ui).toBe(expected));

  it('is English for a browser that names no language', () => expect(opened('', nothing, undefined).ui).toBe('en'));
});

describe('the news language', () => {
  it('follows the portal on a first visit', () => {
    expect(news(open('', {}, 'en-US'))).toBe('en');
    expect(news(open('', {}, 'ur'))).toBe('ur');
  });

  it('is what the reader picks, and following the portal again after picking its default', () => {
    const start = open('?ui=ur&event=crime');
    const all = withNews(start, 'all', meta);
    expect(toSearch(all)).toBe('?ui=ur&event=crime&lang=all');
    expect(news(all)).toBe('all');
    expect(withNews(all, 'ur', meta).lang).toBeNull();
    expect(withNews(all, 'en', meta).lang).toBe('en');
  });

  it('is the saved choice on a bare visit, which writes it into the address', () => {
    expect(toSearch(open('', { ui: 'ur', news: 'all' }))).toBe('?ui=ur&lang=all');
    expect(open('', { news: 'nonsense' }).lang).toBeNull();
  });

  it('is as sent in a shared link, whatever the reader saved', () => {
    const saved = { ui: 'en', news: 'en' };
    expect(news(open('?ui=ur&lang=all', saved))).toBe('all');
    expect(news(open('?ui=en&source=jang', saved))).toBe('ur');
    expect(news(open('?ui=ur', saved))).toBe('ur');
  });

  it('leaves the saved choice out of an address with other parameters', () => {
    const address = open('?area=PAK.004', { ui: 'ur', news: 'en' });
    expect(address).toMatchObject({ ui: 'ur', lang: null });
    expect(news(address)).toBe('ur');
  });

  it('switches with the portal unless it was chosen; the rest of the address stays', () => {
    const start = open('?ui=en&area=PAK.004&from=2026-12-20&event=crime');
    const switched = withUi(start, 'ur', meta);
    expect(news(switched)).toBe('ur');
    expect(switched).toMatchObject({ area: 'PAK.004', from: '2026-12-20', events: only('crime') });
    expect(news({ ...withNews(start, 'all', meta), ui: 'ur' })).toBe('all');
  });

  it('takes the page to the few days that were translated once the usual ones are later, and back', () => {
    vi.setSystemTime('2027-01-04T09:00:00Z');
    const now = { ...meta, last_day: '2027-01-04' };
    const start = open('?ui=pnb&event=crime');
    const there = withNews(start, 'pnb', now);
    expect(toSearch(there)).toBe('?ui=pnb&from=2026-12-22&to=2026-12-28&event=crime&lang=pnb');
    expect(toSearch(withNews(there, 'all', now))).toBe('?ui=pnb&event=crime');
    expect(withNews({ ...there, to: '2026-12-24' }, 'all', now)).toMatchObject({ from: '2026-12-22', to: '2026-12-24' }); // the reader's own days
    // Days that reach them stay.
    for (const days of ['days=all', 'from=2026-12-27', 'from=2026-12-01&to=2026-12-10']) {
      expect(toSearch(withNews(open(`?ui=pnb&${days}`), 'pnb', now)), days).toBe(`?ui=pnb&${days}&lang=pnb`);
    }
    vi.useRealTimers();
  });

  it('is that of the Sources a link names, unless a language is chosen too', () => {
    const of = (search: string) => news(open(search));
    expect(['?ui=en&source=dawn', '?ui=en&source=jang', '?ui=en&source=jang&source=aaj', '?ui=en&source=jang&source=dawn', '?ui=en&source=jang&lang=all'].map(of)).toEqual(['en', 'ur', 'ur', 'all', 'all']);
    // What is left out, or an empty list, says nothing about the language.
    expect(['?ui=en&not_source=jang', '?ui=en&source=none', '?ui=ur&source=none'].map(of)).toEqual(['en', 'en', 'ur']);
  });

  it('is all languages where the portal has no Source to collect from, but not during an outage', () => {
    expect(defaultNews('ur', withStates('ur', 'blocked'))).toBe('all');
    expect(defaultNews('en', withStates('ur', 'blocked'))).toBe('en');
    for (const state of ['quiet', 'limited', 'unreachable', 'stopped', 'paused'] as const) {
      expect(defaultNews('ur', withStates('ur', state)), state).toBe('ur');
    }
  });

  it('is the portal language wherever there is news in it, translated or not, and all languages where there is none', () => {
    expect(['en', 'ur', 'sd', 'ps', 'pnb', 'bal'].map((ui) => news(open(`?ui=${ui}`)))).toEqual([
      'en',
      'ur',
      'sd', // only listed
      'ps', // only the surest placed
      'pnb', // only translated headlines
      'all', // neither
    ]);
    // The API leaves out a language whose translations haven't come yet.
    const before = { ...meta, languages: meta.languages!.filter((l) => l.id !== 'pnb') };
    expect(news(open('?ui=pnb'), before)).toBe('all');
    // Headlines that were translated for a few days are what the page opens on while the days it shows have any of them.
    vi.setSystemTime('2027-01-04T09:00:00Z');
    expect(news(open('?ui=pnb'), { ...meta, last_day: '2027-01-03' })).toBe('pnb');
    expect(news(open('?ui=pnb'), { ...meta, last_day: '2027-01-04' })).toBe('all');
    vi.useRealTimers();
    // A Source is all that a language needs.
    const source = { ...meta.sources[0]!, id: 'new', lang: 'bal' };
    expect(news(open('?ui=bal'), { ...meta, sources: [...meta.sources, source] })).toBe('bal');
  });

  it('stays when one Source is chosen, if its headlines are translated into it', () => {
    const dawn = meta.sources.find((s) => s.id === 'dawn')!;
    expect(withOnly(open('?ui=pnb&lang=pnb'), dawn, meta)).toMatchObject({ lang: 'pnb', sources: only('dawn') });
    expect(withOnly(open('?ui=pnb&lang=ur'), dawn, meta).lang).toBe('en');
  });

  it('is not one of the filters that can be cleared', () => {
    const address = open('?ui=en&lang=ur&event=crime');
    expect(hasFilters(address)).toBe(true);
    expect(clearFilters(address)).toMatchObject({ lang: 'ur', events: ALL });
    expect(hasFilters(open('?ui=en&lang=ur'))).toBe(false);
  });
});

describe('the boxes of the Sources', () => {
  const ids = (of: string) => sourcesIn(meta, of).map((s) => s.id);
  const but = (...ids: string[]): Choice => ({ only: false, ids });

  it('are those that have the news shown', () => {
    expect(ids('en')).toEqual(meta.sources.filter((s) => s.lang === 'en').map((s) => s.id));
    expect(ids('sd')).toEqual(['awami_awaz']);
    expect(ids('all')).toHaveLength(meta.sources.length);
    expect(ids('pnb')).toHaveLength(meta.sources.length); // headlines are translated from any of them
    expect(ids('bal')).toEqual([]);
  });

  it.each(['?ui=en', '?ui=en&source=jang', '?ui=bal', '?ui=pnb', '?ui=ur&q=fog', '?ui=en&lang=ur', '?ui=en&source=jang&source=dawn'])(
    'never change the language of the news, however they are pressed: %s', (search) => {
      const start = open(search);
      const shown = news(start);
      const [one, two] = ids(shown);
      for (const choice of [ALL, NOTHING, only(one!), only(two ?? one!), but(one!), { only: true, ids: ids(shown) }]) {
        const after = withSources(start, choice, shown, meta);
        expect(news(after), JSON.stringify(choice)).toBe(shown);
        expect(after.sources).toEqual(choice);
      }
    });

  it('start ticked for other news, but for what the reader has chosen from it', () => {
    const start = open('?ui=en');
    const then = (sources: Choice, ...choices: string[]) => choices.reduce((state, choice) => withNews(state, choice, meta), { ...start, sources }).sources;
    expect([then(NOTHING, 'ur'), then(only('dawn'), 'ur'), then(but('dawn'), 'ur')].every(isAll)).toBe(true);
    expect(then(only('dawn'), 'all')).toEqual(only('dawn'));
    expect(then(but('dawn'), 'all')).toEqual(but('dawn'));
    expect(then({ only: true, ids: ['dawn', 'jang'] }, 'all', 'ur')).toEqual(only('jang'));
  });

  it('go with the news in another portal language, and stay with news that stays', () => {
    const to = (search: string, ui: 'ur' | 'sd') => {
      const next = withUi(open(search), ui, meta);
      return [news(next), next.sources];
    };
    expect(to('?ui=en&source=none', 'ur')).toEqual(['ur', ALL]);
    expect(to('?ui=en&not_source=dawn', 'ur')).toEqual(['ur', ALL]);
    expect(to('?ui=en&source=dawn', 'ur')).toEqual(['ur', ALL]);
    expect(to('?ui=en&source=jang', 'ur')).toEqual(['ur', only('jang')]);
    expect(to('?ui=en&lang=all&source=dawn', 'sd')).toEqual(['all', only('dawn')]);
    expect(withUi(open('?ui=en&source=dawn'), 'ur', null).sources).toEqual(only('dawn')); // the Sources aren't known yet
  });

  it('that the news shown does not have are no filter', () => {
    expect(tidied(open('?ui=en&not_source=jang&not_source=dawn'), meta).sources).toEqual(but('dawn'));
    expect(hasFilters(tidied(open('?ui=en&not_source=jang'), meta))).toBe(false);
    expect(tidied(open('?ui=en&lang=all&not_source=jang'), meta).sources).toEqual(but('jang'));
    expect(tidied(open('?ui=en&source=none'), meta).sources).toEqual(NOTHING);
  });

  it('say nothing about languages while none is ticked', () => {
    expect(asked(meta, { lang: null, sources: NOTHING })).toEqual(asked(meta, { lang: null, sources: ALL }));
    expect(searchedIn(meta, { lang: null, sources: NOTHING }).any).toBe(true);
    const urdu = but(...ids('ur'));
    expect(searchedIn(meta, { lang: null, sources: urdu }).languages).toEqual(['en']);
  });

  it('leave more news in other languages, unless only Sources of this one are ticked', () => {
    const more = (search: string) => moreInAll(open(search), news(open(search)), meta);
    expect(['?ui=en', '?ui=en&not_source=dawn', '?ui=pnb&source=dawn', '?ui=en&lang=ur&source=dawn'].map(more)).toEqual([true, true, true, true]);
    expect(['?ui=en&source=dawn', '?ui=en&source=jang', '?ui=en&lang=all'].map(more)).toEqual([false, false, false]);
  });
});

it('every request asks for the same news, and none carries `ui` or `lang=all`', async () => {
  const asked: URL[] = [];
  vi.stubGlobal('fetch', async (url: string) => {
    asked.push(new URL(url, 'http://localhost'));
    return Response.json({ total: 0 });
  });
  const { signal } = new AbortController();
  for (const search of ['?ui=ur', '?ui=ur&lang=all', '?ui=en&source=jang']) {
    const address = open(search);
    const shown = news(address);
    // As in App.tsx, where the whole address goes in: the serialiser must leave `ui` out.
    const query: Query = { ...address, lang: shown === 'all' ? null : shown };
    asked.length = 0;
    await fetchCounts(query, signal);
    await fetchArticles(query, null, signal);
    await fetchArticles(query, 'next', signal);
    await fetchNewCount(query, 'mark', signal);
    expect(asked).toHaveLength(4);
    for (const { searchParams } of asked) {
      expect(searchParams.has('ui')).toBe(false);
      expect(searchParams.get('lang')).toBe(search === '?ui=ur&lang=all' ? null : 'ur');
    }
  }
  vi.unstubAllGlobals();
});
