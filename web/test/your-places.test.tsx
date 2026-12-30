// @vitest-environment happy-dom
// "Your places": what a reader keeps in this browser, and what is new there.
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { buildTree, isInside } from '../src/areas.ts';
import { addDays, dayOf } from '../src/dates.ts';
import type { NewIn } from '../src/place/data.ts';
import { keep, parseKept, visitBefore } from '../src/place/kept.ts';
import { PlaceApp } from '../src/place/PlacePage.tsx';
import { ask, meta } from './fixtures.ts';

vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);

const LAHORE = 'PAK.004.005.002';
const SINDH = 'PAK.005';
const tree = buildTree(meta.areas);
const KEY = 'naaas-places';
const store = (value: object) => localStorage.setItem(KEY, JSON.stringify(value));
const stored = () => JSON.parse(localStorage.getItem(KEY)!);
const ago = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();

const storage = localStorage;
const refuse = () => {
  throw new Error('blocked');
};

let root: Root;
let asked: string[];
let instead: Record<string, () => { status: number; body: unknown }>;
beforeEach(() => {
  vi.stubGlobal('localStorage', storage);
  localStorage.clear();
  asked = [];
  instead = {};
  vi.stubGlobal('fetch', async (path: string) => {
    asked.push(path);
    const own = Object.entries(instead).find(([start]) => path.startsWith(start));
    const { status, body } = own ? own[1]() : ask(path);
    return { ok: status < 400, status, json: async () => body };
  });
  root = createRoot(document.body.appendChild(document.createElement('div')));
});
afterEach(() => {
  act(() => root.unmount());
  document.body.replaceChildren();
  vi.restoreAllMocks();
});

const settle = () => act(() => new Promise((done) => setTimeout(done, 0)));
let opened = 0;
async function open(path: string) {
  history.replaceState(null, '', path);
  await act(async () => root.render(<PlaceApp key={++opened} />));
  for (let i = 0; i < 4; i++) await settle();
}
const part = (title = 'Your places') => [...document.querySelectorAll('section')].find((s) => s.querySelector('h2')?.textContent === title);
const status = () => document.querySelector('.crumbs [role=status]')!.textContent;
const button = (text: string) => [...document.querySelectorAll('button')].find((b) => b.textContent === text);
const press = async (text: string) => {
  await act(async () => button(text)!.click());
  for (let i = 0; i < 4; i++) await settle();
};
const news = () => asked.filter((path) => path.startsWith('/api/new'));
const answer = (change: Partial<NewIn>, query = `place=${LAHORE}&ui=en`) => {
  const body = { ...(ask(`/api/new?${query}`).body as NewIn), ...change };
  instead['/api/new'] = () => ({ status: 200, body });
  return body;
};

describe('the button on the page of a place', () => {
  it('keeps the place and lets it go again', async () => {
    await open(`/place/${LAHORE}?ui=en`);
    await press('Add to your places');
    expect(stored().places).toEqual([LAHORE]);
    expect(button('Remove from your places')!.hasAttribute('aria-pressed')).toBe(false);
    await press('Remove from your places');
    expect(stored().places).toEqual([]);
    expect(button('Add to your places')).toBeDefined();
    expect(news()).toEqual([]);
  });

  it('is not on the page of Pakistan', async () => {
    await open('/place/pakistan?ui=en');
    expect(button('Add to your places')).toBeUndefined();
  });

  it('keeps no ninth, and says so', async () => {
    const eight = meta.areas.filter((a) => a.level === 3 && !isInside(tree, a.id, 'PAK.002') && a.id !== LAHORE).slice(0, 8).map((a) => a.id);
    store({ places: eight });
    await open(`/place/${LAHORE}?ui=en`);
    await press('Add to your places');
    expect(status()).toBe('You can keep up to 8 places.');
    expect(stored().places).toEqual(eight);
  });

  it('is not there when the browser keeps nothing', async () => {
    vi.stubGlobal('localStorage', { getItem: refuse, setItem: refuse, removeItem: refuse });
    await open(`/place/${LAHORE}?ui=en`);
    expect(document.querySelector('h1')!.textContent).toBe('Lahore district');
    expect(button('Add to your places')).toBeUndefined();
  });

  it('says so when the browser refuses to keep the place, and stays', async () => {
    await open(`/place/${LAHORE}?ui=en`);
    vi.stubGlobal('localStorage', { getItem: () => null, setItem: refuse });
    button('Add to your places')!.focus();
    await press('Add to your places');
    expect(document.activeElement).toBe(button('Add to your places'));
    expect(status()).toBe('Your places could not be saved in this browser.');
    vi.stubGlobal('localStorage', storage); // it has room again
    await press('Add to your places');
    expect(button('Remove from your places')).toBeDefined();
    expect(status()).toBe('');
  });
});

