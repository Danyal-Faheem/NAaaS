// @vitest-environment happy-dom
// Both pages with tehsils on, as readers will have them, and what happens when tehsils go off while a page is open.
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Counts, Meta } from '../src/api-types.ts';
import { buildTree, lineage } from '../src/areas.ts';
import type { MapView } from '../src/map/MapView.tsx';
import { findAreas, searchIndex } from '../src/search.ts';
import { apiWith, features, PENDING } from './fixtures.ts';

type Props = Parameters<typeof MapView>[0];
const map = vi.hoisted(() => ({ props: null as unknown }));
vi.mock('../src/map/MapView.tsx', () => ({
  MapView: (given: Props) => {
    map.props = given;
    return null;
  },
}));
vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);

const { App } = await import('../src/App.tsx');
const { PlaceApp } = await import('../src/place/PlacePage.tsx');
const { useTehsils } = await import('../src/useData.ts');

const off = apiWith({ tehsils: [] });
const both = apiWith({ tehsils: ['en', 'ur'] });

let root: Root;
let api: typeof off;
let asked: string[];
/** Areas that the shapes have in another one than today, and in which. */
let moves: Record<string, string>;
beforeEach(() => {
  moves = {};
  localStorage.clear();
  asked = [];
  api = both;
  vi.stubGlobal('fetch', async (path: string) => {
    const geo = /^\/geo\/v2\/(\w+)\.geojson$/.exec(path)?.[1];
    if (geo) return Response.json({ type: 'FeatureCollection', features: features(geo).map((f) => ({ ...f, properties: { ...f.properties, parent: moves[f.properties.id] ?? f.properties.parent } })) });
    asked.push(path);
    const { status, body } = api(path);
    return Response.json(body, { status });
  });
  root = createRoot(document.body.appendChild(document.createElement('div')));
});
afterEach(() => {
  act(() => root.unmount());
  document.body.replaceChildren();
  vi.useRealTimers();
});

const settle = async () => {
  do await act(() => new Promise((done) => setTimeout(done, 5)));
  while (document.querySelector('.waiting [role=status], [aria-busy=true]'));
};
async function open(path: string) {
  history.replaceState(null, '', path);
  await act(async () => root.render(path.startsWith('/place') ? <PlaceApp key={path} /> : <App key={path} />));
  await settle();
}
const text = (selector: string) => document.querySelector(selector)?.textContent;
const crumbs = () => [...document.querySelectorAll('.breadcrumb li')].map((li) => li.textContent);
/** On a place page it stands in the heading, on the map page at the end of the breadcrumb. */
const name = () => text('h1#place-name') ?? crumbs().at(-1);
const section = (title: string) =>
  [...document.querySelectorAll('.place-section, .list')].find((s) => s.querySelector('h2')!.textContent!.startsWith(title));
const rows = () => [...section('Places inside')!.querySelectorAll('tr')].slice(1).map((tr) => [...tr.children].map((td) => td.textContent!));
const TAXILA = 'PAK.004.007.004.005';

describe('when tehsils go off while a page is open', () => {
  const crime = () => act(() => (document.querySelector('.check input') as HTMLInputElement).click());

  it.each([
    ['the map', `/?ui=en&area=${TAXILA}`, '/?ui=en'],
    ['a place page', `/place/${TAXILA}?ui=en`, '/place/PAK.004.007.004?ui=en'],
  ])('%s loads the areas again and goes to the district', async (_, before, after) => {
    await open(before);
    expect(name()).toContain('Taxila tehsil');
    api = off;
    asked = [];
    crime();
    await settle();
    expect(name()).toContain('Rawalpindi district');
    expect(location.pathname + location.search).toMatch(new RegExp(`^${after.replace('?', '\\?')}&not_event=`));
    expect(document.querySelector('[role=alert]')).toBeNull();
    expect(asked.filter((path) => path === '/api/meta')).toHaveLength(1);
  });

  it('a refusal for another reason is shown, after one more look at the areas', async () => {
    await open('/?ui=en&area=PAK.004');
    asked = [];
    api = (path) => (path === '/api/meta' ? both(path) : { status: 422, body: { detail: 'no' } });
    crime();
    await settle();
    expect(text('[role=alert]')).toContain('did not accept this request (no)');
    expect(asked.filter((path) => path === '/api/meta')).toHaveLength(1);
  });

  it('the page stays when the areas cannot be loaded either', async () => {
    await open('/?ui=en&area=PAK.004');
    api = (path) => ({ status: path === '/api/meta' ? 503 : 422, body: {} });
    crime();
    await settle();
    expect(text('[role=alert]')).toContain('did not accept this request');
    expect(crumbs()).toEqual(['Pakistan', 'Punjab']);
  });
});

