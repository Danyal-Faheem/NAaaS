// @vitest-environment happy-dom
// The page with a map that says what the test tells it to, over the mock API.
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { MapView } from '../src/map/MapView.tsx';
import { ask, counts, features, meta } from './fixtures.ts';

type Props = Parameters<typeof MapView>[0];
const map = vi.hoisted(() => ({ props: null as unknown }));
const props = () => map.props as Props;

vi.mock('../src/map/MapView.tsx', () => ({
  MapView: (given: Props) => {
    map.props = given;
    return null;
  },
}));
vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);

const { App } = await import('../src/App.tsx');

let root: Root;
let asked: URL[];
let down = false;
/** The map's shapes don't come. */
let noShapes = false;
beforeEach(() => {
  localStorage.clear();
  map.props = null;
  down = noShapes = false;
  asked = [];
  vi.stubGlobal('fetch', async (path: string) => {
    const url = new URL(path, 'http://localhost');
    const geo = /^\/geo\/v2\/(\w+)\.geojson$/.exec(url.pathname)?.[1];
    if (geo && noShapes) return Response.json({}, { status: 503 });
    if (geo) return Response.json({ type: 'FeatureCollection', features: features(geo) });
    if (url.pathname !== '/api/meta') asked.push(url);
    if (down) return Response.json({}, { status: 503 });
    const { status, body } = ask(path);
    return Response.json(body, { status });
  });
  root = createRoot(document.body.appendChild(document.createElement('div')));
});
afterEach(() => act(() => root.unmount()));

const settle = async () => {
  const loaded = () => document.querySelector('.list')?.getAttribute('aria-busy') === 'false' && (noShapes || map.props !== null);
  do {
    await act(() => new Promise((resolve) => setTimeout(resolve)));
  } while (!loaded());
};
async function open(search: string) {
  history.replaceState(null, '', search);
  act(() => root.render(<App />));
  await settle();
  asked = [];
}
async function view(areas: string[] | null, left = false, at: Parameters<Props['onView']>[2] = null) {
  act(() => props().onView(areas, left, at));
  await settle();
}
const paths = () => asked.map((url) => `${url.pathname.slice(5)} ${url.searchParams.getAll('within')}`);
const text = (selector: string) => document.querySelector(selector)?.textContent;
const button = (label: string) => [...document.querySelectorAll('button')].find((b) => b.textContent === label)!;

it('the map stays the same one while a request fails and the next one runs', async () => {
  await open('?ui=en&area=PAK.004');
  const { shapes } = props();
  for (const [failing, days] of [[true, 'Last 2 days'], [false, 'All days']] as const) {
    down = failing;
    act(() => button(days).click());
    await settle();
    expect(document.querySelectorAll('.problem').length > 0).toBe(failing);
    expect(props().shapes).toBe(shapes);
  }
});

it('a change of view asks for Articles only, and not again for the same areas', async () => {
  await open('?ui=en');
  const totals = text('.totals');
  await view(null);
  expect(asked).toEqual([]);
  await view(['PAK.004', 'PAK.002']);
  await view(['PAK.004', 'PAK.002']);
  expect(paths()).toEqual(['articles PAK.004,PAK.002']);
  expect(text('.totals')).toBe(totals);
  expect(location.search).toBe('?ui=en');
});

it('a change of view asks for the counts too once they are two minutes old, however often the map moved since', async () => {
  const start = Date.now();
  const now = vi.spyOn(Date, 'now');
  await open('?ui=en');
  now.mockReturnValue(start + 100_000);
  await view(['PAK.004']);
  expect(paths()).toEqual(['articles PAK.004']);
  asked = [];
  now.mockReturnValue(start + 200_000);
  await view(['PAK.002']);
  expect(paths().sort()).toEqual(['articles PAK.002', 'counts ']);
  now.mockRestore();
});

it('new filters ask for both, and only the Articles are limited to the view', async () => {
  await open('?ui=en');
  await view(['PAK.004']);
  asked = [];
  act(() => (document.querySelector('.check input') as HTMLInputElement).click());
  await settle();
  expect(paths().sort()).toEqual(['articles PAK.004', 'counts ']);
});

describe('the link for somebody else', () => {
  const link = () => document.querySelector<HTMLAnchorElement>('.share a')!;
  const press = async () => {
    await act(async () => link().click());
    return link().textContent;
  };
  const real = globalThis.matchMedia;
  const give = (name: 'clipboard' | 'share', value: unknown) => Object.defineProperty(navigator, name, { configurable: true, value });
  afterEach(() => {
    for (const name of ['clipboard', 'share']) Reflect.deleteProperty(navigator, name);
    vi.stubGlobal('matchMedia', real);
  });

  it('has the dates, and the view once the reader has moved the map', async () => {
    await open('?ui=en&event=crime');
    const dates = '?ui=en&from=2026-12-22&to=2026-12-28&event=crime';
    expect(link().getAttribute('href')).toBe(`/${dates}`);
    await view(['PAK.004.005'], false, [73.12345, 30.5, 75, 32.25]);
    expect(link().getAttribute('href')).toBe(`/${dates}&view=73.123_30.5_75_32.25`);
    expect(location.search).toBe('?ui=en&event=crime');
    act(() => props().onSelect('PAK.004'));
    await settle();
    expect(link().getAttribute('href')).toBe(`/${dates}&area=PAK.004`);
  });

  it('opens the map at that view, and can be sent on, while the address no longer has it once the map can be moved', async () => {
    const address = '?ui=en&from=2026-12-22&to=2026-12-28';
    const shared = `${address}&view=73.123_30.5_75_32.25`;
    await open(shared);
    expect(props().start).toEqual([73.123, 30.5, 75, 32.25]);
    expect([location.search, link().getAttribute('href')]).toEqual([address, `/${shared}`]);
  });

  it('is copied, and says so', async () => {
    const copied: string[] = [];
    give('clipboard', { writeText: async (url: string) => void copied.push(url) });
    await open('?ui=en');
    expect(await press()).toBe('Copied');
    expect(copied).toEqual([link().href]);
  });

  it("opens the phone's own menu for a finger", async () => {
    const sent: ShareData[] = [];
    give('share', async (data: ShareData) => void sent.push(data));
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query === '(pointer: coarse)' }));
    await open('?ui=en');
    expect(await press()).toBe('Share');
    expect(sent).toEqual([{ title: 'Pakistan · NAaaS', url: link().href }]);
  });
});