describe('what is kept', () => {
  it('is read whatever is there', () => {
    const none = { places: [], seen: null, before: null };
    for (const text of [null, '', 'no', '[]', '3', '{"places":"PAK.004"}', '{"seen":{"mark":1,"at":"x"}}', '{"before":{"mark":"m","at":"never"}}']) expect(parseKept(text), String(text)).toEqual(none);
    expect(parseKept('{"places":["PAK.004",3,"PAK.004"]}').places).toEqual(['PAK.004']);
  });

  it('is changed from what another tab wrote, and loses the places without a page only then', () => {
    store({ places: [LAHORE, 'PAK.004.005.002.009'], seen: { mark: 'm1', at: ago(5) } });
    expect(keep(tree, SINDH, true)).toBe('done');
    expect(stored()).toEqual({ places: [LAHORE, SINDH], seen: { mark: 'm1', at: expect.any(String) }, before: null });
  });
});

describe('a place kept that left the map', () => {
  it('is its successor from then on, and one whose successor is kept as well is there once', () => {
    const later = buildTree(meta.areas, { retired: { old: LAHORE, older: LAHORE }, not_shown: { hidden: LAHORE } });
    store({ places: ['old', SINDH, 'older', 'hidden'] });
    expect(keep(later, 'PAK.004', true)).toBe('done');
    expect(stored()!.places).toEqual([LAHORE, SINDH, 'PAK.004']);
  });
});