describe('the list of a tehsil without Articles', () => {
  const none = (which: typeof off): typeof off => (path) => {
    const answer = which(path);
    if (!path.startsWith('/api/articles')) return answer;
    return { ...answer, body: { ...(answer.body as object), total: 0, items: [], next: null } };
  };
  const district = () => document.querySelector<HTMLElement>('.list-ways button')!;

  it('says so, and leads to its district', async () => {
    api = none(both);
    await open(`/?ui=en&days=all&lang=all&area=${TAXILA}`);
    expect(text('#list-title')).toBe('No Articles in Taxila tehsil');
    expect(district().textContent).toBe('Show Rawalpindi district');
    act(() => district().click());
    await settle();
    expect(crumbs().at(-1)).toBe('Rawalpindi district');
  });

  it('leads to its district too where this news is placed in the district only', async () => {
    api = none(apiWith({ tehsils: ['ur'] }));
    await open(`/?ui=en&lang=en&area=${TAXILA}`);
    expect(district().textContent).toBe('Show Rawalpindi district');
    expect((map.props as Props).languages).toEqual(['en']);
  });
});

describe("a district's page", () => {
  const PINDI = 'PAK.004.007.004';

  it('splits its figures by tehsil, without a row of zeros, and they add up', async () => {
    await open(`/place/${PINDI}?ui=en&days=all&lang=all`);
    expect(section('Places inside')!.querySelector('h2')!.textContent).toBe('Places inside Rawalpindi district');
    const [first, ...tehsils] = rows();
    const last = tehsils.pop()!;
    expect([first![0], last[0]]).toEqual(['Placed in the district only', 'Total']);
    expect(tehsils.map(([name]) => name)).toContain('Taxila tehsil');
    const n = (row: string[], i: number) => Number(row[i]!.replace(',', ''));
    for (const row of tehsils) expect(n(row, 2)).toBeGreaterThan(0);
    for (const i of [1, 2]) expect([first!, ...tehsils].reduce((sum, row) => sum + n(row, i), 0)).toBe(n(last, i));
    expect(section('Places inside')!.textContent).toContain('News about Rawalpindi tehsil is counted in the district');
    expect(text('.place-head')).toContain('Source-report in Rawalpindi division is placed in no district');
  });

  it('says where its figures are not split, and nothing where it has one tehsil', async () => {
    const count = (id: string) => features('tehsils').filter((f) => f.properties.parent === id).length;
    const areas = (both('/api/meta').body as Meta).areas;
    const tree = buildTree(areas);
    const without = areas.filter((a) => a.level === 3 && !areas.some((b) => b.parent === a.id));
    const single = without.find((a) => count(a.id) === 1 && lineage(tree, a.id)[0]!.id !== 'PAK.002')!;
    await open(`/place/${single.id}?ui=en&lang=all`);
    expect(section('Places inside')).toBeUndefined();

    api = (path) => {
      const answer = both(path);
      if (path !== '/api/meta') return answer;
      return { ...answer, body: { ...(answer.body as Meta), areas: areas.filter((a) => a.parent !== PINDI) } };
    };
    await open(`/place/${PINDI}?ui=en&days=all&lang=all`);
    expect(section('Places inside')!.textContent).toBe(
      "Places inside Rawalpindi districtOur figures for Rawalpindi district aren't split by tehsil yet.",
    );
  });

  it('says which news has no tehsils', async () => {
    api = apiWith({ tehsils: ['ur'] });
    await open(`/place/${PINDI}?ui=en&days=all&lang=all`);
    expect(section('Places inside')!.textContent).toContain('English and Pashto news is placed in the district only.');
    await open(`/place/${PINDI}?ui=en&lang=en`);
    expect(section('Places inside')!.querySelector('table')).toBeNull();
    expect(section('Places inside')!.querySelector('h2')!.textContent).toBe('Places inside Rawalpindi district');
  });

  it('is as before with tehsils off', async () => {
    api = off;
    await open(`/place/${PINDI}?ui=en&days=all&lang=all`);
    expect(section('Places inside')).toBeUndefined();
    expect(text('.place-head')).toContain('Source-report in Rawalpindi division is placed in no district');
  });
});

