// The ways out of an empty list: how many Articles it would have in all languages, and how many over all days.

import { fetchArticles } from './api.ts';
import { toParams, type Query, type ViewState } from './url-state.ts';
import { useLoad } from './useData.ts';

/** One that a list can offer. */
export interface Way {
  /** What the list would then be of. */
  query: Query;
  onClick: () => void;
}

export const allDays = <T extends ViewState>(state: T): T => ({ ...state, from: null, to: null, days: 'all' });

/**
 * How many Articles each of these ways leads to, none for one that isn't given: a small request for each. Undefined until
 * both are known, and null if that failed.
 */
export function useElsewhere(...ways: (Way | undefined)[]): number[] | null | undefined {
  const asked = ways.some(Boolean);
  const { data, error, loading } = useLoad(asked ? `elsewhere ${ways.map((way) => way && toParams(way.query)).join(' ')}` : null, (signal) =>
    Promise.all(ways.map(async (way) => (way ? (await fetchArticles(way.query, null, signal, 1)).total : 0))),
  );
  if (!asked) return ways.map(() => 0);
  return error ? null : loading ? undefined : data!;
}