it('more Articles come from the same areas', async () => {
  await open('?ui=en');
  await view(['PAK.004']);
  asked = [];
  act(() => button('Load more').click());
  expect(paths()).toEqual(['articles PAK.004']);
});

it('the first new Article gets the focus from "Load more", but takes it from nothing else', async () => {
  await open('?ui=en&lang=all&days=all');
  const last = () => document.querySelectorAll('.article').length;
  const shown = last();
  button('Load more').focus();
  act(() => button('Load more').click());
  await settle();
  expect(button('Load more')).toBeDefined();
  expect(document.activeElement).toBe(document.querySelectorAll('.article')[shown]!.querySelector('h3 a'));
  const more = last();
  act(() => button('Load more').click());
  document.querySelector<HTMLElement>('.about-button')!.focus();
  await settle();
  expect(last()).toBeGreaterThan(more);
  expect(document.activeElement).toBe(document.querySelector('.about-button'));
});

it('the first of the last Articles gets the focus from "Load more", which goes', async () => {
  await open('?ui=en&lang=all&days=all&event=health');
  const shown = document.querySelectorAll('.article').length;
  button('Load more').focus();
  act(() => button('Load more').click());
  await settle();
  expect(button('Load more')).toBeUndefined();
  expect([...document.querySelectorAll('.article')].indexOf(document.activeElement!.closest('.article')!)).toBe(shown);
});

it('nothing in view asks for nothing, says so, and offers the way back', async () => {
  await open('?ui=en');
  await view([]);
  expect(asked).toEqual([]);
  expect(text('#list-title')).toBe('No English Articles in view');
  const { visit } = props();
  act(() => button('Show all of Pakistan').click());
  await settle();
  expect(props().visit).toBe(visit + 1);
  expect(text('#list-title')).toMatch(/^[\d,]+ Articles$/);
});

it('leaving a chosen area clears it from the address without a step back, and keeps the view', async () => {
  await open('?ui=en&area=PAK.004&event=crime');
  await view(['PAK.004.005']);
  expect(asked.at(-1)!.searchParams.get('area')).toBe('PAK.004');
  const steps = history.length;
  asked = [];
  await view(['PAK.004', 'PAK.002'], true);
  expect(location.search).toBe('?ui=en&event=crime');
  expect(history.length).toBe(steps);
  expect(props().selected).toBeNull();
  expect(asked.at(-1)!.searchParams.getAll('within')).toEqual(['PAK.004', 'PAK.002']);
  expect(asked.some((url) => url.pathname === '/api/articles' && !url.searchParams.has('within'))).toBe(false);
});

it('choosing an area drops the limit of the view before', async () => {
  await open('?ui=en');
  await view(['PAK.005.003']);
  asked = [];
  act(() => props().onSelect('PAK.004'));
  await settle();
  expect(paths()).toContain('articles ');
});

it('a special value is nowhere on the map, so its list stays', async () => {
  await open('?ui=en&area=UNPLACED');
  await view(['PAK.004']);
  expect(asked).toEqual([]);
});

it('a list that fails to load leaves the counts', async () => {
  await open('?ui=en');
  const totals = text('.totals');
  down = true;
  await view(['PAK.004']);
  expect(text('.list')).toContain('The data service is not responding.');
  expect(text('.totals')).toBe(totals);
  expect(props().tallies).not.toBeNull();
});

it.each(['subject=fog_snow', 'q=fog', 'subject=fog_snow&event=NO_EVENT'])(
  'with a Subject or a word, the total has the Articles that report no event, which no circle counts: %s',
  async (filter) => {
    await open(`?ui=en&${filter}`);
    const total = /^([\d,]+) Source-reports in English from ([\d,]+) Articles, plus ([\d,]+) that report no event, last 7 days\.$/;
    expect(text('.totals')).toMatch(total);
    const [reports, from, none] = total.exec(text('.totals')!)!.slice(1).map(Number) as [number, number, number];
    expect(reports > 0).toBe(!filter.includes('NO_EVENT'));
    expect(`${from + none} headlines`).toBe(/^[\d,]+ headlines/.exec(text('#list-title')!)![0]);
  },
);

it('that total names all languages too, but not one that the headlines are only translated into', async () => {
  await open('?ui=ur&lang=all&subject=fog_snow');
  expect(text('.totals')).toMatch(/^تمام زبانوں کی [\d,]+ خبروں سے [\d,]+ میڈیا رپورٹس، اس کے علاوہ [\d,]+ خبروں میں کسی واقعے کا ذکر نہیں، /);
  act(() => root.unmount());
  root = createRoot(document.body.appendChild(document.createElement('div')));
  await open('?ui=en&lang=pnb&subject=fog_snow');
  expect(text('.totals')).toMatch(/^[\d,]+ Source-reports? from [\d,]+ Articles?, plus /);
});

it('the total has no word on them otherwise', async () => {
  for (const filter of ['', '&event=NO_EVENT', '&subject=fog_snow&not_event=NO_EVENT']) {
    await open(`?ui=en${filter}`);
    expect(text('.totals'), filter).toMatch(/^[\d,]+ Source-reports in English, last 7 days\.$/);
    act(() => root.unmount());
    root = createRoot(document.body.appendChild(document.createElement('div')));
  }
});