describe("a tehsil's page", () => {
  const titles = () => [...document.querySelectorAll('.place-section h2')].map((h) => h.textContent);

  it('says what its district keeps, and leaves how sure the tehsil is to About', async () => {
    await open(`/place/${TAXILA}?ui=en&days=all&lang=all`);
    expect(text('.totals')).not.toContain('tested');
    const head = [...document.querySelectorAll('.place-head > p')].map((p) => p.textContent);
    expect(head).toContainEqual(expect.stringMatching(/^[\d,]+ Source-reports in Rawalpindi district are placed in no tehsil/));
    expect(head).toContain('Pashto news is placed in the district only.');
    expect(titles()).toEqual(['Sources']); // none of its Articles reports an event
  });

  it('has a chart only from 25 Source-reports, like every page', async () => {
    const withReports = (reports: number): typeof off => (path) => {
      const answer = both(path);
      if (!path.startsWith('/api/counts')) return answer;
      const body = answer.body as Counts;
      return { ...answer, body: { ...body, total: { ...body.total, reports } } };
    };
    api = withReports(24);
    await open(`/place/${TAXILA}?ui=en&days=all&lang=all`);
    expect(section('Source-reports per')).toBeUndefined();
    api = withReports(25);
    await open(`/place/${TAXILA}?lang=all&days=all&ui=en`);
    expect(section('Source-reports per')!.textContent).toContain('Show as a table');
  });

  it('without Articles says why, and has no empty tables', async () => {
    api = (path) => {
      const answer = both(path);
      const none = { reports: 0, articles: 0, no_event: 0 };
      if (path.startsWith('/api/articles')) return { ...answer, body: { total: 0, items: [], next: null } };
      if (path.startsWith('/api/counts')) return { ...answer, body: { ...(answer.body as Counts), total: none } };
      return answer;
    };
    await open(`/place/${TAXILA}?ui=en&days=all&lang=all`);
    expect(titles()).toEqual([]);
    expect(text('#list-title')).toBe('No Articles in Taxila tehsil');
    expect(text('.list')).toContain("That doesn't mean there was no news");
    api = apiWith({ tehsils: ['ur'] });
    await open(`/place/${TAXILA}?ui=en&lang=en`);
    expect(text('.list')).toContain('English news is placed in the district only.');
    expect([...document.querySelectorAll('.list-ways button')].map((b) => b.textContent)).toEqual([expect.stringMatching(/^Show \d+ in all languages$/)]); // more days won't help
  });
});

