// @vitest-environment happy-dom
// The start of a page whose script fails to load, or which fails while it is drawn.
import { act } from 'react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';

vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);

const fail = () => {
  throw new Error('broken');
};
beforeEach(() => {
  localStorage.clear();
  document.body.innerHTML = '<div id="root"></div>';
  vi.spyOn(console, 'error').mockImplementation(() => {});
  vi.resetModules();
});
afterEach(() => {
  vi.doUnmock('../src/App.tsx');
  vi.doUnmock('../src/place/PlacePage.tsx');
  vi.restoreAllMocks();
});

const words = {
  en: 'Something went wrong, and this page could not be shown.Load the page again',
  ur: 'کوئی خرابی پیش آ گئی، اس لیے یہ صفحہ دکھایا نہیں جا سکا۔صفحہ دوبارہ کھولیں',
};

it.each([
  ['the map page fails to load', '/?ui=en', '../src/App.tsx', fail, 'en'],
  ['the map page fails while drawn', '/?ui=ur', '../src/App.tsx', () => ({ App: fail }), 'ur'],
  ['a place page fails to load', '/place/PAK.004?ui=ur', '../src/place/PlacePage.tsx', fail, 'ur'],
  ['a place page fails while drawn', '/place/PAK.004?ui=en', '../src/place/PlacePage.tsx', () => ({ PlaceApp: fail }), 'en'],
] as const)('%s: says so and offers to load it again', async (_, path, module, made, ui) => {
  vi.doMock(module, made);
  history.replaceState(null, '', path);
  await act(async () => {
    await import('../src/main.tsx');
  });
  await vi.waitFor(() => expect(document.querySelector('[role="alert"]')).not.toBeNull(), 10_000);
  expect(document.querySelector('main')!.textContent).toBe(words[ui]);
  const { documentElement } = document;
  await vi.waitFor(() => expect([documentElement.lang, documentElement.dir]).toEqual([ui, ui === 'ur' ? 'rtl' : 'ltr']), 10_000);
  const reload = vi.spyOn(location, 'reload').mockImplementation(() => {});
  document.querySelector('button')!.click();
  expect(reload).toHaveBeenCalledOnce();
});