it.each([
  ['?ui=en', null, /^[\d,]+ Articles$/, null],
  ['?ui=en', ['PAK.004.005.002'], /^[\d,]+ Articles in view$/, 'Show all of Pakistan'],
  ['?ui=en&area=PAK.004', null, /^[\d,]+ Articles in Punjab$/, null],
  ['?ui=en&area=PAK.004', ['PAK.004.005', 'PAK.004.007'], /^[\d,]+ Articles in view$/, 'Show all of Punjab'],
  ['?ui=en&area=PAK.004.005&q=fog', null, /^[\d,]+ headlines with “fog” in Lahore division$/, 'Show all languages'],
  ['?ui=en&area=PAK.004.005&q=zebra', ['PAK.004.005.002'], /^No English headlines with “zebra” in view$/, 'Clear filters'], // the rest of the division has none either
  ['?ui=en&q=zebra', null, /^No English headlines with “zebra”$/, 'Clear filters'],
  ['?ui=ur&subject=polio', null, /^"پولیو اور حفاظتی ٹیکے" پر کوئی اردو سرخی نہیں$/, 'فلٹر ہٹائیں'],
  ['?ui=sd&subject=polio&lang=sd', null, /^"پوليو ۽ حفاظتي ٽڪا" بابت ڪا انگريزي يا اردو سرخي ناهي$/, 'فلٽر هٽايو'],
  ['?ui=en&q=zebra&lang=all', null, /^No English or Urdu headlines with “zebra”$/, 'Clear filters'],
  // Neither other days nor other areas can help where no headline is searched.
  ['?ui=sd&q=zebra&lang=sd', null, /^"zebra" واري ڪا انگريزي يا اردو سرخي ناهي$/, 'فلٽر هٽايو'],
  ['?ui=en&q=zebra&source=awami_awaz', null, /^No English or Urdu headlines with “zebra”$/, 'Clear filters'],
  ['?ui=ur&area=PAK.004', null, /^پنجاب: [\d,]+ خبریں$/, null],
  ['?ui=ur', ['PAK.004.005.002'], /^نقشے کے اس حصے میں [\d,]+ خبریں$/, 'پاکستان: سب دکھائیں'],
])('the heading of the list: %s %s', async (search, areas, heading, way) => {
  await open(search);
  if (areas) await view(areas);
  await settle(); // an empty list asks what other ways lead to
  expect(text('#list-title')).toMatch(heading);
  expect(text('.list-ways button') ?? null).toBe(way);
});

it('the focus goes to the heading of what "Try again" loads', async () => {
  await open('?ui=en&event=crime');
  for (const name of ['Try again', 'Clear filters']) {
    down = true;
    act(() => (document.querySelector('.check input') as HTMLInputElement).click());
    await settle();
    down = false;
    const pressed = [...document.querySelectorAll<HTMLElement>('.list button')].find((b) => b.textContent === name)!;
    pressed.focus();
    act(() => pressed.click());
    await settle();
    expect(document.querySelector('[role="alert"]')).toBeNull();
    expect(document.activeElement, name).toBe(document.querySelector('#list-title'));
  }
});

it.each([
  ['', 'What stands out'],
  ['&source=dawn', 'More about Pakistan'], // whose page can't have it then
  ['&area=PAK.004', 'More about Punjab'],
])('the link to the page of a place names what is there: %s', async (search, name) => {
  await open(`?ui=en${search}`);
  expect(text('.crumbs > a')).toBe(name);
});

describe('the link to "Your places"', () => {
  const mark = `m${meta.articles.processed - 300}`; // all but the last Articles
  const visited = { places: ['PAK.004', 'PAK.004.005.002'], seen: { mark, at: '2026-12-28T10:00:00.000Z' }, before: { mark: 'm1', at: '2026-12-20T10:00:00.000Z' } };
  const asksNew = () => asked.filter((url) => url.searchParams.get('new_since') === mark);
  /** Like `open`, which forgets what was asked. */
  const show = async (search: string) => {
    history.replaceState(null, '', search);
    act(() => root.render(<App />));
    await settle();
    await settle();
  };

  const links = () => [...document.querySelectorAll('.crumbs > a')].map((a) => [a.textContent, a.getAttribute('href')]);
  const keep = (places: string[]) => localStorage.setItem('naaas-places', JSON.stringify({ places }));

  it('stands before the other one once a place is kept, and only beside the name of the country', async () => {
    keep([]);
    await open('?ui=en&days=2');
    expect(links()).toEqual([['What stands out', '/place/pakistan?ui=en&days=2']]);
    keep(['PAK.004']);
    act(() => void dispatchEvent(new Event('pageshow'))); // back from the page of a place
    expect(links()).toEqual([
      ['Your places', '/place/pakistan?ui=en&days=2'],
      ['What stands out', '/place/pakistan?ui=en&days=2'],
    ]);
    act(() => props().onSelect('PAK.005'));
    await settle();
    expect(links().map(([name]) => name)).toEqual(['More about Sindh']);
  });

  it('says how much is new there since it was last seen, each Article once, and that is no visit', async () => {
    const stored = JSON.stringify(visited);
    localStorage.setItem('naaas-places', stored);
    await show('?ui=en&lang=en&event=crime');
    const since = `within=PAK.004&new_since=${mark}&not_event=NO_EVENT&limit=1`;
    const { total } = ask(`/api/articles?${since}`).body as { total: number };
    expect(total).toBeGreaterThan(0);
    expect(text('.to-yours .new-ones')).toBe(` · ${total} new`);
    expect(asksNew().map((url) => url.search)).toEqual([`?not_event=NO_EVENT&within=PAK.004&within=PAK.004.005.002&new_since=${mark}&limit=1`]);
    expect(localStorage.getItem('naaas-places')).toBe(stored);
  });

  it('has no number where nothing is new, before the first visit, or for a mark that the API refuses', async () => {
    for (const seen of [{ ...visited.seen, mark: 'm9999999' }, null, { ...visited.seen, mark: 'old' }]) {
      act(() => root.unmount());
      root = createRoot(document.body.appendChild(document.createElement('div')));
      localStorage.setItem('naaas-places', JSON.stringify({ ...visited, seen }));
      await show('?ui=en');
      expect(text('.to-yours'), seen?.mark).toBe('Your places');
    }
  });

  it('stays with a filter, and leads to the page without it, which has no such section else', async () => {
    keep(['PAK.004']);
    await open('?ui=en&days=2&event=crime&source=dawn&q=fog&lang=en');
    expect(links()[0]).toEqual(['Your places', '/place/pakistan?ui=en&days=2&lang=en']);
  });
});

it.each([
  ['.rail-head', () => document.querySelector('.rail-head h2')],
  ['.rail-end', () => document.querySelector('.rail-end button')],
])('the focus stays in the filters when "Clear filters" goes: %s', async (place, next) => {
  await open('?ui=en&event=crime');
  const clear = document.querySelector<HTMLElement>(`${place} .link`)!;
  clear.focus();
  act(() => clear.click());
  await settle();
  expect(clear.isConnected).toBe(false);
  expect(document.activeElement).toBe(next());
});

it('the focus goes to the heading of the page once "Try again" has led to one', async () => {
  const working = globalThis.fetch;
  vi.stubGlobal('fetch', async () => Response.json({}, { status: 503 }));
  history.replaceState(null, '', '?ui=en');
  const wait = () => act(() => new Promise((resolve) => setTimeout(resolve)));
  act(() => root.render(<App />));
  await wait();
  vi.stubGlobal('fetch', working);
  button('Try again').focus();
  act(() => button('Try again').click());
  await wait();
  await settle();
  expect(document.activeElement).toBe(document.querySelector('h1'));
});

