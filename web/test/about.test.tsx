// @vitest-environment happy-dom
// What the pages leave to About: they show none of it themselves, and About has all of it.
import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { MapView } from '../src/map/MapView.tsx';
import { Legend } from '../src/components/Legend.tsx';
import { ask, counts, features } from './fixtures.ts';

// The map itself needs a browser. Its legend is text like any other.
vi.mock('../src/map/MapView.tsx', () => ({ MapView: (_: Parameters<typeof MapView>[0]) => <Legend ref={null} rings={false} /> }));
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

const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 0)));
async function open(path: string) {
  history.replaceState(null, '', path);
  const page: ReactNode = path.startsWith('/place/') ? <PlaceApp key={path} /> : <App key={path} />;
  await act(async () => root.render(page));
  for (let i = 0; i < 4; i++) await settle();
}
const openAbout = async () => {
  await act(async () => document.querySelector<HTMLElement>('.about-button')!.click());
  await settle();
};
/** Everything that is read or read out. */
const words = () =>
  [
    document.body.textContent,
    ...[...document.querySelectorAll('*')].flatMap((e) => ['aria-label', 'aria-valuetext', 'title'].map((name) => e.getAttribute(name) ?? '')),
  ].join('\n');

const REMOVED = {
  en: [
    'Provisional', 'machine draft', 'Nobody has tested', 'Incomplete', 'Sources miss', 'Unplaced', 'Outside Pakistan',
    'oreign news', 'Indian-administered Kashmir', 'Line of Control', 'not drawn on the map', "placing hasn't been tested",
    'nearly the same text', 'larger area only', 'No division named', 'No district named',
  ],
  ur: [
    'عارضی نتائج', 'مشینی مسودہ', 'کسی نے نہیں جانچا', 'نامکمل:', 'مقام نامعلوم', 'بیرونِ پاکستان', 'غیر ملکی خبر',
    'انڈیا کے زیرِ انتظام کشمیر', 'لائن آف کنٹرول', 'مقام کے تعین کی ابھی جانچ', 'ایک جیسی عبارت', 'صرف بڑے علاقے', 'ڈویژن کا نام نہیں:', 'ضلعے کا نام نہیں:',
  ],
};

describe.each(['en', 'ur'] as const)('without About, in %s,', (ui) => {
  it.each([
    '/?lang=all',
    '/?lang=sd',
    '/?lang=all&area=PAK.004',
    '/?lang=en&source=jang',
    '/place/pakistan?lang=all',
    '/place/pakistan?lang=sd',
    '/place/PAK.004?lang=all',
    '/place/PAK.004.005.002?lang=en&source=jang',
  ])('%s shows none of the warnings', async (path) => {
    await open(`${path}&ui=${ui}`);
    expect(document.querySelector(path.startsWith('/place/') ? '.place-section' : '.list-head')).not.toBeNull();
    const shown = words();
    expect(REMOVED[ui].filter((text) => shown.includes(text))).toEqual([]);
    expect(document.querySelectorAll('.legend li')).toHaveLength(path.startsWith('/place/') ? 0 : 2);
  });
});

