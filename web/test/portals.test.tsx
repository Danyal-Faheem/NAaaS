// @vitest-environment happy-dom
// What differs between the portals: their news, the switch between them, and translated headlines.
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Article } from '../src/api-types.ts';
import { articles, ask, features, meta } from './fixtures.ts';

vi.mock('../src/map/MapView.tsx', () => ({ MapView: () => null })); // needs a browser; checked there
vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);

const { App } = await import('../src/App.tsx');
const { PlaceApp } = await import('../src/place/PlacePage.tsx');

let root: Root;
beforeEach(() => {
  localStorage.clear();
  vi.stubGlobal('fetch', async (path: string) => {
    const geo = /^\/geo\/v2\/(\w+)\.geojson$/.exec(path)?.[1];
    if (geo) return Response.json({ type: 'FeatureCollection', features: features(geo) });
    const { status, body } = ask(path);
    return Response.json(body, { status });
  });
  root = createRoot(document.body.appendChild(document.createElement('div')));
});
afterEach(() => {
  act(() => root.unmount());
  document.body.replaceChildren();
});

const settle = async () => {
  for (let i = 0; i < 4; i++) await act(() => new Promise((resolve) => setTimeout(resolve)));
};
async function open(path: string) {
  history.replaceState(null, '', path);
  const page: ReactNode = path.startsWith('/place/') ? <PlaceApp key={path} /> : <App key={path} />;
  await act(async () => root.render(page));
  await settle();
}
const one = <T extends HTMLElement>(selector: string) => document.querySelector<T>(selector)!;
const choices = () =>
  [...document.querySelectorAll('.news-language button')].map((b) => b.textContent + (b.getAttribute('aria-pressed') === 'true' ? ' *' : ''));
async function about(): Promise<string> {
  await act(async () => one('.about-button').click());
  await settle();
  return one('dialog').textContent!;
}

describe('the news of each portal', () => {
  it.each([
    ['ur', ['اردو خبریں *', 'تمام زبانیں']],
    ['sd', ['سنڌي خبرون *', 'سڀ ٻوليون']],
    ['ps', ['پښتو خبرونه *', 'ټولې ژبې']],
    ['pnb', ['پنجابی خبراں *', 'ساریاں بولیاں']],
  ])('is in its own language: %s', async (ui, offered) => {
    await open(`/?ui=${ui}`);
    expect(choices()).toEqual(offered);
    expect(one('.news-language span')).toBeNull();
    expect(document.querySelectorAll('.article').length).toBeGreaterThan(5);
  });

  it.each(['/?ui=bal', '/place/PAK.004?ui=bal'])('without any says so, shows all and offers Urdu: %s', async (path) => {
    await open(path);
    expect(one('.news-language span').textContent).toBe('انگت بلوچی ھال نیست');
    expect(choices()).toEqual(['اردو ھال', 'درستیں زبان *']);
    expect(document.querySelectorAll('.article').length).toBeGreaterThan(5);
    expect(await about()).toContain('بلوچی کی ایسی کوئی پاکستانی نیوز ویب سائٹ نہیں ملی');
  });
});

describe('the switch', () => {
  const pick = async (ui: string) => {
    const select = one<HTMLSelectElement>('.portal-language select');
    select.value = ui;
    await act(async () => select.dispatchEvent(new Event('change', { bubbles: true })));
    await settle();
  };

  it('offers each language in its own letters, and changes the page, the address and the default news', async () => {
    await open('/?ui=en&event=crime');
    const select = one<HTMLSelectElement>('.portal-language select');
    expect([...select.options].map((o) => [o.lang, o.dir, o.textContent])).toEqual([
      ['en', 'ltr', 'English'],
      ['ur', 'rtl', 'اردو'],
      ['sd', 'rtl', 'سنڌي'],
      ['ps', 'rtl', 'پښتو'],
      ['pnb', 'rtl', 'پنجابی'],
      ['bal', 'rtl', 'بلوچی'],
    ]);
    expect(select.labels[0]!.textContent).toContain('Portal language');
    await pick('sd');
    expect(location.search).toBe('?ui=sd&event=crime');
    expect([document.documentElement.lang, document.documentElement.dir]).toEqual(['sd', 'rtl']);
    expect(choices()).toEqual(['سنڌي خبرون *', 'سڀ ٻوليون']);
    expect(one('.portal-language select')).toBe(select); // the focus stays on it
  });

  it('keeps news that the reader chose', async () => {
    await open('/?ui=en&lang=ur');
    await pick('ps');
    expect(location.search).toBe('?ui=ps&lang=ur');
    expect(one('.news-note').textContent).toBe('خبرونه لا هم په اردو دي. پښتو خبرونه وښایئ');
  });
});