it('the list is there without the map, which can be tried again', async () => {
  noShapes = true;
  await open('?ui=en');
  await settle();
  expect(document.querySelectorAll('.article').length).toBeGreaterThan(5);
  expect(text('.totals')).toContain('Source-reports');
  await vi.waitFor(() => expect(text('.map [role=alert]')).toContain('The data service is not responding.'), 10_000);
  noShapes = false;
  act(() => button('Try again').click());
  expect(document.activeElement).toBe(document.querySelector('.stage'));
  await settle();
  expect(props().tallies).not.toBeNull();
});

it('the map loads only once the list is there, or has failed', async () => {
  const usual = globalThis.fetch;
  let answer = () => {};
  const shapes: string[] = [];
  vi.stubGlobal('fetch', async (path: string) => {
    if (path.startsWith('/geo/')) shapes.push(path);
    if (path.startsWith('/api/articles')) await new Promise<void>((done) => (answer = done));
    return usual(path);
  });
  const wait = () => act(() => new Promise((resolve) => setTimeout(resolve, 20)));
  for (const fails of [false, true]) {
    shapes.length = 0;
    history.replaceState(null, '', '?ui=en');
    act(() => root.render(<App key={String(fails)} />));
    await wait();
    expect([shapes, document.querySelector('.map')!.getAttribute('aria-busy')]).toEqual([[], 'true']);
    down = fails;
    answer();
    await vi.waitFor(async () => {
      await wait();
      expect(shapes.length).toBeGreaterThan(0);
    }, 10_000);
    down = false;
  }
});

describe('an empty list', () => {
  const QUIET = 'PAK.004.005.002';
  /** How many Articles the area has in one language, in all of them, and in one language over all days. */
  let there: { inOne: number; inAll: number | null; ever: number };
  beforeEach(() => {
    there = { inOne: 0, inAll: 0, ever: 0 };
    const usual = globalThis.fetch;
    vi.stubGlobal('fetch', async (path: string) => {
      const answer = await usual(path);
      const { pathname, searchParams: has } = new URL(path, 'http://localhost');
      if (pathname === '/api/counts') {
        const body = await answer.json();
        return Response.json({ ...body, areas: body.areas.filter(({ id }: { id: string }) => id !== QUIET) });
      }
      if (pathname !== '/api/articles' || has.get('area') !== QUIET) return answer;
      const total = !has.has('lang') ? there.inAll : has.has('from') ? there.inOne : there.ever;
      if (total === null) return Response.json({}, { status: 503 });
      return total ? Response.json({ ...(await answer.json()), total }) : Response.json({ total: 0, items: [], next: null, mark: null });
    });
  });
  const ways = () => [...document.querySelectorAll('.list-ways button')].map((b) => b.textContent);
  const see = async (search: string) => {
    act(() => root.unmount());
    root = createRoot(document.body.appendChild(document.createElement('div')));
    await open(search);
    await settle();
  };

  it('names the language, keeps its total, and says how many Articles there are elsewhere, the larger number first', async () => {
    Object.assign(there, { inAll: 53, ever: 1 });
    await see(`?ui=en&area=${QUIET}`);
    expect(text('#list-title')).toBe('No English Articles in Lahore district');
    expect(text('.totals')).toBe('0 Source-reports in English, last 7 days.');
    expect(ways()).toEqual(['Show 53 in all languages', 'Show 1 from all days']);
    there.ever = 60;
    await see(`?ui=ur&area=${QUIET}`);
    expect(text('#list-title')).toBe('ضلع لاہور: اردو کی کوئی خبر نہیں');
    expect(ways()).toEqual(['تمام دنوں کی 60 خبریں دکھائیں', 'تمام زبانوں کی 53 خبریں دکھائیں']);
  });

  it('offers no way that leads to nothing', async () => {
    there.inAll = 3;
    await see(`?ui=en&area=${QUIET}`);
    expect(ways()).toEqual(['Show 3 in all languages']);
    act(() => button('Show 3 in all languages').click());
    await settle();
    expect(location.search).toBe(`?ui=en&lang=all&area=${QUIET}`);
    expect(Object.values({ ...localStorage })).not.toContain('all'); // the next visit opens on the portal's own news
    expect(document.activeElement).toBe(document.querySelector('#list-title'));
    there.inAll = 0;
    await see(`?ui=en&event=crime&area=${QUIET}`);
    expect(ways()).toEqual(['Clear filters']);
    await see(`?ui=en&area=${QUIET}`);
    expect(ways()).toEqual(['Show all of Pakistan']);
  });

  it('offers both without a number when that cannot be found out', async () => {
    there.inAll = null;
    await see(`?ui=en&area=${QUIET}`);
    expect(ways()).toEqual(['Show all languages', 'Show all days']);
  });

  it('is the only one that asks', async () => {
    await see(`?ui=en&area=PAK.004`);
    asked = [];
    await view(['PAK.004.005']);
    await settle();
    expect(paths()).toEqual(['articles PAK.004.005']);
  });

  it('that follows the map asks about the same areas, beside the way to all of the place', async () => {
    await see('?ui=en&event=crime&days=2');
    const usual = globalThis.fetch;
    vi.stubGlobal('fetch', async (path: string) => {
      const answer = await usual(path);
      return /within=.*lang=en|lang=en.*within=/.test(path) && path.includes('from=')
        ? Response.json({ total: 0, items: [], next: null, mark: null })
        : answer;
    });
    await view(['PAK.004']);
    await settle();
    expect(paths()).toEqual(['articles PAK.004', 'articles PAK.004', 'articles PAK.004']);
    expect(ways()).toHaveLength(2);
    expect(ways()[0]).toBe('Show all of Pakistan');
    expect(ways()[1]).toMatch(/^Show [\d,]+ (in all languages|from all days)$/);
  });
});

