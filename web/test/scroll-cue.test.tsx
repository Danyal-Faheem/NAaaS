// @vitest-environment happy-dom
// The sign that the list goes on, with the page's own styles.
import { readFileSync } from 'node:fs';
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { ScrollCue } from '../src/components/ScrollCue.tsx';

vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
vi.stubGlobal('ResizeObserver', class {
  observe() {}
  disconnect() {}
});

let root: Root;
beforeEach(() => {
  const style = document.head.appendChild(document.createElement('style'));
  style.textContent = readFileSync('src/styles.css', 'utf8');
  root = createRoot(document.body.appendChild(document.createElement('div')));
});
afterEach(() => {
  act(() => root.unmount());
  document.body.replaceChildren();
  document.head.replaceChildren();
  vi.restoreAllMocks();
});

/** The list is longer than the screen, and the page is this far down. */
function show(width: number, scrolled = 0) {
  vi.spyOn(window, 'matchMedia').mockImplementation((query) => ({ matches: query.includes('max-width') && width < 900 }) as MediaQueryList);
  (window as unknown as { happyDOM: { setViewport: (size: object) => void } }).happyDOM.setViewport({ width, height: 390 });
  const page = document.documentElement;
  Object.defineProperties(page, { scrollHeight: { value: 5000, configurable: true }, clientHeight: { value: 390, configurable: true } });
  page.scrollTop = scrolled;
  act(() => root.render(<section className="list"><ScrollCue /></section>));
  return document.querySelector('.scroll-cue')!;
}

it('leads to the list from the lower edge of a small screen until the page is scrolled, though the list may begin below it', () => {
  expect(getComputedStyle(show(844).querySelector('button')!).position).toBe('fixed');
  expect(show(844, 100).querySelector('button')).toBeNull();
});

it('is only the fade where the list scrolls by itself', () => {
  for (const button of show(1440).querySelectorAll('button')) expect(getComputedStyle(button).display).toBe('none');
});
