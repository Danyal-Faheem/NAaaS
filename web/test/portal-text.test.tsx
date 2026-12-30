// The whole page as text, in each state. Latin letters in the other portals are text that never reached the catalogue.
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Entry } from '../src/api-types.ts';
import * as data from './fake-data.ts';

const { state } = data;

vi.mock('../src/map/MapView.tsx', () => ({ MapView: () => null })); // needs a browser; checked there
vi.mock('../src/useData.ts', async () => (await import('./fake-data.ts')).useData);

const { App } = await import('../src/App.tsx');

/** Visible text and labels in Latin letters that aren't marked as English. */
function english(html: string): string[] {
  const own = html.replace(/<(bdi|h3|option)\b[^>]* lang="en"[^>]*>.*?<\/\1>/g, '');
  const labels = [...own.matchAll(/ (?:aria-label|title|placeholder)="([^"]*)"/g)].map((m) => m[1]!);
  return [...labels, ...own.split(/<[^>]*>/)].filter((text) => /[A-Za-z]/.test(text.replace(/NAaaS|MIT/g, '')));
}

function render(search: string) {
  vi.stubGlobal('location', { search });
  return renderToStaticMarkup(<App />);
}

beforeEach(() => {
  data.reset();
  vi.stubGlobal('localStorage', { getItem: () => null });
  vi.stubGlobal('matchMedia', () => ({ matches: false }));
});
afterEach(() => vi.unstubAllGlobals());

describe.each(['ur', 'sd', 'ps', 'pnb', 'bal'])('the portal in %s', (ui) => {
  const check = (html: string) => {
    expect(html.length).toBeGreaterThan(300);
    expect(english(html)).toEqual([]);
  };

  it.each(['', '&lang=all', '&area=PAK.004.005.002', '&area=UNPLACED&source=dawn'])('has no English left: %s', (search) =>
    check(render(`?ui=${ui}${search}`)),
  );

  it('has none with no Articles, while loading, or after a failure', () => {
    state.empty = true;
    check(render(`?ui=${ui}&event=crime&area=PAK.004`));
    check(render(`?ui=${ui}&event=crime`));
    state.loaded = false;
    check(render(`?ui=${ui}`));
    state.failed = true;
    const html = render(`?ui=${ui}`);
    check(html);
    expect(html).not.toContain('bad from');
  });
});

const plain = (html: string) => html.replace(/<[^>]*>/g, '');