it('a list that the range leaves empty leads to all days', async () => {
  const usual = globalThis.fetch;
  vi.stubGlobal('fetch', async (path: string) => {
    const answer = await usual(path);
    if (!/^\/api\/articles\?.*from=/.test(path)) return answer;
    return Response.json({ total: 0, items: [], next: null, mark: null });
  });
  await open('?ui=en&area=PAK.004.005.002');
  await settle();
  expect(button('Clear filters')).toBeUndefined();
  expect([...document.querySelectorAll('.quick button')].map((b) => [b.textContent, b.getAttribute('aria-pressed')])).toEqual([
    ['Last 2 days', 'false'], ['Last 7 days', 'true'], ['All days', 'false'],
  ]);
  const [way] = document.querySelectorAll<HTMLElement>('.list-ways button');
  expect(way!.textContent).toMatch(/^Show [\d,]+ from all days$/);
  act(() => way!.click());
  await settle();
  expect(location.search).toBe('?ui=en&days=all&area=PAK.004.005.002');
  expect(document.querySelectorAll('.article').length).toBeGreaterThan(5);
  expect(text('.totals')).toMatch(/, since 15 Dec 2026\.$/);
  expect(document.activeElement).toBe(document.querySelector('#list-title'));
});

it('after midnight the range moves on by itself, and the page stays up', async () => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-28T18:58:00Z') });
  try {
    await open('?ui=en');
    const usual = globalThis.fetch;
    let last_day = '2026-12-28'; // until something is published on the 29th
    vi.stubGlobal('fetch', async (path: string) => {
      if (path === '/api/meta') return Response.json({ ...meta, last_day });
      return usual(path);
    });
    vi.setSystemTime('2026-12-28T19:01:00Z'); // the 29th in Pakistan
    const minute = async () => {
      document.dispatchEvent(new Event('visibilitychange')); // as if the reader came back to the page
      await settle();
      await settle();
    };
    const lists = () => asked.filter((url) => url.pathname === '/api/articles' && !url.searchParams.has('new_since'));
    await minute();
    expect(lists()).toEqual([]);
    last_day = '2026-12-29';
    vi.setSystemTime('2026-12-28T19:05:00Z');
    await minute();
    expect(lists()).toEqual([]);
    vi.setSystemTime('2026-12-28T19:12:00Z');
    await minute();
    expect(asked.filter((url) => url.pathname === '/api/articles').at(-1)!.searchParams.get('from')).toBe('2026-12-23');
    expect(document.querySelectorAll('.article').length).toBeGreaterThan(5);
    expect(document.querySelector('input[type="date"]')!.getAttribute('max')).toBe('2026-12-29');
  } finally {
    vi.useRealTimers();
  }
});

it('after midnight the range moves on too where an Article was dated ahead', async () => {
  vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-28T18:58:00Z') });
  try {
    const usual = globalThis.fetch;
    vi.stubGlobal('fetch', async (path: string) =>
      path === '/api/meta' ? Response.json({ ...meta, last_day: '2026-12-29' }) : usual(path),
    );
    await open('?ui=en');
    const from = () => asked.filter((url) => url.pathname === '/api/articles').at(-1)?.searchParams.get('from');
    vi.setSystemTime('2026-12-28T19:01:00Z');
    document.dispatchEvent(new Event('visibilitychange'));
    await settle();
    await settle();
    expect(from()).toBe('2026-12-23');
  } finally {
    vi.useRealTimers();
  }
});

it('a Source without a translated headline has no counts in its popup, which would read as if it had published nothing', async () => {
  const filter = 'lang=pnb&from=2026-12-28&event=crime';
  const translated = counts(`?${filter}`).by_source.map(({ id }) => id);
  const other = meta.sources.find((s) => ['en', 'ur'].includes(s.lang) && !translated.includes(s.id))!;
  await open(`?ui=en&${filter}`);
  act(() => [...document.querySelectorAll('button')].find((b) => b.textContent === other.name)!.click());
  expect(text('dialog')).toContain('Last collected');
  expect(text('dialog')).not.toContain('Source-reports');
});

it('Articles that report no event can be left out, and come back', async () => {
  await open('?ui=en');
  const box = document.querySelector<HTMLInputElement>('.events-only input')!;
  const count = () => Number(/^[\d,]+/.exec(text('#list-title')!)![0].replace(',', ''));
  const all = count();
  act(() => box.click());
  expect(box.checked).toBe(true); // before the list has arrived
  await settle();
  expect(location.search).toBe('?ui=en&not_event=NO_EVENT');
  expect(asked.every((url) => url.searchParams.get('not_event') === 'NO_EVENT')).toBe(true);
  expect(count()).toBeLessThan(all);
  act(() => box.click());
  await settle();
  expect(location.search).toBe('?ui=en');
  expect(count()).toBe(all);
});

it.each(['&event=crime', '&lang=sd'])('that is not offered where it would change nothing, or leave nothing: %s', async (filter) => {
  await open(`?ui=en${filter}`);
  expect(document.querySelector('.events-only')).toBeNull();
});

const box = () => document.querySelector<HTMLInputElement>('[role=combobox]')!;
const options = () => (box().getAttribute('aria-expanded') === 'true' ? [...document.querySelectorAll('[role=option]')].map((o) => o.textContent) : []);
const type = (value: string) =>
  act(() => {
    box().focus();
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(box(), value);
    box().dispatchEvent(new Event('input', { bubbles: true }));
  });
const key = async (name: string) => {
  act(() => void box().dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true })));
  await settle();
};

