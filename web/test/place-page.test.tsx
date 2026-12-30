// @vitest-environment happy-dom
// The place pages as a reader has them: the real requests, answered by the mock API.
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ArticlePage, Change, Day, Pair } from '../src/api-types.ts';
import { buildTree, isInside } from '../src/areas.ts';
import { addDays } from '../src/dates.ts';
import type { StandingOut } from '../src/place/data.ts';
import { PlaceApp } from '../src/place/PlacePage.tsx';
import { ask, counts, meta } from './fixtures.ts';

vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);

let root: Root;
let asked: string[];
/** What the API answers in place of the mock, by the start of the path. */
let instead: Record<string, () => { status: number; body: unknown }>;

beforeEach(() => {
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
/** As a link does, which loads the page anew. */
async function open(path: string) {
  history.replaceState(null, '', path);
  await act(async () => root.render(<PlaceApp key={path} />));
  await settle();
  await settle();
}

const page = () => document.querySelector<HTMLElement>('main')!;
const section = (title: string) =>
  [...page().querySelectorAll('section')].find((s) => s.querySelector('h2')?.textContent!.startsWith(title));
const titles = () => [...page().querySelectorAll('section h2')].map((h) => h.textContent);
const click = async (element: Element) => {
  await act(async () => (element as HTMLElement).click());
  await settle();
};
const button = (text: string, within: ParentNode = document) =>
  [...within.querySelectorAll('button')].find((b) => b.textContent === text)!;
/** As the keyboard does, which leaves the focus on the button. */
const press = async (text: string, within?: ParentNode) => {
  button(text, within).focus();
  await click(button(text, within));
  await settle();
};
const link = (text: string, within: ParentNode = document) =>
  [...within.querySelectorAll('a')].find((a) => a.textContent === text)?.getAttribute('href');
const list = () => document.querySelector('#list-title')!.closest('section')!;
const rows = (of: Element) => [...of.querySelectorAll('tbody tr')].map((row) => [...row.children].map((cell) => cell.textContent!));
const number = (text: string) => Number(text.replaceAll(',', ''));
const sum = (values: number[]) => values.reduce((all, one) => all + one, 0);

/** Visible text and labels in Latin letters that aren't marked as English. */
function english(): string[] {
  const copy = document.body.cloneNode(true) as HTMLElement;
  for (const marked of copy.querySelectorAll('[lang="en"]')) marked.remove();
  const labels = [...copy.querySelectorAll('*')].flatMap((e) =>
    ['aria-label', 'aria-valuetext', 'title', 'placeholder'].map((name) => e.getAttribute(name) ?? ''),
  );
  return [...labels, copy.textContent!].filter((text) => /[A-Za-z]/.test(text.replaceAll('NAaaS', '')));
}

describe('the page of a province', () => {
  it('has every part in order, and figures that add up', async () => {
    await open('/place/PAK.004?ui=en&days=all&lang=all');
    const { total, not_specified } = counts('?area=PAK.004');
    expect(page().querySelector('.place-names')!.textContent).toBe('Punjabپنجاب');
    expect(document.title).toBe('Punjab · NAaaS');
    expect(titles()).toEqual([
      'What stands out',
      'Source-reports by Event type',
      `${total.articles} Articles in Punjab`,
      'Source-reports per day',
      'Places inside Punjab',
      'Sources',
      'Also mentioned',
    ]);
    expect(page().querySelector('.totals')!.textContent).toContain(`${total.reports} Source-reports in all languages`);

    const bars = [...section('Source-reports by')!.querySelectorAll('li')].map((li) => li.textContent!);
    expect(sum(bars.map((bar) => number(/[\d,]+$/.exec(bar)![0])))).toBe(total.reports);
    expect(bars.at(-1)).toMatch(/^Other/);

    const inside = section('Places inside')!;
    expect(sum(rows(inside).map((r) => number(r[1]!))) + not_specified.reports).toBe(total.reports);
    expect(sum(rows(inside).map((r) => number(r[2]!))) + not_specified.articles).toBe(total.articles);
    expect(inside.textContent).toContain(`${not_specified.reports} more Source-reports in Punjab are placed in no division.`);
    expect(link('Lahore division', inside)).toBe('/place/PAK.004.005?ui=en&days=all&lang=all');

    const sources = rows(section('Sources')!);
    expect(sum(sources.map((r) => number(r[2]!)))).toBe(total.reports);
    expect(sum(sources.map((r) => number(r[3]!)))).toBe(total.articles);

    await click(button('Show as a table'));
    const trend = section('Source-reports per day')!;
    expect(sum(rows(trend).map((r) => number(r[1]!)))).toBe(total.reports);
    expect(trend.querySelector('tfoot')!.textContent).toContain(total.articles.toLocaleString('en-US'));
    await click(button('Show as a chart'));
    expect(trend.querySelector('.trend-chart')).not.toBeNull();
  });

  it('shows five Articles on a phone, where more comes below them, then ten more', async () => {
    vi.spyOn(window, 'matchMedia').mockImplementation((query) => ({ matches: query.includes('max-width') }) as MediaQueryList);
    await open('/place/PAK.004?ui=en');
    expect(list().querySelectorAll('.article')).toHaveLength(5);
    const more = button('Load more', list());
    act(() => more.click());
    expect([more.isConnected, more.disabled, more.getAttribute('aria-disabled')]).toEqual([true, false, 'true']); // so it keeps the focus
    await click(more); // which asks for nothing twice
    expect(list().querySelectorAll('.article')).toHaveLength(15);
    expect(new Set([...list().querySelectorAll('.article h3 a')].map((a) => a.getAttribute('href'))).size).toBe(15);
  });

  it('lists what is counted elsewhere, foreign news included', async () => {
    await open('/place/PAK.004?ui=en&days=all&lang=all');
    const { total } = ask('/api/articles?mentioned=PAK.004').body as ArticlePage;
    const mentioned = () => section('Also mentioned')!;
    expect(mentioned().textContent).toContain(`Also mentioned in ${total} Articles that are counted elsewhere.`);
    expect(mentioned().querySelectorAll('.article')).toHaveLength(5);
    await click(button('Show more', mentioned()));
    expect(mentioned().querySelectorAll('.article')).toHaveLength(15);
    const requests = asked.filter((path) => path.includes('mentioned='));
    expect(requests.length).toBeGreaterThan(1);
    for (const path of requests) expect(path).not.toMatch(/exclude|[?&]area=/);
  });

  it('dims what is also mentioned while another filter loads', async () => {
    await open('/place/PAK.004?ui=en&days=all&lang=all');
    const usual = globalThis.fetch;
    let answer = () => {};
    vi.stubGlobal('fetch', async (path: string) => {
      if (path.includes('mentioned=')) await new Promise<void>((done) => (answer = done));
      return usual(path);
    });
    const busy = () => [...section('Also mentioned')!.querySelectorAll('.is-updating')].map((e) => e.getAttribute('aria-busy'));
    expect(busy()).toEqual([]);
    await press('Last 2 days');
    expect(busy()).toEqual(['true']);
    answer();
    await settle();
    await settle();
    expect(busy()).toEqual([]);
  });

  it('carries the filters into every link and the file', async () => {
    const search = '?ui=en&from=2026-12-20&event=crime&source=geo&source=dawn&lang=en';
    await open(`/place/PAK.004${search}`);
    expect(link('Show on the map')).toBe(`/${search}&area=PAK.004`);
    expect(link('NAaaS')).toBe(`/${search}`);
    expect(link('Pakistan', page())).toBe(`/place/pakistan${search}`);
    expect(link('Lahore division', section('Places inside')!)).toBe(`/place/PAK.004.005${search}`);
    expect(link('CSV')).toBe(`/api/articles.csv${search.replace('ui=en&', '')}&area=PAK.004`);
    const assign = vi.spyOn(location, 'assign').mockImplementation(() => {});
    const field = document.querySelector<HTMLInputElement>('[role="combobox"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, 'karachi');
      field.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await click(document.querySelector('[role="option"]')!);
    expect(assign).toHaveBeenCalledWith(`/place/PAK.005.003${search}`);
  });

  it('takes a Subject from the empty search box, and carries it into its links', async () => {
    await open('/place/PAK.004?ui=en&days=all');
    const field = document.querySelector<HTMLInputElement>('[role="combobox"]')!;
    act(() => field.focus());
    await click([...document.querySelectorAll('[role="option"]')].find((o) => o.textContent === 'Fog and snow')!);
    await settle();
    const search = '?ui=en&days=all&subject=fog_snow';
    expect([location.pathname + location.search, field.value]).toEqual([`/place/PAK.004${search}`, 'Fog and snow']);
    expect(document.querySelector('#list-title')!.textContent).toMatch(/headlines on “Fog and snow” in Punjab$/);
    expect(link('Show on the map')).toBe(`/${search}&area=PAK.004`);
    expect(link('CSV')).toContain('subject=fog_snow');
  });

  it('goes to the list with a search on a phone, and again when the headlines are there', async () => {
    vi.spyOn(window, 'matchMedia').mockImplementation((query) => ({ matches: query.includes('max-width') }) as MediaQueryList);
    await open('/place/PAK.004?ui=en&days=all&lang=all');
    const seen: string[] = [];
    list().scrollIntoView = () => seen.push(document.querySelector('#list-title')!.textContent!);
    const field = document.querySelector<HTMLInputElement>('[role="combobox"]')!;
    await act(async () => {
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!.call(field, 'heavy fog');
      field.dispatchEvent(new Event('input', { bubbles: true }));
    });
    await click(document.querySelector('[role="option"]')!);
    await settle();
    expect(seen).toHaveLength(2);
    expect(seen[1]).toContain('“heavy fog”');
    await click(document.querySelector('.check input')!);
    expect(seen).toHaveLength(2);
  });

  it('follows its filters, and Back', async () => {
    await open('/place/PAK.004?ui=en&days=all&lang=all');
    const total = () => page().querySelector('.totals')!.textContent;
    const before = total();
    const box = [...document.querySelectorAll('.check')].find((l) => l.textContent === 'Crime')!.querySelector('input')!;
    await click(box);
    expect(location.pathname + location.search).toBe('/place/PAK.004?ui=en&days=all&not_event=crime&lang=all');
    expect(total()).toContain(`${counts('?area=PAK.004&not_event=crime').total.reports} Source-reports`);
    history.replaceState(null, '', '/place/PAK.004?ui=en&days=all&lang=all');
    await act(async () => dispatchEvent(new PopStateEvent('popstate')));
    await settle();
    expect(total()).toBe(before);
  });
});

it('has the Sources of the news shown, and shows only one of them', async () => {
  await open('/place/PAK.004?ui=en&lang=ur');
  const rail = document.querySelector('.rail')!;
  expect(button('Dawn', rail)).toBeUndefined();
  await click(button('Jang', rail));
  await click(button('Show only this Source'));
  expect(location.search).toBe('?ui=en&source=jang&lang=ur');
  expect(localStorage.getItem('naaas-news')).toBeNull();
  expect(list().querySelectorAll('.article').length).toBeGreaterThan(0);
});

it("an Event type's name filters the page, and Show all brings the others back", async () => {
  const types = () => section('Source-reports by Event type')!;
  await open('/place/PAK.004?ui=en&days=all&lang=all');
  const names = types().textContent;
  const crime = () => [...types().querySelectorAll('a')].find((a) => a.textContent === 'Crime')!;
  const address = '/place/PAK.004?ui=en&days=all&event=crime&lang=all';
  expect(crime().getAttribute('href')).toBe(address);
  expect(link('Show all', types())).toBeUndefined();
  crime().focus();
  list().scrollTop = 500;
  await click(crime());
  expect(list().scrollTop).toBe(0);
  expect(location.pathname + location.search).toBe(address);
  expect(rows(section('Sources')!)[0]![2]).toBe(String(counts('?area=PAK.004&event=crime').by_source[0]!.reports));
  expect(document.activeElement).toBe(crime());
  expect(link('Show all', types())).toBe('/place/PAK.004?ui=en&days=all&lang=all');
  await click([...types().querySelectorAll('a')].find((a) => a.textContent === 'Show all')!);
  expect(types().textContent).toBe(names);
  expect(document.activeElement).toBe(types().querySelector('h2'));
});

describe('what stands out', () => {
  const part = () => section('What stands out') ?? section('کیا نمایاں ہے');
  const rowsOf = () => [...part()!.querySelectorAll('.stand-out > li')].map((li) => li.querySelector('p')!.textContent!.trim());

  it('has five rows, then all, with the number that is usual', async () => {
    await open('/place/pakistan?ui=en');
    expect(part()!.querySelector('p')!.textContent).toBe('Reported by more Sources than usual, 27–28 Dec 2026, in all languages.');
    expect(rowsOf()).toHaveLength(5);
    expect(rowsOf()[0]).toBe('Azad Jammu and Kashmir Natural disaster and weather 11 Sources, usually 2');
    expect(rowsOf()[1]).toBe('Malakand division Accident 10 Sources, usually 1');
    expect(rowsOf()[4]).toMatch(/6 Sources, usually none$/);
    await press('Show all 7', part());
    expect(rowsOf()).toHaveLength(7);
    expect(document.activeElement).toBe(part()!.querySelectorAll('.stand-out > li')[5]!.querySelector('a'));
  });

  it('puts a smaller area with the same Event type under the larger one, with a headline only if it says something else', async () => {
    const answer = ask('/api/standout').body as StandingOut;
    const [smaller] = answer.rows[1]!.inside;
    instead['/api/standout'] = () => ({ status: 200, body: answer });
    const under = () => part()!.querySelector('.stand-out-inside')!;
    smaller!.headline = null;
    await open('/place/pakistan?ui=en');
    expect(part()!.querySelectorAll('.stand-out-inside')).toHaveLength(1);
    expect([...under().children].map((li) => li.textContent!.trim())).toEqual(['Chitral Lower district 8 Sources, usually none']);
    expect(link('Chitral Lower district', under())).toBe('/place/PAK.003.005.003?ui=en&from=2026-12-27&to=2026-12-28&event=accident&lang=all');
    smaller!.headline = { title: 'Bridge collapses', lang: 'en', url: 'https://example.org/bridge' };
    await open('/place/PAK.003?ui=en');
    expect(link('Bridge collapses', under())).toBe('https://example.org/bridge');
  });

  it('leads to the Articles it counts: of those two days and that Event type, in every language, with no other filter', async () => {
    await open('/place/PAK.004?ui=en&lang=en&from=2026-12-20&to=2026-12-26&level=district&events_only=true');
    expect(link('Lahore district', part())).toBe(
      '/place/PAK.004.005.002?ui=en&from=2026-12-25&to=2026-12-26&event=economy-and-development&lang=all',
    );
    expect(asked).toContain('/api/standout?ui=en&area=PAK.004&to=2026-12-26');
  });

  it("doesn't name the place again on its own page, where the Event type is the link", async () => {
    const answer = ask('/api/standout?area=PAK.004').body as StandingOut;
    const [first] = answer.rows;
    answer.rows = [{ ...first!, area: 'PAK.004', event: 'accident', sources: 9, usual: 2 }, first!];
    instead['/api/standout'] = () => ({ status: 200, body: answer });
    await open('/place/PAK.004?ui=en');
    expect(rowsOf()[0]).toBe('Accident 9 Sources, usually 2');
    expect(rowsOf()[1]).toMatch(/^Lahore district /);
    expect(link('Accident', part())).toBe('/place/PAK.004?ui=en&from=2026-12-27&to=2026-12-28&event=accident&lang=all');
    await open('/place/pakistan?ui=en');
    expect(rowsOf()[0]).toMatch(/^Punjab Accident /);
  });

  it('is left out where it would not fit the page, as it counts every Source, Event type and headline', async () => {
    for (const filter of ['&event=crime', '&source=dawn', '&q=fog', '&subject=fog_snow']) {
      await open(`/place/pakistan?ui=en${filter}`);
      expect(part(), filter).toBeUndefined();
    }
    expect(asked.some((path) => path.startsWith('/api/standout'))).toBe(false);
  });

  it("says on Pakistan's page that there is nothing, and is not on another page", async () => {
    const answer = { from: '2026-12-27', to: '2026-12-28', too_few_days: false, unread: false, rows: [] };
    instead['/api/standout'] = () => ({ status: 200, body: answer });
    await open('/place/pakistan?ui=en');
    expect(part()!.textContent).toContain('Nothing stands out on 27–28 Dec 2026.');
    await open('/place/PAK.004?ui=en');
    expect(part()).toBeUndefined();
    answer.unread = true;
    await open('/place/pakistan?ui=en&days=2');
    expect(part()!.textContent).not.toContain('Nothing');
    expect(part()!.textContent).toContain('Not all news of 27–28 Dec 2026 has been processed yet, so something may be missing here.');
    answer.too_few_days = true;
    await open('/place/pakistan?ui=en&lang=all');
    expect(part()!.textContent).toContain('There are too few complete days before 27–28 Dec 2026');
  });

  it('says beside its rows that there may be more, and sets each headline by its own letters', async () => {
    const answer = ask('/api/standout').body as StandingOut;
    answer.unread = true;
    const [first, second] = answer.rows;
    first!.headline = { ...first!.headline, lang: 'ur', title: 'Snow in Neelum' }; // some Urdu Sources publish English ones
    second!.headline = { ...second!.headline, lang: 'ur', title: 'نیلم میں برف' };
    instead['/api/standout'] = () => ({ status: 200, body: answer });
    await open('/place/pakistan?ui=ur');
    expect(rowsOf()).toHaveLength(5);
    expect(part()!.querySelectorAll('.muted')[0]!.textContent).toContain('کام ابھی مکمل نہیں ہوا');
    const set = [...part()!.querySelectorAll('.stand-out-headline bdi')].slice(0, 2).map((b) => [b.className, b.getAttribute('lang'), b.getAttribute('dir')]);
    expect(set).toEqual([['latin', 'en', 'ltr'], ['nastaliq', 'ur', 'rtl']]);
  });

  it("offers to try again on Pakistan's page, and takes nothing else away", async () => {
    instead['/api/standout'] = () => ({ status: 503, body: {} });
    await open('/place/pakistan?ui=en');
    expect(list().querySelectorAll('.article').length).toBeGreaterThan(0);
    instead = {};
    await press('Try again', part());
    expect(rowsOf()).toHaveLength(5);
    expect(document.activeElement).toBe(part()!.querySelector('h2'));
  });
});

describe('the parts of a page that has just been opened', () => {
  const waiting = () => page().classList.contains('is-waiting');
  /** Holds back the answers to paths that begin like this, and returns what lets them go. */
  const hold = (start: string) => {
    const answer = fetch;
    let go = () => {};
    const gone = new Promise<void>((done) => (go = done));
    vi.stubGlobal('fetch', async (path: string) => {
      if (path.startsWith(start)) await gone;
      return answer(path);
    });
    return async () => {
      go();
      await settle();
      await settle();
    };
  };

  it('wait for "What stands out", whether or not there is anything', async () => {
    for (const rows of [undefined, []]) {
      const answer = ask('/api/standout?area=PAK.004').body as StandingOut;
      instead['/api/standout'] = () => ({ status: 200, body: { ...answer, rows: rows ?? answer.rows } });
      const letGo = hold('/api/standout');
      await open('/place/PAK.004?ui=en');
      expect(titles()).toContain('Sources');
      expect(waiting()).toBe(true);
      await letGo();
      expect(waiting()).toBe(false);
      expect(titles().includes('What stands out')).toBe(rows === undefined);
      act(() => root.unmount());
      root = createRoot(document.body.appendChild(document.createElement('div')));
    }
  });

  it('wait for the figures and for "Your places" too', async () => {
    localStorage.setItem('naaas-places', JSON.stringify({ places: ['PAK.004'], seen: null, before: null }));
    for (const last of ['/api/new', '/api/counts']) {
      const letGo = hold(last);
      await open('/place/pakistan?ui=en');
      expect(waiting(), last).toBe(true);
      await letGo();
      expect(waiting(), last).toBe(false);
      act(() => root.unmount());
      root = createRoot(document.body.appendChild(document.createElement('div')));
    }
  });

  it("don't wait longer than a second, for a failure, or for what the page doesn't have", async () => {
    hold('/api/standout');
    await open('/place/PAK.004?ui=en');
    expect(waiting()).toBe(true);
    await act(() => new Promise((done) => setTimeout(done, 1100)));
    expect(waiting()).toBe(false);
    act(() => root.unmount());
    root = createRoot(document.body.appendChild(document.createElement('div')));
    await open('/place/PAK.004?ui=en&event=crime');
    expect(waiting()).toBe(false);
    vi.stubGlobal('fetch', async (path: string) => {
      const failed = path.startsWith('/api/standout');
      return { ok: !failed, status: failed ? 503 : 200, json: async () => (failed ? {} : ask(path).body) };
    });
    act(() => root.unmount());
    root = createRoot(document.body.appendChild(document.createElement('div')));
    await open('/place/PAK.004?ui=en');
    expect(waiting()).toBe(false);
  });
});

describe('the table of districts', () => {
  const ASKED = '/place/pakistan?ui=en&days=all&lang=all';
  const column = (n: number) => rows(section('Places inside')!).map((row) => row[n]!);

  it('is a choice on the pages of Pakistan and the provinces, in the address of place pages only', async () => {
    await open(ASKED);
    await press('Districts');
    expect(location.search).toBe('?ui=en&days=all&lang=all&level=district');
    const { total } = counts('?exclude_outside_pakistan=true');
    const [, inTable, all] = /^([\d,]+) of ([\d,]+) Source-reports are in this table\. The others/.exec(
      section('Places inside')!.querySelector('p')!.textContent!,
    )!;
    expect(number(all!)).toBe(total.reports);
    await press(section('Places inside')!.querySelector('.more-rows')!.textContent!);
    expect(document.activeElement!.closest('tr')).toBe(section('Places inside')!.querySelectorAll('tbody tr')[25]);
    expect(sum(column(2).map(number))).toBe(number(inTable!));
    expect(column(0)).toContain('Karachi (placed in no district)Sindh'); // the province is hidden where it has a column
    expect(link('Lahore')).toBe('/place/PAK.004.005.002?ui=en&days=all&lang=all&level=district');
    expect(link('Show on the map')).toBe('/?ui=en&days=all&lang=all');
    await open('/place/PAK.004.005?ui=en&lang=all');
    expect(button('Districts')).toBeUndefined();
    await open('/place/PAK.002?ui=en&lang=all');
    expect(button('Districts')).toBeUndefined();
  });

  it('is ordered by its headings', async () => {
    await open(`${ASKED}&level=district`);
    const reports = column(2).map(number);
    expect(reports).toEqual(reports.toSorted((a, b) => b - a));
    const order = () => [...document.querySelectorAll('[aria-sort]')].map((th) => [th.textContent, th.getAttribute('aria-sort')]);
    expect(order()).toEqual([['Source-reports ▼', 'descending']]);
    await press('Place');
    expect(order()).toEqual([['Place ▲', 'ascending']]);
    expect(column(0)).toEqual(column(0).toSorted((a, b) => a.localeCompare(b)));
  });

  it('has no column that says the same in every row', async () => {
    await open('/place/PAK.004?ui=en&days=all&lang=all&level=district&event=crime');
    const headings = [...section('Places inside')!.querySelectorAll('th[scope=col]')].map((th) => th.textContent);
    expect(headings).toEqual(['Place', 'Source-reports ▼', 'All Articles']);
  });

  it.each([[40, true], [41, false]])('names %i districts without a Source-report: %s', async (n, named) => {
    const all = counts();
    const tree = buildTree(meta.areas);
    const some = meta.areas.filter((a) => a.level === 3 && !['PAK.002', 'PAK.005.003'].some((city) => isInside(tree, a.id, city))).slice(n);
    instead['/api/counts'] = () => ({ status: 200, body: { ...all, areas: [...some.map(({ id }) => id), 'PAK.002', 'PAK.005.003'].map((id) => ({ ...all.areas[0]!, id })) } }); // the two cities have some
    await open(`${ASKED}&level=district`);
    const without = section('Places inside')!.querySelector('.without')!;
    expect(without.textContent).toMatch(new RegExp(`^No Source-report in ${n} districts${named ? ': ' : '\\. That .*Name them$'}`));
    expect(without.querySelectorAll('a')).toHaveLength(named ? n : 0);
    if (!named) {
      await press('Name them');
      expect(without.querySelectorAll('a')).toHaveLength(n);
      expect(document.activeElement).toBe(without.querySelector('a'));
    }
  });

  it('starts with ten rows on a phone', async () => {
    vi.spyOn(window, 'matchMedia').mockImplementation((query) => ({ matches: query.includes('max-width') }) as MediaQueryList);
    await open(`${ASKED}&level=district`);
    expect(column(0)).toHaveLength(10);
  });

  it('has Urdu words in the Urdu portal', async () => {
    await open('/place/pakistan?ui=ur&lang=all&level=district');
    expect(section('پاکستان')!.querySelectorAll('.table-frame a').length).toBeGreaterThan(20);
    expect(english()).toEqual([]);
  });
});

describe('against the period before', () => {
  const ASKED = '/place/pakistan?ui=en&days=all&lang=all';
  const answers = (areas: Pair[] = [], by_event: Pair[] = []) => {
    const change: Change = { now: { from: '2026-12-21', to: '2026-12-27' }, before: { from: '2026-12-14', to: '2026-12-20' }, sources: 59, by_event, areas };
    instead['/api/change'] = () => ({ status: 200, body: { change, reason: null } });
  };
  const events = () => [...section('Source-reports by')!.querySelectorAll('li')];
  const LINE = 'Compared: 21–27 Dec 2026 with 14–20 Dec 2026, in 59 Sources.';

  it('has both numbers beside each Event type, an arrow where the difference is clear, and the days under the trend', async () => {
    const [crime, health, politics] = ['crime', 'health', 'politics-and-governance'].map((id) => counts('?exclude_outside_pakistan=true').by_event.find((e) => e.id === id)!);
    answers([], [{ id: crime!.id, now: 54, before: 26 }, { id: health!.id, now: health!.reports, before: health!.reports }, { id: politics!.id, now: 2, before: 30 }]);
    await open(ASKED);
    const row = (name: string) => events().find((li) => li.textContent!.startsWith(name))!;
    expect(row('Crime').querySelector('.compared')!.textContent).toBe(' ↑More reports than before 54, before 26');
    expect(row('Health').querySelector('.compared')!.textContent).toBe(` before ${health!.reports}`); // its number is beside it already
    expect(row('Politics').querySelector('.compared')!.textContent).toBe(' ↓Fewer reports than before 2, before 30');
    expect(events().filter((li) => li.querySelector('.compared'))).toHaveLength(3); // nothing for those without a number
    expect(section('Source-reports per day')!.textContent).toContain(LINE);
    expect(section('Source-reports by')!.textContent).not.toContain(LINE);
    const query = (start: string) => asked.find((path) => path.startsWith(start))!.split('?')[1];
    expect(query('/api/change')).toBe(query('/api/counts'));
  });

  it('says the days under the Event types where there is no trend', async () => {
    answers();
    const few = meta.areas.find((a) => a.level === 3 && counts(`?area=${a.id}`).total.reports > 0 && counts(`?area=${a.id}`).total.reports < 25)!;
    await open(`/place/${few.id}?ui=en&days=all&lang=all`);
    expect(titles()).not.toContain('Source-reports per day');
    expect(section('Source-reports by')!.textContent).toContain(LINE);
  });

  it('is a column of the table of districts, which can be ordered by the difference', async () => {
    const all = counts('?exclude_outside_pakistan=true');
    const [lahore, vehari] = ['PAK.004.005.002', 'PAK.004.006.004'].map((id) => all.areas.find((a) => a.id === id)!);
    answers([{ id: lahore!.id, now: 30, before: 8 }, { id: vehari!.id, now: vehari!.reports, before: vehari!.reports + 40 }]);
    await open(`${ASKED}&level=district`);
    const table = () => section('Places inside')!;
    const headings = () => [...table().querySelectorAll('th[scope=col]')].map((th) => th.textContent);
    expect(headings()).toContain('Before');
    const names = () => rows(table()).map((row) => row[0]!);
    await press('Before');
    expect(names()[0]).toBe('LahorePunjab');
    expect(rows(table())[0]![3]).toBe('↑More reports than before 8now 30');
    await press(table().querySelector('.more-rows')!.textContent!);
    expect(names().at(-1)).toBe('VehariPunjab');
    expect(rows(table()).at(-1)![3]).toBe(`↓Fewer reports than before ${vehari!.reports + 40}`);
    expect(table().querySelector('[aria-sort=descending]')!.textContent).toBe('Before ▼');
  });

  it.each([
    ['there is nothing to compare', 200, { change: null, reason: 'all_days' }],
    ['the question fails', 503, { detail: 'not ready' }],
  ])('is left out without a word where %s', async (_, status, body) => {
    instead['/api/change'] = () => ({ status, body });
    await open(`${ASKED}&level=district`);
    expect(page().querySelector('.compared')).toBeNull();
    expect(page().textContent).not.toContain('Compared:');
    expect([...section('Places inside')!.querySelectorAll('th[scope=col]')].map((th) => th.textContent)).not.toContain('Before');
    expect(events().length).toBeGreaterThan(5);
  });
});

describe('the page of a district', () => {
  it('has a sentence about its division', async () => {
    await open('/place/PAK.004.005.002?ui=en&days=all&lang=all');
    const { reports } = counts('?area=PAK.004.005').not_specified;
    expect(page().querySelector('.place-head')!.textContent).toContain(`${reports} Source-reports in Lahore division are placed in no district.`);
    expect([...page().querySelectorAll('.breadcrumb li')].map((li) => li.textContent)).toEqual([
      'Pakistan',
      'Punjab',
      'Lahore division',
    ]);
  });
});

describe("Pakistan's page", () => {
  it('has the provinces and what is in none of them, without foreign news', async () => {
    await open('/place/pakistan?ui=en&days=all&lang=all');
    const { total, specials } = counts('?exclude_outside_pakistan=true');
    const inside = section('Places inside Pakistan')!;
    const rest = sum(specials.map((s) => s.reports));
    expect(sum(rows(inside).map((r) => number(r[1]!))) + rest).toBe(total.reports);
    expect(inside.textContent).toContain(`${rest} more Source-reports are placed in no province.`);
    expect(link('Islamabad Capital Territory', inside)).toBe('/place/PAK.002?ui=en&days=all&lang=all');
    expect(section('Also mentioned')).toBeUndefined();
    expect(link('CSV')).toBe('/api/articles.csv?exclude_outside_pakistan=true');
    expect(asked.some((path) => path.includes('mentioned='))).toBe(false);
  });
});

it("the keyboard's first stop leads to the name of the place, above its figures", async () => {
  await open('/place/PAK.004?ui=en');
  const [first] = document.querySelectorAll<HTMLElement>('a, button, input, select');
  expect(first!.textContent).toBe('Skip to the content');
  await click(first!);
  expect(document.activeElement).toBe(document.querySelector('h1'));
});

describe('the address', () => {
  it('of the lower levels of Islamabad becomes that of its one page', async () => {
    await open('/place/PAK.002.001.001?ui=en&event=crime');
    expect(location.pathname + location.search).toBe('/place/PAK.002?ui=en&event=crime');
    expect(document.querySelector('h1')!.textContent).toBe('Islamabad Capital Territory');
    expect(titles().join()).not.toContain('Places inside');
  });

  it('loses an area in the query and values that are unknown', async () => {
    await open('/place/PAK.004?area=PAK.005&event=nope&ui=en');
    expect(location.pathname + location.search).toBe('/place/PAK.004?ui=en');
    expect(document.querySelector('h1')!.textContent).toBe('Punjab');
  });

  it.each(['/place/PAK.999', '/place/UNPLACED', '/place/'])('%s has no page, and says so', async (path) => {
    await open(`${path}?ui=en&source=dawn`);
    expect(document.querySelector('main')!.textContent).toBe('There is no page for this place.Go to the map');
    expect(link('Go to the map')).toBe('/?ui=en&source=dawn');
    expect(asked).toEqual(['/api/meta']);
  });
});

describe('when something is missing', () => {
  const none = '/place/PAK.004.005.002?ui=en&lang=en&source=jang';

  it('says that nothing matches, without empty sections, and leads to all languages', async () => {
    await open(none);
    expect(page().querySelector('.totals')!.textContent).toBe('0 Source-reports in English, last 7 days.');
    expect(document.querySelector('#list-title')!.textContent).toBe('No English Articles in Lahore district');
    expect(titles()).toContain('Also mentioned');
    for (const empty of ['Source-reports by Event type', 'Sources']) expect(titles()).not.toContain(empty);
    expect(link('CSV')).toBeUndefined();
    const { total } = ask(asked.find((path) => /^\/api\/articles.*limit=1$/.test(path) && !path.includes('lang='))!).body as ArticlePage;
    expect(total).toBeGreaterThan(0);
    await click(button(`Show ${total} in all languages`, page())); // over all days Jang has no English news either
    expect(document.activeElement).toBe(document.querySelector('#list-title')); // the button is gone
    expect(list().querySelectorAll('.article').length).toBeGreaterThan(0);
  });

  it('draws nothing where the range has no days', async () => {
    await open('/place/PAK.004?ui=en&from=2027-01-05');
    expect(section('Source-reports per')).toBeUndefined();
  });

  it('offers to try again after a failure, for the page and for the mentions alone', async () => {
    instead = { '/api/timeline': () => ({ status: 503, body: {} }), '/api/articles?mentioned': () => ({ status: 503, body: {} }) };
    await open('/place/PAK.004?ui=en&days=all&lang=all');
    expect(page().querySelector('[role="alert"]')!.textContent).toBe('The data service is not responding.Try again');
    expect(page().querySelector('.totals')!.textContent).toBe('Counts not available');
    expect(document.querySelector('h1')!.textContent).toBe('Punjab');
    delete instead['/api/timeline'];
    await press('Try again', page());
    expect(section('Source-reports per day')).toBeDefined();
    expect(document.activeElement).toBe(document.querySelector('h1'));
    instead = {};
    await press('Try again', section('Also mentioned')!);
    expect(section('Also mentioned')!.querySelectorAll('.article')).toHaveLength(5);
    expect(document.activeElement).toBe(section('Also mentioned')!.querySelector('h2'));
  });

  it.each([
    ['/place/PAK.004', 'Punjab'],
    ['/place/PAK.999', 'There is no page for this place.'],
  ])('puts the focus on the heading once trying again has led to a page: %s', async (path, heading) => {
    instead = { '/api/meta': () => ({ status: 503, body: {} }) };
    await open(`${path}?ui=en`);
    instead = {};
    await press('Try again');
    expect(document.activeElement!.tagName).toBe('H1');
    expect(document.activeElement!.textContent).toBe(heading);
  });
});

describe('the trend chart', () => {
  const slider = () => page().querySelector<HTMLInputElement>('.trend-chart input')!;
  const days = (query: string) => (ask(`/api/timeline${query}`).body as { days: Day[] }).days;

  it('draws a column for each day and marks those that a Source in view misses', async () => {
    await open('/place/PAK.004?ui=en&days=all&lang=all');
    expect(page().querySelectorAll('.trend-column')).toHaveLength(14);
    expect(page().querySelectorAll('.trend-gap')).toHaveLength(1); // 17 to 28 December
    await open('/place/PAK.004?ui=en&days=all&source=roznama_dunya');
    expect(page().querySelectorAll('.trend-gap')).toHaveLength(2);
    await open('/place/PAK.004?ui=en&days=all&source=dawn');
    expect(page().querySelectorAll('.trend-gap')).toHaveLength(0);
  });

  it('says each day to the keyboard and screen readers', async () => {
    await open('/place/PAK.004?ui=en&days=all&lang=all');
    const last = days('?area=PAK.004').at(-1)!;
    expect(slider().getAttribute('aria-label')).toBe('Source-reports per day. Arrow keys move through time.');
    expect(slider().getAttribute('aria-valuetext')).toBe(
      `28 Dec 2026, ${last.reports} Source-reports, ${last.articles} Articles, ${last.no_event} report no event, 1 Source is missing`,
    );
  });
});

it('the note under the chart names only the signs that the chart has', async () => {
  const notes = async (join: boolean, miss: boolean) => {
    const sources = meta.sources.map((s) => ({
      ...s,
      first_day: join && s.id === 'dawn' ? '2026-12-20' : null,
      missing: miss && s.id === 'geo' ? [{ from: '2026-12-22', to: '2026-12-22' }] : [],
    }));
    instead = { '/api/meta': () => ({ status: 200, body: { ...meta, sources } }) };
    await open('/place/pakistan?ui=en&days=all&lang=all');
    const chart = page().querySelector('.trend-chart')!;
    expect([chart.querySelector('.trend-join') !== null, chart.querySelector('.trend-gap') !== null]).toEqual([join, miss]);
    const text = chart.parentElement!.querySelector(':scope > p')!.textContent!;
    expect(text).toContain("A rise when Sources join isn't a rise in news.");
    return [text.includes('A triangle'), text.includes('The amber line')];
  };
  for (const [join, miss] of [[false, false], [true, false], [false, true], [true, true]] as const) {
    act(() => root.unmount());
    root = createRoot(document.body.appendChild(document.createElement('div')));
    expect(await notes(join, miss)).toEqual([join, miss]);
  }
});

describe('the column of today', () => {
  const light = () => page().querySelectorAll('.trend-column.is-light').length;
  const trend = () => section('Source-reports per')!;
  const details = () => trend().querySelector('input')!.getAttribute('aria-valuetext');
  const now = (instant: string) => vi.spyOn(Date, 'now').mockReturnValue(Date.parse(instant));

  it('is lighter and says that the day is not over, by the time in Pakistan', async () => {
    now('2026-12-27T19:30:00Z'); // half past midnight on the 28th
    await open('/place/PAK.004?ui=en&lang=all&from=2026-12-16');
    expect(light()).toBe(1);
    expect(details()).toMatch(/^28 Dec 2026, .*, This day isn't over yet$/);
    expect(trend().textContent).toContain("The lighter column  is today, which isn't over yet.");
    expect([...trend().querySelectorAll('.trend-date')].at(-1)!.textContent).toBe('28 Dec');
    await click(button('Show as a table'));
    const marked = rows(trend()).filter(([day]) => day!.includes('over yet'));
    expect(marked.map(([day]) => day)).toEqual(["28 Dec 2026 This day isn't over yet"]);
  });

  it('is like the others once the day is over', async () => {
    now('2026-12-28T19:00:00Z');
    await open('/place/PAK.004?ui=en&lang=all');
    expect(light()).toBe(0);
    expect(trend().textContent).not.toContain('ighter column');
  });

  it('is asked for again when the day changes while the page is open, and only then said to be over', async () => {
    vi.useFakeTimers({ toFake: ['Date'], now: new Date('2026-12-28T18:58:00Z') });
    try {
      await open('/place/PAK.004?ui=en&days=all&lang=all'); // whose requests name no day
      expect(details()).toMatch(/This day isn't over yet$/);
      asked = [];
      const usual = globalThis.fetch;
      let answer!: () => void;
      const answered = new Promise<void>((done) => (answer = done));
      vi.stubGlobal('fetch', (path: string) => answered.then(() => usual(path)));
      vi.setSystemTime('2026-12-28T19:01:00Z'); // the 29th in Pakistan
      await act(async () => document.dispatchEvent(new Event('visibilitychange'))); // as on the way back to the tab
      expect(details()).toMatch(/This day isn't over yet$/);
      answer();
      await settle();
      await settle();
      expect(details()).toMatch(/^28 Dec 2026, .* report no event/);
      expect(details()).not.toContain('over yet');
      expect(asked.some((path) => path.includes('mentioned='))).toBe(true);
      expect(new Set(asked.map((path) => path.split('?')[0]))).toEqual(
        new Set(['/api/meta', '/api/standout', '/api/counts', '/api/timeline', '/api/articles', '/api/change']),
      );
    } finally {
      vi.useRealTimers();
    }
  });

  it('is that of the week where there is one for each week', async () => {
    now('2026-12-23T10:00:00Z'); // a Wednesday
    const from = (first: string) => {
      const days = Array.from({ length: 70 }, (_, i) => ({ day: addDays(first, i), reports: 5, articles: 9, no_event: 2 }));
      instead = { '/api/timeline': () => ({ status: 200, body: { days: days.filter(({ day }) => day <= '2026-12-23') } }) };
      return open(`/place/PAK.004?ui=en&lang=all&from=${first}`);
    };
    await from('2026-10-19'); // a Monday
    expect(light()).toBe(1);
    expect(details()).toContain("This week isn't over yet");
    expect(trend().textContent).toContain("The lighter column  is this week, which isn't over yet.");
    await from('2026-10-20');
    expect(light()).toBe(2);
    expect(trend().textContent).toContain("is a week that the range cuts off, or this week, which isn't over yet.");
  });
});

describe('news in a language that is not placed', () => {
  it('neither joins the chart nor is missing from it', async () => {
    const sources = meta.sources.map((s) =>
      s.lang === 'sd' ? { ...s, first_day: '2026-12-16', missing: [{ from: '2026-12-15', to: '2026-12-16' }] } : s,
    );
    instead = { '/api/meta': () => ({ status: 200, body: { ...meta, sources } }) };
    await open('/place/PAK.004?ui=en&days=all&lang=all');
    expect(page().querySelectorAll('.trend-chart .trend-join')).toHaveLength(0);
    expect(page().querySelectorAll('.trend-gap')).toHaveLength(1); // 17 to 28 December, as without it
    await click(button('Show as a table'));
    expect(section('Source-reports per day')!.querySelector('thead')!.textContent).toContain('Sources missingSources that joined');
  });

  it('is counted on the page of an area where only the surest are placed', async () => {
    await open('/place/PAK.003?ui=en&lang=ps');
    expect(page().querySelector('.totals')!.textContent).toBe('5 Source-reports in Pashto, last 7 days.');
  });

  it("is listed on Pakistan's page when it is all that is chosen, with no empty counts", async () => {
    await open('/place/pakistan?ui=en&days=all&lang=sd');
    expect(page().querySelector('.totals')!.textContent).toBe('35 Articles in Sindhi, not on the map yet, since 15 Dec 2026.');
    expect(titles()).toEqual(['What stands out', '35 Articles']);
    expect(list().querySelectorAll('.article')).toHaveLength(35);
  });

  it.each(['&lang=sd', '&source=awami_awaz'])('is said to be only listed on the page of an area: %s', async (filter) => {
    await open(`/place/PAK.004?ui=en${filter}`);
    expect(titles().filter((title) => title !== 'What stands out')).toEqual(['No Sindhi Articles in Punjab']);
    expect(list().textContent).toContain(
      "Articles in Sindhi are only listed, not placed or counted: placing hasn't been tested on them yet.",
    );
    expect(button('Show all days', list())).toBeUndefined(); // it would show none either
  });

  it('is said in Urdu words in the Urdu portal', async () => {
    for (const [path, said] of [
      ['/place/pakistan', 'سندھی کی 35 خبریں، جو ابھی نقشے پر نہیں، 15 دسمبر 2026 سے۔'],
      ['/place/PAK.004.005.002', 'سندھی خبروں کے مقام کے تعین کی ابھی جانچ نہیں ہوئی'],
    ]) {
      await open(`${path}?ui=ur&days=all&lang=sd`);
      expect(page().textContent).toContain(said);
      expect(english()).toEqual([]);
    }
  });
});

describe('the Urdu portal', () => {
  it.each(['/place/PAK.004', '/place/PAK.004.005.002', '/place/pakistan', '/place/PAK.002', '/place/PAK.999'])(
    'has no English left: %s',
    async (path) => {
      await open(`${path}?ui=ur`);
      expect(document.documentElement.dir).toBe('rtl');
      expect(english()).toEqual([]);
      const table = button('جدول میں دکھائیں');
      if (table) await click(table);
      expect(english()).toEqual([]);
    },
  );

  it('has the English name beside its own, and none left with no Articles or after a failure', async () => {
    await open('/place/PAK.004.005?ui=ur');
    expect(page().querySelector('.place-names')!.textContent).toBe('لاہور ڈویژنLahore division');
    await open('/place/PAK.004.005?ui=ur&lang=ur&source=dawn');
    expect(english()).toEqual([]);
    instead = { '/api/counts': () => ({ status: 422, body: { detail: 'bad' } }) };
    await open('/place/PAK.004?ui=ur&event=crime');
    expect(page().querySelector('[role="alert"]')).not.toBeNull();
    expect(english()).toEqual([]);
  });
});