describe('a tehsil that moves to another district', () => {
  const [PINDI, LAHORE] = ['PAK.004.007.004', 'PAK.004.005.002']; // in two divisions
  const parents = { [TAXILA]: LAHORE };
  const moved = apiWith({ tehsils: ['en', 'ur'], parents });
  const names = async (district: string) => {
    await open(`/place/${district}?ui=en&days=all&lang=all`);
    return section('Places inside') ? rows().map(([name]) => name) : [];
  };
  const seen = async (which: typeof off, geo: Record<string, string>) => {
    api = which;
    moves = geo;
    const [pindi, lahore] = [await names(PINDI), await names(LAHORE)];
    await open(`/?ui=en&days=all&lang=all&area=${TAXILA}`);
    const way = crumbs();
    const { tree } = map.props as Props;
    const found = findAreas(searchIndex(tree), 'taxila').map((s) => s.parent?.id);
    return { pindi: pindi.includes('Taxila tehsil'), lahore: lahore.includes('Taxila tehsil'), way, found };
  };

  it('is on the page, on the map and in the search under the new district, and then under the old one again', async () => {
    const before = await seen(both, {});
    expect(before).toMatchObject({ pindi: true, lahore: false, found: [PINDI] });
    expect(before.way).toEqual(['Pakistan', 'Punjab', 'Rawalpindi division', 'Rawalpindi district', 'Taxila tehsil']);
    const after = await seen(moved, parents);
    expect(after).toMatchObject({ pindi: false, lahore: true, found: [LAHORE] });
    expect(after.way).toEqual(['Pakistan', 'Punjab', 'Lahore division', 'Lahore district', 'Taxila tehsil']);
    expect(await seen(both, {})).toEqual(before);
  });

  it('takes its figures along', () => {
    const tally = (which: typeof off, area: string) => (which(`/api/counts?area=${area}`).body as Counts).total.articles;
    const news = tally(both, TAXILA);
    expect(news).toBeGreaterThan(0);
    expect(tally(moved, TAXILA)).toBe(news);
    expect(tally(moved, PINDI)).toBe(tally(both, PINDI) - news);
    expect(tally(moved, LAHORE)).toBe(tally(both, LAHORE) + news);
  });

  it('leads to its new district where no news language shows it', async () => {
    api = apiWith({ tehsils: [], parents });
    await open(`/place/${TAXILA}?ui=en`);
    expect(name()).toBe('Lahore district');
    await open(`/?ui=en&area=${TAXILA}`);
    expect(crumbs().at(-1)).toBe('Lahore district');
  });
});

describe('an old link to an area that left the map', () => {
  it.each([
    ['both', 'Taxila tehsil'],
    ['off', 'Rawalpindi district'],
  ])('leads to its successor, or to the district of one that is not shown (%s)', async (which, expected) => {
    api = apiWith({ tehsils: which === 'off' ? [] : ['en', 'ur'], retired: { 'PAK.009.001.001.001': TAXILA } });
    await open('/place/PAK.009.001.001.001?ui=en');
    expect(name()).toBe(expected);
    await open('/?ui=en&area=PAK.009.001.001.001');
    expect(crumbs().at(-1)).toBe(expected);
  });
});