describe('About', () => {
  it.each(['/?ui=en&days=all&lang=all&event=crime&area=PAK.004', '/place/PAK.004?ui=en&days=all&lang=all&event=crime'])(
    'has the figures of what is not on the map, for the filters but of the whole country: %s',
    async (path) => {
      await open(path);
      await openAbout();
      const { specials, left_out } = counts('?exclude_outside_pakistan=true&event=crime');
      const items = [...document.querySelectorAll('.off-map li')];
      const found = items.map((li) => [new URL(li.querySelector('a')!.href).search, Number(li.querySelector('b')!.textContent!.split(' ')[0])]);
      const of = (id: string) => [`?ui=en&days=all&event=crime&lang=all&area=${id}`, [...specials, ...left_out].find((s) => s.id === id)?.reports ?? 0];
      expect(found).toEqual(['PAKISTAN_WIDE', 'OUTSIDE_PAKISTAN', 'INDIAN_ADMINISTERED_KASHMIR', 'UNPLACED'].map(of));
    },
  );

  it('claims no test while no news language has passed one', async () => {
    const real = globalThis.fetch;
    vi.stubGlobal('fetch', async (path: string) => {
      const meta = await real(path);
      if (path !== '/api/meta') return meta;
      const body = await meta.json();
      return Response.json({ ...body, languages: body.languages.map((l: object) => ({ ...l, tested: false })) });
    });
    await open('/?ui=en&lang=all');
    await openAbout();
    const about = document.querySelector('dialog')!.textContent!;
    expect(about).toContain('Nobody has tested yet how often the place and the Event type are right.');
    expect(about).not.toMatch(/How often is the place right|UCDP/);
  });

  it.each([
    [[], []],
    [['area'], ['in the area that the text speaks of most. It']],
    [['country'], ['in the country as a whole, when']],
    [['area', 'country'], ['in the area that the text speaks of most. It is wrong more often. For Pashto, the looser rule also places some in the country as a whole. All others']],
  ])('says what a looser rule adds in a language, and nothing where it adds nothing: %s', async (looser, said) => {
    const real = globalThis.fetch;
    vi.stubGlobal('fetch', async (path: string) => {
      const meta = await real(path);
      if (path !== '/api/meta') return meta;
      const body = await meta.json();
      return Response.json({ ...body, languages: body.languages.map((l: { id: string }) => ({ ...l, looser: l.id === 'ps' ? looser : [] })) });
    });
    await open('/?ui=en&lang=all');
    await openAbout();
    const about = document.querySelector('dialog')!.textContent!;
    expect(about.includes('For Pashto, a looser rule')).toBe(said.length > 0);
    for (const words of said) expect(about).toContain(words);
  });

  it('explains the looser rule once for all languages that have it', async () => {
    const real = globalThis.fetch;
    vi.stubGlobal('fetch', async (path: string) => {
      const meta = await real(path);
      if (path !== '/api/meta') return meta;
      const body = await meta.json();
      const looser: Record<string, string[]> = { ps: ['area'], sd: ['area', 'country'] };
      return Response.json({ ...body, languages: body.languages.map((l: { id: string }) => ({ ...l, surest: l.id in looser, looser: looser[l.id] ?? [] })) });
    });
    await open('/?ui=en&lang=all');
    await openAbout();
    const about = document.querySelector('dialog')!.textContent!;
    expect(about.match(/a looser rule/g)).toHaveLength(1);
    expect(about).toMatch(/For (Pashto and Sindhi|Sindhi and Pashto), a looser rule .* For Sindhi, the looser rule also places some in the country/);
  });

  it('lists the Articles of one on the map page, which goes on from there', async () => {
    await open('/?ui=en&lang=all');
    await openAbout();
    const foreign = [...document.querySelectorAll<HTMLElement>('.off-map a')].find((a) => a.textContent === 'Outside Pakistan')!;
    const dialog = document.querySelector('dialog')!;
    let behind: boolean | null = null; // a browser gives nothing behind an open dialog the focus
    document.querySelector('#list-title')!.addEventListener('focus', () => (behind = dialog.open));
    await act(async () => foreign.click());
    await settle();
    expect(behind).toBe(false);
    expect(document.querySelector('dialog')).toBeNull();
    expect(location.search).toBe('?ui=en&lang=all&area=OUTSIDE_PAKISTAN');
    expect(document.querySelector('#list-title')!.textContent).toMatch(/^Outside Pakistan: [\d,]+ Articles$/);
    expect(document.activeElement).toBe(document.querySelector('#list-title'));
  });

  it.each([
    ['en', ['Why is an Article counted here?', 'How often is the place right?', 'How we count', "News that isn't on the map", 'Translated headlines', 'Missing days', 'The map', 'The list', 'Boundaries, symbols and fonts']],
    ['ur', ['خبر اسی علاقے میں کیوں شمار ہوتی ہے؟', 'مقام کتنی بار درست ہوتا ہے؟', 'گنتی کا طریقہ', 'جو خبریں نقشے پر نہیں', 'ترجمہ شدہ سرخیاں', 'جن دنوں کی خبریں نہیں ملیں', 'نقشہ', 'خبروں کی فہرست', 'حدود، نشانات اور فونٹس']],
  ])('has each subject under its heading, in %s', async (ui, headings) => {
    await open(`/?ui=${ui}&lang=all`);
    await openAbout();
    const about = document.querySelector('dialog')!;
    expect([...about.querySelectorAll('h3')].map((h) => h.textContent)).toEqual(headings);
    // The question is answered at once, from everyday news.
    expect(about.textContent).toContain(ui === 'en' ? 'How often is the place right?In about 8 of 10 Articles, as far as we know. In a sample of everyday news the district was right in 86 of 99 English Articles' : 'مقام کتنی بار درست ہوتا ہے؟جہاں تک ہمیں معلوم ہے، 10 میں سے تقریباً 8 خبروں میں۔');
    // English has passed its test. Urdu and the Event types are still to come, and the page says so.
    expect(about.textContent).toContain(ui === 'en' ? '84% of 61 events were in the right district.' : '61 واقعات میں سے 84 فیصد درست ضلعے میں تھے');
    expect(about.textContent).toContain(ui === 'en' ? 'in Khyber Pakhtunkhwa and Balochistan, so this says little' : 'خیبر پختونخوا اور بلوچستان کے تھے');
    expect(about.textContent).toContain(ui === 'en' ? "Urdu news and the Event types haven't been compared" : 'نہ اردو خبروں کا ایسے ریکارڈ سے موازنہ ہوا ہے، نہ واقعے کی نوعیت کا');
    expect(about.querySelector('a[href="https://ucdp.uu.se/downloads/"]')).not.toBeNull();
    expect(about.textContent!.includes('مشینی مسودہ')).toBe(ui === 'ur');
    expect(about.textContent).toContain(ui === 'en' ? 'Articles in Sindhi are only listed' : 'سندھی خبروں کے مقام کے تعین');
    // Pashto shows only its surest: how its places are found, that nobody tested them, and how many there are.
    expect(about.textContent).toContain(ui === 'en' ? 'news in Pashto' : 'پشتو خبروں کے مقام طے کرنے والا');
    expect(about.textContent).toContain(ui === 'en' ? 'Nobody has tested how often any of these places are right.' : 'کسی نے نہیں جانچا');
    expect(about.textContent).toContain(ui === 'en' ? 'Pashto: 5 of 20 Articles have a place.' : 'پشتو: 20 میں سے 5 خبروں کا مقام طے ہوا۔');
    const days = [...about.querySelectorAll('.missing-days li')].map((li) => li.textContent);
    expect(days).toHaveLength(3);
    if (ui === 'en') expect(days.join()).toContain('Geo News: 18–22 Dec 2026');
  });
});