describe('an entry of the list', () => {
  const lahore = { id: 'PAK.004.005.002', name: 'Lahore', names: { ur: 'لاہور' } };
  const one = (id: number, source: string, more: Partial<Entry> = {}): Entry => ({
    id,
    source,
    title: `Headline ${id}`,
    lang: 'en',
    url: `https://example.org/${id}`,
    published_at: `2026-12-28T0${10 - id}:00:00Z`,
    time_known: true,
    day: '2026-12-28',
    event: 'crime',
    place: lahore,
    ...more,
  });
  const entry = (item: Entry, search = '?ui=en&lang=all') => {
    state.items = [item];
    return /<li class="article" .*<\/li>/.exec(render(search))![0];
  };
  const links = (html: string) => [...html.matchAll(/<a href="([^"]*)"[^>]*>(.*?)<\/a>/g)].map((m) => [m[1], plain(m[2]!)]);
  const also = [one(2, 'geo'), one(3, 'dawn')];

  it('with one Article is the same whether or not the API groups', () => {
    expect(entry(one(1, 'app', { also: [] }))).toBe(entry(one(1, 'app')));
    expect(links(entry(one(1, 'app')))).toEqual([['https://example.org/1', 'Headline 1']]);
  });

  it('with several gives each Source with its own link, headline and time, and says a shared type and place once', () => {
    const html = entry(one(1, 'app', { also }));
    expect(links(html)).toEqual([
      ['https://example.org/1', 'Headline 1'],
      ['https://example.org/1', 'APP: Headline 1'],
      ['https://example.org/2', 'Geo News: Headline 2'],
      ['https://example.org/3', 'Dawn: Headline 3'],
    ]);
    expect(html.match(/<time /g)).toHaveLength(1); // of the latest
    expect([...html.matchAll(/<li title="([^"]*)"/g)].map((m) => m[1])).toEqual([
      '28 Dec 2026, 14:00 Pakistan time', '28 Dec 2026, 13:00 Pakistan time', '28 Dec 2026, 12:00 Pakistan time',
    ]);
    expect(plain(html).match(/Lahore district/g)).toHaveLength(1);
    expect(html).not.toContain('aria-expanded');
  });

  it('shows every other type and place once', () => {
    const other = [one(2, 'geo', { event: null }), one(3, 'dawn', { event: null }), one(4, 'tribune', { place: { ...lahore, id: 'PAK.004' } })];
    const text = plain(entry(one(1, 'app', { also: other })));
    expect(text).toMatch(/CrimePlace: Lahore districtPlace: Punjab$/);
  });

  it('names an Event type once, with every place where it is reported', () => {
    const others = [one(2, 'geo', { event: 'accident' }), one(3, 'dawn', { event: 'accident', place: { ...lahore, id: 'PAK.004' } })];
    const html = entry(one(1, 'app', { also: others }));
    const what = (text: string) => text.split('<span class="what">').slice(1).map(plain);
    expect(what(html)).toEqual(['CrimePlace: Lahore district', 'AccidentPlace: Lahore districtPlace: Punjab']);
    expect(what(entry(one(1, 'app', { also: others.slice(0, 1) })))).toEqual(['CrimeAccidentPlace: Lahore district']); // types that share a place
    expect(what(entry(one(1, 'app', { also: others.slice(0, 1) }), '?ui=en&area=PAK.004.005.002'))).toEqual(['CrimeAccident']);
  });

  it('without what the reader has chosen, or an Event type where it has none', () => {
    const what = (item: Entry, search: string) => /class="article-facts".*<\/time>(.*)/.exec(entry(item, search))![1]!;
    expect(plain(what(one(1, 'app'), '?ui=en&area=PAK.004.005.002'))).toBe('Crime');
    expect(plain(what(one(1, 'app'), '?ui=en&event=crime'))).toBe('Place: Lahore district');
    expect(plain(what(one(1, 'app', { event: null }), '?ui=en'))).toBe('Place: Lahore district');
    expect(plain(what(one(1, 'app', { event: null }), '?ui=en&area=PAK.004.005.002'))).toBe('');
  });

  it('is set by the letters of its headline', () => {
    const set = (lang: string, title: string) => /<li class="article" dir="(\w+)"><h3 class="(\w+)" lang="(\w+)"/.exec(entry(one(1, 'jang', { lang, title })))!.slice(1);
    expect(set('ur', 'Two held in Lahore')).toEqual(['ltr', 'latin', 'en']);
    expect(set('ur', 'PTI کا احتجاج')).toEqual(['rtl', 'nastaliq', 'ur']);
  });

  describe('of a report that its Source published more than once', () => {
    const before = (id: number, more: Partial<Entry> = {}) => ({ ...one(id, 'app', more), changed: true, order_known: true });
    const facts = (item: Entry, search?: string) => plain(/<span class="earlier".*?<\/span>(?=<span class="what")/.exec(entry(item, search))?.[0] ?? '');

    it('names the Source once and links to each earlier version with its time', () => {
      const html = entry(one(1, 'app', { earlier: [before(2), before(3, { day: '2026-12-27', published_at: '2026-12-27T18:10:00Z' })] }));
      expect(plain(html).match(/APP/g)).toHaveLength(1);
      expect(links(html)).toEqual([
        ['https://example.org/1', 'Headline 1'],
        ['https://example.org/2', '13:00: Headline 2'],
        ['https://example.org/3', '27 Dec, 23:10: Headline 3'],
      ]);
      expect(plain(html)).toContain('Updated ·Earlier versions:13:00');
      expect(plain(html).match(/Place:/g)).toHaveLength(1);
    });

    it('says "Updated" only of one that changed, and the day where no hour is known', () => {
      expect(facts(one(1, 'app', { earlier: [{ ...before(2), changed: false }] }))).toBe('Earlier version:13:00: Headline 2');
      expect(facts(one(1, 'app', { earlier: [before(2, { time_known: false, day: '2026-12-27' })] }))).toBe('Updated ·Earlier version:27 Dec: Headline 2');
      expect(facts(one(1, 'app', { earlier: [] }))).toBe('');
    });

    it('calls none earlier where nobody knows which came first', () => {
      const beside = { ...before(3, { time_known: false }), changed: false, order_known: false };
      expect(facts(one(1, 'app', { earlier: [beside] }))).toBe('Also published:28 Dec: Headline 3');
      expect(facts(one(1, 'app', { earlier: [before(2), beside] }))).toBe('Updated ·Earlier version:13:00: Headline 2Also published:28 Dec: Headline 3');
    });

    it('names the day of a version from the day before the time that the entry shows', () => {
      const paper = one(2, 'app', { day: '2026-12-27', published_at: '2026-12-27T15:00:00Z', earlier: [before(3, { day: '2026-12-27', published_at: '2026-12-27T07:21:00Z' })] });
      expect(facts(one(1, 'geo', { also: [paper] }))).toBe('Updated ·Earlier version:APP 27 Dec, 12:21: Headline 3');
    });

    it('says of which Source it is where the entry has several', () => {
      const text = facts(one(1, 'geo', { also: [one(2, 'app', { earlier: [before(3)] })] }));
      expect(text).toBe('Updated ·Earlier version:APP 12:00: Headline 3');
    });

    it('is in the words of the portal', () => {
      expect(facts(one(1, 'app', { earlier: [before(2)] }), '?ui=ur&lang=all')).toContain('اپ ڈیٹ شدہ ·پچھلی اشاعت:');
    });
  });

  it('with more than three Sources offers the rest', () => {
    const many = [...also, one(4, 'tribune'), one(5, 'the_news')];
    expect(plain(entry(one(1, 'app', { also: many })))).toContain('2 more Sources: Headline 1');
    expect(entry(one(1, 'app', { also: many }))).toMatch(/<button[^>]*aria-expanded="false"/);
    expect(plain(entry(one(1, 'app', { also: many })))).not.toContain('Express Tribune');
    expect(plain(entry(one(1, 'app', { also: many }), '?ui=ur&lang=all'))).toContain('2 مزید میڈیا ادارے');
  });
});