describe('a Pending area', () => {
  const [TALAGANG, CHAKWAL] = ['PAK.004.007.002.004', 'PAK.004.007.002'];
  const type = (typed: string) =>
    act(async () => {
      const field = document.querySelector<HTMLInputElement>('[role="combobox"]')!;
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, typed);
      field.dispatchEvent(new Event('input', { bubbles: true }));
    });
  const options = () => [...document.querySelectorAll('[role="option"]:not(.search-headlines)')];
  const with_ = (tehsils: string[]) => apiWith({ tehsils, pending: PENDING });
  const note = 'Talagang district is not on our map yet, so its news counts here (official text of 15 Apr 2026).';

  it.each([
    [[], CHAKWAL, 'Chakwal district', 'Talagang district, not on our map yet: counted in Chakwal district'],
    [['en', 'ur'], TALAGANG, 'Tala Gang tehsil', 'tehsil in Chakwal district'],
  ])('is found, and its address leads to the area that has its news (tehsils: %s)', async (tehsils, area, title, suggested) => {
    api = with_(tehsils);
    await open('/place/PENDING:TALAGANG?ui=en');
    expect(name()).toBe(title);
    expect(location.pathname).toBe(`/place/${area}`);
    expect(text('.place-head')).toContain(note);
    const assign = vi.spyOn(location, 'assign').mockImplementation(() => {});
    for (const typed of ['Talagang', 'tala gang', 'تلہ گنگ']) {
      await type(typed);
      expect(options().map((o) => o.querySelector('.search-detail')!.textContent), typed).toEqual([suggested]);
    }
    act(() => (options()[0] as HTMLElement).click());
    expect(assign).toHaveBeenCalledWith(`/place/${area}?ui=en`);
    await open('/?ui=en');
    await type('Talagang');
    act(() => (options()[0] as HTMLElement).click());
    await settle();
    expect(crumbs().at(-1)).toBe(title);
    await open('/?ui=en&area=PENDING:TALAGANG');
    expect(crumbs().at(-1)).toBe(title);
  });

  it('has no count of its own, so that no Article counts twice', async () => {
    const tables = async (from: typeof off) => {
      api = from;
      const out = [];
      for (const path of ['/place/PAK.004', '/place/PAK.004.004', '/place/pakistan']) {
        await open(`${path}?ui=en&level=district`);
        out.push([text('.totals'), ...rows()]);
      }
      return out;
    };
    expect(await tables(with_([]))).toEqual(await tables(off));
    expect(asked.filter((path) => path.includes('PENDING'))).toEqual([]);
  });

  it('is told apart from an area of its name', async () => {
    api = with_([]);
    await open('/?ui=en');
    await type('Gujrat');
    expect(options().map((o) => o.textContent)).toEqual([
      'Gujrat district in Gujranwala division',
      'Gujrat گجرات Gujrat division, not on our map yet: counted in Gujranwala division',
    ]);
  });
});

describe('the outlines of tehsils', () => {
  it('are asked for ever less often while they are missing, and no more once they are there', async () => {
    vi.useFakeTimers();
    let there = false;
    const get = vi.fn(async () => (there ? Response.json({ type: 'FeatureCollection', features: [] }) : new Response('', { status: 404 })));
    vi.stubGlobal('fetch', get);
    const Outlines = () => (useTehsils(true) ? 'there' : 'missing');
    await act(async () => root.render(<Outlines />));
    const askedAfter = async (seconds: number) => {
      await act(() => vi.advanceTimersByTimeAsync(seconds * 1000));
      return get.mock.calls.length;
    };
    expect([await askedAfter(4), await askedAfter(2), await askedAfter(5), await askedAfter(5)]).toEqual([1, 2, 2, 3]);
    expect(await askedAfter(3600)).toBeLessThan(15);
    there = true;
    const asked = await askedAfter(600);
    expect(document.body.textContent).toBe('there');
    expect(await askedAfter(3600)).toBe(asked);
  });
});

describe('the search', () => {
  it('names tehsils only where readers have them', async () => {
    const hint = () => document.querySelector('.search label')!.textContent;
    await open('/?ui=en');
    expect(hint()).toBe('Find a province, division, district or tehsil by its name, or a word in the headlines');
    api = off;
    await open('/?ui=ur');
    expect(hint()).toBe('صوبے، ڈویژن یا ضلعے کا نام، یا سرخیوں کا کوئی لفظ تلاش کریں');
  });
});

describe('About', () => {
  it('explains tehsils and their sign only where readers have them', async () => {
    const about = () => {
      act(() => [...document.querySelectorAll('button')].find((b) => b.textContent === 'About')!.click());
      return text('dialog')!;
    };
    await open('/?ui=en');
    expect(about()).toMatch(/then districts, then tehsils\. An Article is counted in a tehsil only if .* In a sample of Articles shown at a tehsil, the tehsil was right in 132 of 144 English ones and 174 of 185 Urdu ones\. AI models judged that/);
    expect(document.querySelector('dialog .ring')).not.toBeNull();
    api = off;
    await open('/?ui=en&lang=all');
    expect(about()).toContain('Tehsils have no counts of their own yet.');
    expect(document.querySelector('dialog .ring')).toBeNull();
  });
});
