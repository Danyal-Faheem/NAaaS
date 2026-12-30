// The address of exactly what is on the screen, for somebody else: a link of the usual kind moves on with the days, and opens the
// map where the page would open it.

import type { Meta } from './api-types.ts';
import type { Bounds } from './geometry.ts';
import { translatedInto, type Address } from './languages.ts';
import { lastDay, queryOf, toSearch, type News } from './url-state.ts';

/** The part of the country that such an address shows, west, south, east and north; null for any other address. */
export function viewIn(search: string): Bounds | null {
  const parts = (new URLSearchParams(search).get('view') ?? '').split('_');
  const [west = NaN, south = NaN, east = NaN, north = NaN] = parts.map((part) => (part ? Number(part) : NaN));
  const right = parts.length === 4 && west >= -180 && west < east && east <= 180 && south >= -85 && south < north && north <= 85;
  return right ? [west, south, east, north] : null;
}

/** With dates in place of "last 7 days", and with what the map shows if the reader has moved it. */
export function shareHref(state: Address, news: News, meta: Meta, view: Bounds | null): string {
  const from = queryOf(state, news, meta).from ?? meta.first_day;
  const last = lastDay(meta);
  const to = state.to ?? (from && from > last ? null : last);
  // Translated headlines are the usual news only while they are new.
  const lang = translatedInto(meta, news) ? news : state.lang;
  const search = toSearch({ ...state, days: null, from, to, lang });
  return `/${search}${view ? `&view=${view.map((degrees) => +degrees.toFixed(3)).join('_')}` : ''}`;
}