describe('the Subjects', () => {
  const chosen = () => [...document.querySelectorAll('[role=option]')].findIndex((o) => o.getAttribute('aria-selected') === 'true');
  const pick = async (name: string) => {
    act(() => [...document.querySelectorAll<HTMLElement>('[role=option]')].find((o) => o.textContent === name)!.click());
    await settle();
  };

  it('are in the empty search box once it has the focus, and nowhere else', async () => {
    await open('?ui=en');
    expect(options()).toEqual([]);
    expect(document.querySelector('[role=option]')?.closest('[hidden]')).toBeTruthy();
    act(() => box().focus());
    expect(options()).toHaveLength(8);
    expect([options()[0], text('.search-heading')]).toEqual(['Roads closed or reopened', 'Subjects']);
    type('lah');
    expect([text('.search-heading'), options().includes('Fog and snow')]).toEqual([undefined, false]);
    type('');
    expect(options()).toHaveLength(8);
    act(() => box().blur());
    expect(options()).toEqual([]);
  });

  it('are chosen with a click, and the page follows', async () => {
    await open('?ui=en&q=lahore&event=crime');
    type('');
    await settle();
    asked = [];
    await pick('Fog and snow');
    expect(location.search).toBe('?ui=en&event=crime&subject=fog_snow');
    expect([box().value, options()]).toEqual(['Fog and snow', []]);
    expect(asked.length).toBeGreaterThan(1);
    expect(asked.every((url) => url.searchParams.get('subject') === 'fog_snow' && !url.searchParams.has('q'))).toBe(true);
    expect(text('#list-title')).toMatch(/^([\d,]+|No English) headlines? on “Fog and snow”$/);
  });

  it('are chosen with the arrows, but not by Enter alone', async () => {
    await open('?ui=en');
    act(() => box().focus());
    expect([chosen(), box().getAttribute('aria-activedescendant')]).toEqual([-1, null]);
    await key('Enter');
    expect(location.search).toBe('?ui=en');
    await key('ArrowUp');
    expect(chosen()).toBe(7);
    await key('ArrowDown');
    await key('ArrowDown');
    expect(chosen()).toBe(1);
    await key('Enter');
    expect(location.search).toBe('?ui=en&subject=fog_snow');
  });

  it('stand in the box after loading the page, in the language of the portal, and suggest no place', async () => {
    await open('?ui=en&subject=fog_snow');
    expect(box().value).toBe('Fog and snow');
    expect(text('#list-title')).toMatch(/^[\d,]+ headlines on “Fog and snow”$/);
    for (const title of document.querySelectorAll('.article h3')) expect(title.textContent).toContain('Heavy fog');
    act(() => box().focus());
    await key('ArrowDown');
    expect(options()).toEqual([]);
    type('lah');
    act(() => box().blur());
    expect(box().value).toBe('Fog and snow');
    act(() => {
      history.replaceState(null, '', '?ui=ur&subject=fog_snow');
      window.dispatchEvent(new PopStateEvent('popstate'));
    });
    await settle();
    expect(box().value).toBe('دھند اور برف باری');
  });

  it.each([
    ['the clear button', async () => type('')],
    ['Escape', () => key('Escape')],
    ['Clear filters', async () => act(() => button('Clear filters').click())],
  ])('go with %s', async (_, clear) => {
    await open('?ui=en&subject=fog_snow');
    act(() => box().focus());
    await clear();
    await settle();
    expect([location.search, box().value]).toEqual(['?ui=en', '']);
    expect(text('#list-title')).toMatch(/Articles$/);
  });

  it('give way to a word, and a word to them', async () => {
    await open('?ui=en&subject=fog_snow');
    type('heavy fog');
    await key('Enter');
    expect(location.search).toBe('?ui=en&q=heavy+fog');
    type('');
    await settle();
    await pick('Earthquakes');
    expect(location.search).toBe('?ui=en&subject=earthquakes');
    expect(text('#list-title')).toBe('No English headlines on “Earthquakes”');
  });

  it('are offered for their words, after the places and before the headlines', async () => {
    await open('?ui=en');
    type('closed roads');
    expect(options()).toEqual(['Roads closed or reopened Subject', 'Headlines with “closed roads”']);
    expect(chosen()).toBe(0);
    await key('ArrowDown');
    expect(chosen()).toBe(1);
    await key('ArrowUp');
    await key('Enter');
    expect([location.search, box().value]).toEqual(['?ui=en&subject=roads', 'Roads closed or reopened']);
    type('motorway'); // a word that has to do with it: the headlines that have the word come first
    expect(options()).toEqual(['Headlines with “motorway”', 'Roads closed or reopened Subject']);
    await pick('Roads closed or reopened Subject'); // which is chosen already
    expect([location.search, box().value]).toEqual(['?ui=en&subject=roads', 'Roads closed or reopened']);
    type('motorway');
    await key('Enter');
    expect(location.search).toBe('?ui=en&q=motorway');
    type('snow');
    await pick('Headlines with “snow”');
    expect(location.search).toBe('?ui=en&q=snow');
  });

  it('stay when a place is chosen', async () => {
    await open('?ui=en&subject=fog_snow');
    type('lahore');
    await key('Enter');
    expect(location.search).toBe('?ui=en&subject=fog_snow&area=PAK.004.005.002');
    expect(box().value).toBe('Fog and snow');
    expect(text('#list-title')).toMatch(/headlines on “Fog and snow” in Lahore district$/);
  });
});

describe('the search for a word in the headlines', () => {
  it('starts with Enter where no place matches, and ends with Escape', async () => {
    await open('?ui=en');
    type('heavy fog');
    expect(options()).toEqual(['Headlines with “heavy fog”']);
    await key('Enter');
    expect(location.search).toBe('?ui=en&q=heavy+fog');
    expect(options()).toEqual([]);
    expect([box().value, document.activeElement]).toEqual(['heavy fog', box()]);
    expect(asked.every((url) => url.searchParams.get('q') === 'heavy fog')).toBe(true);
    expect(text('#list-title')).toMatch(/^[\d,]+ headlines with “heavy fog”$/);
    for (const title of document.querySelectorAll('.article h3')) expect(title.textContent).toContain('Heavy fog');
    await key('Escape');
    expect([location.search, box().value]).toEqual(['?ui=en', '']);
  });

  it('gives way to a place, and goes on in it', async () => {
    await open('?ui=en&q=fog');
    type('lahore');
    expect(options().at(-1)).toBe('Headlines with “lahore”');
    expect(options().length).toBeGreaterThan(1);
    await key('Enter');
    expect(location.search).toBe('?ui=en&q=fog&area=PAK.004.005.002');
    expect(box().value).toBe('fog');
    expect(text('#list-title')).toMatch(/^[\d,]+ headlines with “fog” in Lahore district$/);
    type('lahore');
    await key('ArrowUp'); // to the last
    await key('Enter');
    expect(location.search).toBe('?ui=en&q=lahore&area=PAK.004.005.002');
  });

  it('has its word in the box again when the reader types another and leaves', async () => {
    await open('?ui=en&q=fog');
    type('lah');
    expect(box().value).toBe('lah');
    act(() => box().blur());
    expect([box().value, options()]).toEqual(['fog', []]);
  });

  it('takes a word inside the name of a place', async () => {
    await open('?ui=en');
    type('arachi');
    await key('Enter');
    expect(location.search).toBe('?ui=en&q=arachi');
  });

  it('is taken out of the box with the filters, by Back, and by emptying it', async () => {
    await open('?ui=en&q=fog');
    act(() => [...document.querySelectorAll('button')].find((b) => b.textContent === 'Clear filters')!.click());
    await settle();
    expect([location.search, box().value]).toEqual(['?ui=en', '']);
    act(() => {
      history.replaceState(null, '', '?ui=en&q=fog');
      window.dispatchEvent(new PopStateEvent('popstate'));
    });
    await settle();
    expect(box().value).toBe('fog');
    type('');
    await settle();
    expect(location.search).toBe('?ui=en');
  });

  it('is not offered for what the API would refuse', async () => {
    await open('?ui=en');
    type('one two three four five six seven');
    expect(options()).toEqual([]);
    expect(text('.search-note')).toBe('A search takes at most 6 words.');
    type('-');
    expect(options()).toEqual([]);
  });
});