describe('the news shown', () => {

  it('is named in the headline', () => {
    expect(plain(render('?ui=en'))).toMatch(
      /Source-reports in English, last 7 days\./,
    );
    expect(plain(render('?ui=en&lang=ur'))).toMatch(/Source-reports in Urdu,/);
    expect(plain(render('?ui=en&lang=all'))).toMatch(/Source-reports in all languages/);
  });

  it('is the one pressed in the header, whichever it is', () => {
    const pressed = (html: string) => [...html.matchAll(/aria-pressed="true">([^<]*(?:news|languages))</g)].map((m) => m[1]);
    expect(pressed(render('?ui=en'))).toEqual(['English news']);
    expect(pressed(render('?ui=en&lang=ur'))).toEqual(['Urdu news']);
    expect(pressed(render('?ui=en&lang=all'))).toEqual(['All languages']);
  });

  it('can be widened to all languages when it is little or none', () => {
    expect(plain(render('?ui=en'))).toMatch(/5 ArticlesCSV.*Show all languages/);
    expect(plain(render('?ui=en&lang=all'))).not.toContain('Show all languages');
    state.empty = true;
    expect(plain(render('?ui=en&days=all&source=jang&lang=en'))).toMatch(/No English Articles.*Show 12 in all languages/);
    expect(plain(render('?ui=en&days=all&source=jang&lang=all'))).toMatch(/No Articles.*Clear filters/);
  });
});
