import type { ArticlePage, Change, Counts, Day, Meta } from './api-types.ts';
import { NO_EVENT } from './choice.ts';
import type { Messages } from './i18n/en.ts';
import { format, textOf, type Ui } from './i18n/text.ts';
import { NO_FILTERS, toParams, type Query } from './url-state.ts';

export class ApiError extends Error {
  constructor(
    readonly kind: keyof Messages['error'],
    /** The API's own words, in English. */
    readonly detail = '',
  ) {
    super(kind);
  }
}

export function errorText(ui: Ui, error: Error): string {
  const { kind, detail } = error instanceof ApiError ? error : new ApiError('unknown');
  return format(textOf(ui).error[kind], { detail });
}

async function getJson<T>(url: string, signal: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, { signal, headers: { accept: 'application/json' } });
  } catch (error) {
    if (signal.aborted) throw error;
    throw new ApiError('unreachable');
  }
  if (!response.ok) {
    const body = (await response.json().catch(() => null)) as { detail?: unknown } | null;
    const detail = typeof body?.detail === 'string' ? ` (${body.detail})` : '';
    throw response.status >= 500 ? new ApiError('down') : new ApiError('refused', detail);
  }
  return (await response.json()) as T;
}

export const fetchMeta = (signal: AbortSignal) => getJson<Meta>('/api/meta', signal);

// With no area chosen, totals and the list leave foreign news out. It is asked of the API only, never put
// in the page's address.
function request(state: Query, extra: Record<string, string> = {}) {
  return toParams(state, state.area ? extra : { ...extra, exclude_outside_pakistan: 'true' });
}

export const fetchCounts = (state: Query, signal: AbortSignal) =>
  getJson<Counts>(`/api/counts?${request(state)}`, signal);

/** Null where there is nothing to compare with. */
export const fetchChange = async (state: Query, signal: AbortSignal) =>
  (await getJson<{ change: Change | null }>(`/api/change?${request(state)}`, signal)).change;

export const fetchTimeline = async (state: Query, signal: AbortSignal) =>
  (await getJson<{ days: Day[] }>(`/api/timeline?${request(state)}`, signal)).days;

/** From the top, or from the cursor that the page before gave. `limit` is the API's own unless given. */
const paged = (cursor: string | null, limit?: number) => ({
  ...(limit && { limit: String(limit) }),
  ...(cursor && { cursor }),
});

export const fetchArticles = (state: Query, cursor: string | null, signal: AbortSignal, limit?: number) =>
  getJson<ArticlePage>(`/api/articles?${request(state, paged(cursor, limit))}`, signal);

/** The Articles that name the area but are counted elsewhere, foreign news included. */
export const fetchMentions = (state: Query & { area: string }, cursor: string | null, signal: AbortSignal, limit: number) =>
  getJson<ArticlePage>(
    `/api/articles?${toParams({ ...state, area: null }, { mentioned: state.area, ...paged(cursor, limit) })}`,
    signal,
  );

/** All Articles of a list, as a file. */
export const csvHref = (state: Query) => `/api/articles.csv?${request(state)}`;

/** How many Articles a list marked `mark` would gain if it were loaded again. */
export const fetchNewCount = async (state: Query, mark: string, signal: AbortSignal) =>
  (await getJson<ArticlePage>(`/api/articles?${request(state, { new_since: mark, limit: '1' })}`, signal)).total;

/** How many Articles that report an event these places have had since a mark, in every language. */
export const fetchNewIn = async (places: string[], mark: string, signal: AbortSignal) => {
  const query: Query = { ...NO_FILTERS, events: { only: false, ids: [NO_EVENT] }, lang: null, area: null, within: places };
  return (await getJson<ArticlePage>(`/api/articles?${toParams(query, { new_since: mark, limit: '1' })}`, signal)).total;
};

export const fetchJson = getJson;