it('the file has what the list has: the same areas and filters, and none when the list is empty', async () => {
  const file = () => document.querySelector('.list a[download]')?.getAttribute('href');
  await open('?ui=en&event=crime');
  expect(file()).toBe('/api/articles.csv?from=2026-12-22&event=crime&lang=en&exclude_outside_pakistan=true');
  await view(['PAK.004', 'PAK.002']);
  const list = asked.at(-1)!;
  expect(file()).toBe(`/api/articles.csv${list.search}`);
  expect(list.searchParams.getAll('within')).toEqual(['PAK.004', 'PAK.002']);
  await view([]);
  expect(file()).toBeUndefined();
});

describe('news in a language that shows only its surest Articles', () => {
  it('has a total that says how many are only listed, and leaves what is not tested to About', async () => {
    await open('?ui=en&lang=ps');
    expect(text('.totals')).toBe('5 Source-reports in Pashto and 15 more Articles that are only listed, last 7 days.');
    expect(text('#list-title')).toBe('20 Articles');
    const places = [...document.querySelectorAll('.article')].map((a) => a.querySelector('.place, .article-place')?.textContent ?? a.textContent);
    expect(places.filter((p) => p!.includes('Not on the map yet'))).toHaveLength(15);
  });

  it('follows the map, and counts in the popup of its Source', async () => {
    await open('?ui=en&lang=ps');
    await view(['PAK.003']);
    expect(asked.at(-1)!.searchParams.getAll('within')).toEqual(['PAK.003']);
    act(() => button('Khyber News Pashto').click());
    expect(text('dialog')).toContain('5 Source-reports from 5 Articles');
  });
});

describe('news in a language that is not placed', () => {
  it('can be chosen: the filter offers what the API lists, by name', async () => {
    const offered = () => [...document.querySelectorAll('.filters option')].map((o) => o.textContent);
    await open('?ui=en');
    expect(offered()).toEqual(['All languages', 'English news', 'Punjabi news', 'Pashto news', 'Sindhi news', 'Urdu news']);
    await open('?ui=ur');
    act(() => root.unmount());
    root = createRoot(document.body.appendChild(document.createElement('div')));
    await open('?ui=ur');
    expect(offered()).toEqual(['تمام زبانیں', 'انگریزی خبریں', 'پنجابی خبریں', 'پشتو خبریں', 'سندھی خبریں', 'اردو خبریں']);
  });

  it('is listed, right to left and marked, without a place or Event type', async () => {
    await open('?ui=en&days=all&lang=sd');
    const first = document.querySelector('.article')!;
    const title = first.querySelector('h3')!;
    expect([title.lang, title.dir, title.className]).toEqual(['sd', 'rtl', 'naskh']);
    expect(first.textContent).toContain('Not on the map yet');
    expect(first.querySelector('.place')).toBeNull();
    expect(text('#list-title')).toBe('35 Articles');
  });

  it('has a total of its own only where nothing else is asked for', async () => {
    for (const [search, total] of [
      ['?ui=en&days=all&lang=sd', /^35 Articles in Sindhi, not on the map yet, since 15 Dec 2026\.$/],
      ['?ui=en&days=all&source=awami_awaz', /^35 Articles in Sindhi, not on the map yet, since 15 Dec 2026\.$/],
      ['?ui=en&days=all&lang=all', /^[\d,]+ Source-reports in all languages and 50 more Articles that are only listed, since 15 Dec 2026\.$/],
      ['?ui=en&days=all&source=awami_awaz&source=dawn', /^[\d,]+ Source-reports in/],
    ] as const) {
      act(() => root.unmount());
      root = createRoot(document.body.appendChild(document.createElement('div')));
      await open(search);
      expect(text('.totals'), search).toMatch(total);
    }
  });

  it('leaves the list as it is when the map moves, alone but not with other news', async () => {
    await open('?ui=en&lang=sd');
    await view(['PAK.004']);
    expect(asked).toEqual([]);
    act(() => button('All languages').click());
    await settle();
    await view(['PAK.004']);
    expect(asked.at(-1)!.searchParams.getAll('within')).toEqual(['PAK.004']);
  });

  it.each([
    ['sd', 'Sindhi', "35 more Sindhi Articles aren't on the map. Show them"],
    ['ps', 'Pashto', "15 more Pashto Articles aren't on the map. Show them"],
  ])('leads from an area without any to those that have no place: %s', async (lang, language, line) => {
    await open(`?ui=en&days=all&lang=${lang}&area=PAK.001.001`);
    expect(text('#list-title')).toBe(`No ${language} Articles in Kalat division`);
    expect(text('.list-head > p')).toBe(line);
    act(() => button('Show them').click());
    await settle();
    expect(location.search).toBe(`?ui=en&days=all&lang=${lang}`);
    expect(text('#list-title')).toMatch(/^\d+ Articles$/);
    expect(document.activeElement).toBe(document.querySelector('#list-title'));
  });

  it('has a Source whose popup says so in place of its counts', async () => {
    await open('?ui=en&lang=all');
    act(() => button('Awami Awaz').click());
    expect(text('dialog')).toMatch(/^AAwami Awaz|^Awami Awaz/);
    expect(text('dialog')).toContain("Its Articles are only listed, not placed or counted: placing hasn't been tested on Sindhi.");
    expect(text('dialog')).not.toContain('with these filters');
  });

  it('is shown in Urdu words in the Urdu portal', async () => {
    await open('?ui=ur&days=all&lang=sd');
    expect(text('.totals')).toBe('سندھی کی 35 خبریں، جو ابھی نقشے پر نہیں، 15 دسمبر 2026 سے۔');
    expect(text('.article')).toContain('ابھی نقشے پر نہیں');
  });

  it('works with an API that lists no languages', async () => {
    const { languages, ...older } = meta;
    const now = globalThis.fetch;
    vi.stubGlobal('fetch', async (path: string) => (path === '/api/meta' ? Response.json(older) : now(path)));
    expect(languages).toHaveLength(5);
    await open('?ui=en&lang=sd');
    expect(location.search).toBe('?ui=en');
    expect([...document.querySelectorAll('.filters option')]).toHaveLength(3);
  });
});

