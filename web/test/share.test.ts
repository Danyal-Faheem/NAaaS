import { expect, it } from 'vitest';
import { parseSearch, type News } from '../src/url-state.ts';
import { shareHref, viewIn } from '../src/share.ts';
import { meta } from './fixtures.ts';

const shared = (search: string) => shareHref({ ...parseSearch(search), ui: 'en' }, 'en', meta, null);

it('a link for somebody else has both dates, whichever the address has', () => {
  expect(meta.last_day).toBe('2026-12-28');
  expect(shared('')).toBe('/?ui=en&from=2026-12-22&to=2026-12-28');
  expect(shared('?days=2&q=fog')).toBe('/?ui=en&from=2026-12-27&to=2026-12-28&q=fog');
  expect(shared('?days=all')).toBe(`/?ui=en&from=${meta.first_day}&to=2026-12-28`);
  expect(shared('?from=2026-12-20&to=2026-12-21')).toBe('/?ui=en&from=2026-12-20&to=2026-12-21');
  expect(shared('?from=2026-12-20')).toBe('/?ui=en&from=2026-12-20&to=2026-12-28');
  expect(shared('?from=2027-01-20')).toBe('/?ui=en&from=2027-01-20');
});

it('and the news language where the news is not in the language of the portal', () => {
  const link = (search: string, news: News) => new URLSearchParams(shareHref({ ...parseSearch(search), ui: 'pnb' }, news, meta, null).slice(1)).get('lang');
  expect(link('?lang=all', 'all')).toBe('all');
  expect(link('', 'ur')).toBeNull(); // the portal opens on it by itself
  expect(link('', 'pnb')).toBe('pnb'); // which it does only while the translated headlines are new
});

it('the view is read from an address only where it is one', () => {
  expect(viewIn('?view=66.1_24_70.25_28')).toEqual([66.1, 24, 70.25, 28]);
  for (const view of ['', '66_24_70', '66_24_70_28_1', '70_24_66_28', '66_28_70_24', '66_24_70_', 'a_b_c_d', '66_24_270_28', '66_-89_70_28']) {
    expect(viewIn(`?view=${view}`), view).toBeNull();
  }
});
