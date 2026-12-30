// @vitest-environment happy-dom
// The popups in the whole page. Escape and the return of the focus are the browser's own work, checked in one.
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { reset } from './fake-data.ts';
import { meta } from './fixtures.ts';

vi.mock('../src/map/MapView.tsx', () => ({ MapView: () => null }));
vi.mock('../src/useData.ts', async () => (await import('./fake-data.ts')).useData);
vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);

const { App } = await import('../src/App.tsx');

let root: Root;
function open(search: string) {
  history.replaceState(null, '', search);
  act(() => root.render(<App />));
}
beforeEach(() => {
  reset();
  localStorage.clear();
  root = createRoot(document.body.appendChild(document.createElement('div')));
});
afterEach(() => act(() => root.unmount()));

const click = (element: Element) => act(() => (element as HTMLElement).click());
const button = (text: string, within: ParentNode = document) =>
  [...within.querySelectorAll('button')].find((b) => b.textContent === text)!;
const source = (name: string) => button(name, document.querySelector('.rail')!);
const popup = () => document.querySelector('dialog');
const chosen = () => new URLSearchParams(location.search).getAll('source');

it('opens from the name of a Source and leaves the filter alone', () => {
  open('?ui=en&lang=all');
  click(source('Geo News'));
  expect(popup()!.open).toBe(true);
  expect(popup()!.textContent).toMatch(
    /^Geo NewsEnglish newsWorking normally\.Last collected28 Dec 2026, 20:00 Pakistan timeCollected since15 Dec 2026Missing days18–22 Dec 2026In all of Pakistan, with these filters: [\d,]+ Source-reports from [\d,]+ Articles, plus \d+ that report no event\.Show only this SourceClose$/,
  );
  expect(chosen()).toEqual([]);
});

it('says what is wrong, that no days are missing, and what the counts are of', () => {
  open('?ui=en&lang=all&area=PAK.004');
  click(source('Jang'));
  expect(popup()!.textContent).toContain('The Source has refused requests since 25 Dec.');
  expect(popup()!.textContent).toContain('Missing daysNone');
  expect(popup()!.textContent).toContain('In all of Pakistan, with these filters: ');
  const row = source('Jang').closest('.source-row')!;
  expect(row.querySelector('.sign')!.textContent).toBe('Not collected');
  expect(source('Dawn').closest('.source-row')!.querySelector('.sign')).toBeNull();
});

it('is not opened by the box, which filters and has the name of the Source', () => {
  open('?ui=en');
  const box = source('Dawn').closest('.source-row')!.querySelector('input')!;
  expect(document.getElementById(box.getAttribute('aria-labelledby')!)!.textContent).toBe('Dawn');
  expect(box.checked).toBe(true);
  click(box);
  expect([box.checked, location.search]).toEqual([false, '?ui=en&not_source=dawn']);
  expect(popup()).toBeNull();
  click(box);
  expect([box.checked, location.search]).toEqual([true, '?ui=en']);
});

it('closes with its button and a click beside it, not one inside', () => {
  open('?ui=en');
  click(source('Dawn'));
  click(popup()!.querySelector('p')!);
  expect(popup()).not.toBeNull();
  click(button('Close'));
  expect(popup()).toBeNull();
  click(source('Dawn'));
  click(popup()!);
  expect(popup()).toBeNull();
});

it('shows only the Source, and then all of them again', () => {
  open('?ui=en&source=geo&source=app');
  click(source('Dawn'));
  click(button('Show only this Source'));
  expect(chosen()).toEqual(['dawn']);
  expect(popup()).toBeNull();
  click(source('Dawn'));
  click(button('Show all Sources'));
  expect(chosen()).toEqual([]);
});

it.each([
  ['?ui=en&lang=en', '?ui=en&source=dawn&lang=en'],
  ['?ui=en&lang=all', '?ui=en&source=dawn&lang=all'],
  ['?ui=ur&lang=all', '?ui=ur&source=dawn&lang=all'],
  ['?ui=ur&lang=en', '?ui=ur&source=dawn&lang=en'],
])('shows only the Source, in the news shown before: %s', (search, after) => {
  localStorage.setItem('naaas-news', 'ur');
  open(search);
  const urdu = search.includes('ui=ur');
  click(source(urdu ? 'ڈان' : 'Dawn'));
  click(button(urdu ? 'صرف اس ادارے کی خبریں دکھائیں' : 'Show only this Source'));
  expect(location.search).toBe(after);
  expect(localStorage.getItem('naaas-news')).toBe('ur'); // the reader chose nothing else
});

it('tells about the portal, with a name for every symbol', () => {
  open('?ui=en');
  click(button('About'));
  expect(popup()!.querySelector('h2')!.textContent).toBe('About NAaaS');
  expect(popup()!.querySelectorAll('dd .symbol')).toHaveLength(meta.event_types.length);
  click(button('Close'));
  expect(popup()).toBeNull();
});

it('tells about the portal in Urdu, but for the names of data and licences', () => {
  open('?ui=ur');
  click(button('تعارف'));
  for (const english of popup()!.querySelectorAll('bdi[lang="en"]')) english.textContent = '';
  expect(popup()!.textContent!.replace(/NAaaS|MIT|OFL/g, '')).not.toMatch(/[A-Za-z]/);
});

it('is in Urdu in the Urdu portal', () => {
  open('?ui=ur');
  click(source('روزنامہ جنگ'));
  expect(popup()!.textContent).toMatch(/^روزنامہ جنگاردو خبریں/);
  expect(popup()!.textContent).not.toMatch(/[A-Za-z]/);
});
