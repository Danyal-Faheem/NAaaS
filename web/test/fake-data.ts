// Stands in for src/useData.ts: the mock API's answers at once, and the states that a test asks for.
import type { Entry } from '../src/api-types.ts';
import { ApiError } from '../src/api.ts';
import { placeFor, type AreaTree } from '../src/areas.ts';
import type { Query } from '../src/url-state.ts';
import type { Snapshot } from '../src/useData.ts';
import { articles, counts, meta } from './fixtures.ts';

const usual = { loaded: true, failed: false, empty: false, items: null as Entry[] | null };
export const state = { ...usual };
export const reset = () => Object.assign(state, usual);

const still = { loading: false, retry: () => {} };

export const useData = {
  useLoad: (key: string | null) => ({
    ...still,
    error: state.failed ? new ApiError('refused', ' (bad from)') : null,
    data: state.loaded ? (key === 'meta' ? meta : key?.startsWith('counts') ? counts() : key?.startsWith('elsewhere') ? [12, 4] : null) : null,
  }),
  useSnapshot: (query: Query, tree: AreaTree) => {
    const page = articles(`?exclude_outside_pakistan=true${query.area ? `&area=${query.area}` : ''}`);
    const shown = state.empty ? { ...page, total: 0, items: [] } : { ...page, total: 5 };
    const data: Snapshot = { query, place: placeFor(tree, query.area), country: counts(query.lang ? `?lang=${query.lang}` : ''), page: shown };
    return { ...still, error: null, data, country: data.country };
  },
  countsKey: () => '',
  useMore: (snapshot: Snapshot) => ({
    ...still,
    items: state.items ?? snapshot.page.items,
    next: 'more',
    error: new ApiError('down'),
  }),
  moreArticles: () => {},
  useNewArticles: () => 3,
  useNow: () => Date.parse('2026-12-28T15:00:00Z'),
};