describe('the filters', () => {
  const list = (n: number) => document.querySelectorAll<HTMLDetailsElement>('.choices')[n]!;
  const tick = (n: number) => act(() => list(n).querySelector('input')!.click());
  const english = meta.sources.filter((s) => s.lang === 'en');
  const boxes = (n: number) => [...list(n).querySelectorAll<HTMLInputElement>('input')];
  const press = async (n: number, name: string) => {
    const pressed = [...list(n).querySelectorAll('button')].find((b) => b.textContent === name)!;
    act(() => {
      pressed.focus();
      pressed.click();
    });
    await settle();
    return pressed;
  };
  const articles = () => Number(/^[\d,]+/.exec(text('#list-title')!)?.[0].replace(',', '') ?? 0);

  it('close on a phone with the number of Articles they leave, and say how many are chosen', async () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true }));
    vi.stubGlobal('scrollTo', vi.fn());
    await open('?ui=en&days=all');
    expect([list(0).open, list(1).open, list(1).querySelector('summary')!.textContent]).toEqual([true, false, `SourceAll ${english.length}`]);
    const [opener, end] = [button('Filters'), document.querySelector<HTMLElement>('.rail-end :last-child')!];
    act(() => opener.click());
    tick(0);
    expect(end.textContent).toBe('Show Articles');
    tick(1);
    await settle();
    expect(end.textContent).toMatch(/^Show [\d,]+ Articles?$/);
    act(() => end.click());
    expect([opener.textContent, opener.getAttribute('aria-expanded')]).toEqual(['Filters · 2', 'false']);
    expect(document.activeElement).toBe(document.querySelector('.stage'));
    tick(1);
    expect(list(1).open).toBe(true); // the reader is still at it
  });

  it('are all ticked at the start, and leave out only what is unticked', async () => {
    await open('?ui=en');
    expect(boxes(0)).toHaveLength(meta.event_types.length + 1);
    expect(list(0).textContent).toMatch(/No eventOnly$/);
    expect([...boxes(0), ...boxes(1)].every((box) => box.checked)).toBe(true);
    const all = articles();
    tick(0);
    await settle();
    const [first] = meta.event_types;
    expect(location.search).toBe(`?ui=en&not_event=${first!.id}`);
    expect(asked.every((url) => url.searchParams.get('not_event') === first!.id)).toBe(true);
    expect(boxes(0).map((box) => box.checked)).toEqual([false, ...meta.event_types.map(() => true)]);
    expect(list(0).querySelector('summary')!.textContent).toBe(`Event type${meta.event_types.length} selected`);
    const rest = articles();
    await press(0, 'Select none');
    tick(0);
    await settle();
    expect(location.search).toBe(`?ui=en&event=${first!.id}`);
    expect(articles() + rest).toBe(all);
  });

  it('can all be unticked, which leaves nothing, and ticked again', async () => {
    await open('?ui=en');
    for (const n of [0, 1]) {
      const all = articles();
      const none = await press(n, 'Select none');
      expect(location.search).toBe(`?ui=en&${['event', 'source'][n]}=none`);
      expect(boxes(n).some((box) => box.checked)).toBe(false);
      expect(text('#list-title')).toBe('No Articles');
      expect([...document.querySelectorAll('.list-ways button')].map((b) => b.textContent)).toEqual(['Clear filters']);
      expect([document.activeElement === none, none.getAttribute('aria-disabled')]).toEqual([true, 'true']);
      const every = await press(n, 'Select all');
      expect([location.search, articles()]).toEqual(['?ui=en', all]);
      expect([document.activeElement === every, every.getAttribute('aria-disabled')]).toEqual([true, 'true']);
    }
  });

  it('leave one Event type, or only the Articles that report none, with one press', async () => {
    await open('?ui=en');
    const [first, second] = meta.event_types;
    const only = (name: string) => document.querySelector<HTMLElement>(`.event-row [aria-label="Only ${name}"]`)!;
    const search = async (name: string) => {
      act(() => only(name).click());
      await settle();
      return location.search;
    };
    expect(await search(second!.name)).toBe(`?ui=en&event=${second!.id}`);
    expect(boxes(0).filter((box) => box.checked)).toEqual([boxes(0)[1]]);
    const steps = history.length;
    expect(await search(second!.name)).toBe(`?ui=en&event=${second!.id}`);
    expect(history.length).toBe(steps);
    expect(await search(first!.name)).toBe(`?ui=en&event=${first!.id}`);
    expect(await search('No event')).toBe('?ui=en&event=NO_EVENT');
    await press(0, 'Select all');
    expect(location.search).toBe('?ui=en');
  });

  it('have the Sources of the news shown, and a way to the others', async () => {
    await open('?ui=en');
    expect(boxes(1)).toHaveLength(english.length);
    expect(list(1).textContent).not.toContain('Jang');
    await press(1, 'Show all languages');
    expect(location.search).toBe('?ui=en&lang=all');
    expect(boxes(1)).toHaveLength(meta.sources.length);
    expect([...list(1).querySelectorAll('button')].some((b) => b.textContent === 'Show all languages')).toBe(false);
  });

  it('keep the language of the Sources that a link names', async () => {
    await open('?ui=en&source=jang');
    const urdu = meta.sources.filter((s) => s.lang === 'ur').length;
    expect([boxes(1).length, boxes(1).filter((box) => box.checked).length]).toEqual([urdu, 1]);
    act(() => boxes(1).find((box) => box.checked)!.click());
    await settle();
    expect([boxes(1).length, location.search]).toEqual([urdu, '?ui=en&source=none&lang=ur']);
    await press(1, 'Select all');
    expect([boxes(1).length, location.search]).toEqual([urdu, '?ui=en&lang=ur']);
  });

  it('are skipped with the first stop of the keyboard', async () => {
    await open('?ui=en');
    const first = document.querySelector<HTMLElement>('a, button, input, select')!;
    expect(first.textContent).toBe('Skip to the news');
    act(() => first.click());
    expect(document.activeElement).toBe(document.querySelector('#list-title'));
    expect(location.hash).toBe('');
  });
});