describe('the section', () => {
  it('is not there, and nothing is asked, without a place', async () => {
    await open('/place/pakistan?ui=en');
    expect(part()).toBeUndefined();
    store({ places: [], seen: { mark: 'm1', at: ago(500) } });
    await open('/place/pakistan?ui=en');
    expect(part()).toBeUndefined();
    expect(news()).toEqual([]);
  });

  it('comes first, with up to three Event types for each place, and the quiet places in one line', async () => {
    store({ places: [SINDH, LAHORE, 'PAK.001.001.002', 'XJK.003', 'PAK.004'] });
    const all = ask(`/api/new?place=${SINDH}&place=${LAHORE}&place=PAK.001.001.002&place=XJK.003&place=PAK.004&ui=en`).body as NewIn;
    all.places[2]!.events = [];
    all.places[3]!.events = [];
    all.places[4]!.events = [];
    instead['/api/new'] = () => ({ status: 200, body: all });
    await open('/place/pakistan?ui=en&days=7&event=');
    expect([...document.querySelectorAll('.place-page h2')].map((h) => h.textContent).slice(0, 2)).toEqual(['Your places', 'What stands out']);
    expect([...part()!.querySelectorAll('h3')].map((h) => h.textContent)).toEqual(['Sindh', 'Lahore district']);
    const first = all.places[0]!.events[0]!;
    const row = part()!.querySelector('li')!;
    expect(row.querySelector('.stand-out-count')!.textContent).toMatch(new RegExp(`^${first.sources} Sources? · `));
    expect(row.querySelector('.stand-out-headline')?.textContent ?? null).toBe(first.headline?.title ?? null);
    const quiet = part()!.querySelector('.your-quiet')!;
    expect(quiet.textContent).toMatch(/^Nothing new in .+ district, Gilgit-Baltistan and Punjab\.$/);
    expect(quiet.querySelectorAll('a')).toHaveLength(3);
  });

  it('leads to the place, and to its Articles from the first day looked at, all or of one Event type, in every language', async () => {
    store({ places: [LAHORE] });
    const { from, places } = answer({});
    await open('/place/pakistan?ui=en&days=2&level=district&events_only=true');
    const links = [...part()!.querySelectorAll('a')].filter((a) => !a.className);
    expect(links.map((a) => [a.textContent, a.getAttribute('href')])).toEqual([
      ['Lahore district', `/place/${LAHORE}?ui=en&days=2&not_event=NO_EVENT&lang=all&level=district`],
      ...places[0]!.events.map(({ event }) => [
        meta.event_types.find(({ id }) => id === event)!.name,
        `/place/${LAHORE}?ui=en&from=${from}&event=${event}&lang=all`,
      ]),
      ['More from Lahore district', `/place/${LAHORE}?ui=en&from=${from}&lang=all`],
    ]);
    expect(places[0]!.events.length).toBeGreaterThan(1);
  });

  it('counts every language, whatever news the page shows, and says so', async () => {
    store({ places: [LAHORE] });
    for (const [search, title, said] of [
      ['ui=en', 'Your places', 'All languages'],
      ['ui=ur&lang=ur', 'آپ کے مقامات', 'تمام زبانیں'],
      ['ui=pnb&lang=pnb', 'تہاڈیاں تھاواں', 'ساریاں بولیاں'],
    ] as const) {
      asked = [];
      await open(`/place/pakistan?${search}`);
      expect(news().map((path) => new URLSearchParams(path.split('?')[1]).get('lang')), search).toEqual([null]);
      expect(part(title)!.querySelector('.muted')!.textContent).toMatch(new RegExp(` · ${said}$`));
    }
  });

  it('is left out with a filter that it does not follow, and that is no visit', async () => {
    store({ places: [LAHORE], seen: { mark: 'm1', at: ago(500) } });
    for (const filter of ['&event=crime', '&source=dawn', '&q=fog', '&subject=fog_snow']) {
      await open(`/place/pakistan?ui=en${filter}`);
      expect(part(), filter).toBeUndefined();
    }
    expect(news()).toEqual([]);
    expect(stored().seen.mark).toBe('m1');
  });

  it('offers to try again, and what failed to load is no visit', async () => {
    store({ places: [LAHORE], seen: { mark: 'm1', at: ago(500) } });
    instead['/api/new'] = () => ({ status: 503, body: {} });
    await open('/place/pakistan?ui=en');
    expect(part()!.textContent).toContain('Try again');
    expect(stored()).toEqual({ places: [LAHORE], seen: { mark: 'm1', at: expect.any(String) } });
    instead = {};
    await press('Try again');
    expect(document.activeElement).toBe(part()!.querySelector('h2'));
    expect(new URLSearchParams(news().at(-1)!.split('?')[1]).get('since')).toBe('m1');
    expect(stored().before.mark).toBe('m1');
  });

  it('asks again without a place that was switched off meanwhile, and without a mark that the API refuses', async () => {
    const gone = 'PAK.001.001.002';
    store({ places: [gone, SINDH] });
    let areas = meta.areas;
    instead['/api/meta'] = () => ({ status: 200, body: { ...meta, areas } });
    instead['/api/new'] = () => {
      const refused = asked.at(-1)!.includes(gone) || asked.at(-1)!.includes('since=old');
      if (!refused) return ask(asked.at(-1)!);
      areas = meta.areas.filter((a) => a.id !== gone);
      return { status: 422, body: { detail: 'no' } };
    };
    await open('/place/pakistan?ui=en');
    expect(part()!.querySelector('[role=alert]')).toBeNull();
    expect(news().at(-1)).toBe(`/api/new?place=${SINDH}&ui=en`);
    store({ places: [SINDH], seen: { mark: 'old', at: ago(500) } });
    await open('/place/pakistan?ui=en');
    expect(news().slice(-1)).toEqual([`/api/new?place=${SINDH}&ui=en`]);
    expect(part()!.querySelector('[role=alert]')).toBeNull();
    expect(stored().before).toBeNull();
  });
});

