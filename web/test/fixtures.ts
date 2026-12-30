import { readFileSync } from 'node:fs';
import type { Feature, Geometry } from 'geojson';
import type { MockOptions, ShapeProperties } from '../mock/api.ts';
import { loadMock } from '../mock/load.ts';
import type { ArticlePage, Counts, Meta, Pending } from '../src/api-types.ts';
import { loadText, UIS } from '../src/i18n/text.ts';

// As main.tsx does for the one that the page opens in.
await Promise.all(UIS.map(loadText));

const here = import.meta.url; // written into the next line, Vite would make it a web address in tests with a page
export const geoDir = new URL('../public/geo/v2/', here);

export function features(name: string): Feature<Geometry, ShapeProperties>[] {
  return JSON.parse(readFileSync(new URL(`${name}.geojson`, geoDir), 'utf8')).features;
}

/** Asks an API of its own, such as one with tehsils: `apiWith({ tehsils: ['ur'] })`. */
export function apiWith(options?: MockOptions) {
  const handle = loadMock(geoDir, options);
  return (path: string) => handle(new URL(path, 'http://localhost'));
}

export const ask = apiWith();

export const meta = ask('/api/meta').body as Meta;
export const counts = (query = '') => ask(`/api/counts${query}`).body as Counts;
export const articles = (query = '') => ask(`/api/articles${query}`).body as ArticlePage;

/** Two Pending areas as the areas file has them: a tehsil that is a district by now, and a division made of several districts. */
export const PENDING: Pending[] = [
  { id: 'PENDING:TALAGANG', level: 3, name: 'Talagang', names: { ur: 'تلہ گنگ' }, also: ['Tala Gang'], leads_to: 'PAK.004.007.002.004', named_on: '2026-04-15', source: 'https://example.org/talagang' },
  { id: 'PENDING:GUJRAT_DIVISION', level: 2, name: 'Gujrat', names: { ur: 'گجرات' }, also: [], leads_to: 'PAK.004.004', named_on: '2026-04-15', source: 'https://example.org/gujrat' },
];