describe('a translated headline', () => {
  const [first] = articles('?lang=pnb&exclude_outside_pakistan=true').items as [Article];

  it("is shown with a sign that a machine wrote it, the publisher's own headline and the publisher's address", async () => {
    await open('/?ui=pnb');
    const [title, sign, original] = [one('.article h3'), one('.article .machine'), one('.article .original')];
    expect([title.textContent, title.lang, title.dir, title.className]).toEqual([first.translated!.title, 'pnb', 'rtl', 'nastaliq']);
    expect(sign.textContent).toBe('مشینی ترجمہ');
    expect(title.querySelector('a')!.href).toBe(first.url);
    const own = original.querySelector<HTMLElement>('[lang]')!;
    expect([own.textContent, own.lang, own.dir]).toEqual([first.title, first.lang, first.lang === 'en' ? 'ltr' : 'rtl']);
    expect(original.textContent).toBe(`ادارے دی اپنی سرخی: ${first.title}`);
  });

  it('is shown in any portal that asks for that language', async () => {
    await open('/place/pakistan?ui=en&lang=pnb');
    expect(one('.article h3').lang).toBe('pnb');
    expect(one('.article .machine').textContent).toBe('Machine translation');
  });

  it("gives way to the publisher's own among all languages", async () => {
    await open('/?ui=pnb&lang=all');
    expect(document.querySelectorAll('.article').length).toBeGreaterThan(5);
    expect(document.querySelectorAll('.machine, .original, .article h3[lang="pnb"]')).toHaveLength(0);
  });

  it("doesn't make an Article one in that language", async () => {
    await open('/?ui=en&lang=pnb');
    expect(one('.totals').textContent).toMatch(/^[\d,]+ Source-reports, last 7 days\.$/);
    await open('/?ui=en&lang=pnb&from=2026-12-16&to=2026-12-17');
    expect(one('#list-title').textContent).toBe('No Articles');
  });

  it('has only the days with translations in the trend chart', async () => {
    const { from, to } = meta.languages!.find((l) => l.id === 'pnb')!.translated!;
    await open('/place/pakistan?ui=en&lang=pnb');
    const text = one('.trend-chart').closest('.place-section')!.outerHTML;
    expect([from, to]).toEqual(['2026-12-22', '2026-12-28']);
    expect(text).toContain('22 Dec');
    expect(text).not.toContain('16 Dec');
    await open('/place/pakistan?ui=en&lang=pnb&from=2026-12-16&to=2026-12-17'); // no such day at all
    expect(one('h1').textContent).toBe('Pakistan');
  });

  it('is explained in About, with its days', async () => {
    await open('/?ui=en&lang=pnb');
    const text = await about();
    expect(text).toMatch(/Punjabi: [\d,]+ Articles, 22–28 Dec 2026/);
    expect(text).toContain('Machine translation');
  });
});

it.each([
  ['ur', 'اردو دان'],
  ['sd', 'سنڌي ڄاڻندڙ'],
  ['ps', 'پښتو ژبي'],
  ['pnb', 'پنجابی جانن والے'],
  ['bal', 'وضاحتیں اردو میں'],
])('About says that nobody has checked the wording of %s', async (ui, part) => {
  await open(`/?ui=${ui}`);
  expect(await about()).toContain(part);
});