describe('a visit', () => {
  it('begins half an hour after the last one, and shows what is new since then', () => {
    const [old, last] = [{ mark: 'm1', at: ago(500) }, { mark: 'm2', at: ago(29) }];
    store({ places: [LAHORE], seen: last, before: old });
    expect(visitBefore(Date.now())).toEqual(old);
    expect(visitBefore(Date.now() + 2 * 60_000)).toEqual(last);
    store({ places: [LAHORE], seen: last });
    expect(visitBefore(Date.now())).toBeNull();
    store({ places: [LAHORE], seen: { mark: 'm3', at: ago(-500) }, before: old }); // the clock was put back
    expect(visitBefore(Date.now())?.mark).toBe('m3');
  });

  it('begins when the tab is looked at, not when it opens behind another', async () => {
    const last = { mark: 'm1', at: ago(500) };
    store({ places: [LAHORE], seen: last });
    const tab = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    const look = () => act(() => document.dispatchEvent(new Event('visibilitychange')));
    await open('/place/pakistan?ui=en');
    expect(part()!.querySelector('h3')!.textContent).toBe('Lahore district');
    look();
    expect(stored().seen).toEqual(last);
    tab.mockReturnValue('visible');
    look();
    expect(stored()).toMatchObject({ seen: { mark: (ask(`/api/new?place=${LAHORE}`).body as NewIn).mark }, before: last });
  });

  it('does not begin in a tab that was closed before anyone looked', async () => {
    store({ places: [LAHORE], seen: { mark: 'm1', at: ago(500) } });
    const tab = vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('hidden');
    await open('/place/pakistan?ui=en');
    act(() => root.render(null));
    tab.mockReturnValue('visible');
    document.dispatchEvent(new Event('visibilitychange'));
    expect(stored().seen.mark).toBe('m1');
  });

  it('stays the same when the page is loaded again or its news is changed', async () => {
    store({ places: [LAHORE], seen: { mark: 'm10', at: ago(500) }, before: { mark: 'm1', at: ago(5000) } });
    await open('/place/pakistan?ui=en');
    await press('All languages'); // which changes nothing here
    await open('/place/pakistan?ui=en');
    expect(news().map((path) => new URLSearchParams(path.split('?')[1]).get('since'))).toEqual(['m10', 'm10']);
    expect(stored().before.mark).toBe('m10');
    expect(stored().seen.mark).toBe((ask(`/api/new?place=${LAHORE}`).body as NewIn).mark);
  });

  it('says since when it counts', async () => {
    const line = () => part()!.querySelector('.muted')!.textContent;
    const today = dayOf(Date.now());
    const visited = { mark: 'm1', at: '2026-12-20T16:00:00Z' };
    store({ places: [LAHORE], seen: visited });
    answer({ since_known: true, from: '2026-12-19' });
    await open('/place/pakistan?ui=en');
    expect(line()).toBe('New since 20 Dec 2026, 21:00 Pakistan time · All languages');
    store({ places: [LAHORE], seen: visited });
    answer({ since_known: true, from: '2026-12-22' }); // the API goes back two weeks at most
    await open('/place/pakistan?ui=en');
    expect(line()).toBe('New since 22 Dec 2026 · All languages');
    store({ places: [LAHORE], seen: visited });
    answer({ since_known: false, from: addDays(today, -1) }); // its database was built again
    await open('/place/pakistan?ui=en');
    expect(line()).toBe('From today and yesterday · All languages');
  });
});
