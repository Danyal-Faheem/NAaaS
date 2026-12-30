import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, fetchArticles, fetchCounts, fetchNewCount } from './api.ts';
import type { AreaTree, Place } from './areas.ts';
import { placeFor } from './areas.ts';
import type { ArticlePage, Counts } from './api-types.ts';
import { loadTehsils, type Tehsils } from './shapes.ts';
import { toParams, type Query } from './url-state.ts';
import { whileVisible } from './visible.ts';

const asError = (error: unknown) => (error instanceof Error ? error : new ApiError('unknown'));

export interface Loaded<T> {
  data: T | null;
  error: Error | null;
  loading: boolean;
  retry: () => void;
}

/**
 * Loads once per key, aborting the request a newer key replaces. The previous data stays
 * available while the next one loads.
 */
export function useLoad<T>(key: string | null, load: (signal: AbortSignal, attempt: number) => Promise<T>): Loaded<T> {
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ id: string; data: T | null; error: Error | null } | null>(null);
  const id = key === null ? null : `${attempt} ${key}`;
  const loader = useRef(load);
  loader.current = load;

  useEffect(() => {
    if (id === null) return;
    const controller = new AbortController();
    loader.current(controller.signal, attempt).then(
      (data) => {
        if (!controller.signal.aborted) setResult({ id, data, error: null });
      },
      (error: unknown) => {
        if (controller.signal.aborted) return;
        setResult({ id, data: null, error: asError(error) });
      },
    );
    return () => controller.abort();
  }, [id]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  const current = result?.id === id;
  return {
    data: result?.data ?? null,
    error: current ? result.error : null,
    loading: !current,
    retry,
  };
}

export interface Snapshot {
  query: Query;
  place: Place;
  country: Counts;
  page: ArticlePage;
}

/** What the counts depend on: all but the view of the map, which only the list follows. */
export const countsKey = (query: Query) => toParams({ ...query, within: null }).toString();

const NOTHING: ArticlePage = { total: 0, items: [], next: null, mark: null };

/** How long counts serve beside a list that is loaded again. After that they would tell of older news than the list has. */
const COUNTS_HOLD = 120_000;

// Counts and the first page of Articles arrive together, so map, list and totals
// always describe the same filters and news language. The counts of the last snapshot serve again while they still hold.
export function useSnapshot(query: Query, tree: AreaTree): Loaded<Snapshot> & { country: Counts | null } {
  const counted = useRef<{ key: string; of: string; at: number; country: Counts } | null>(null);
  const of = countsKey(query);
  const { within } = query;
  const inView = within ? (within.length ? 'some' : 'nothing') : 'all';
  const loaded = useLoad(`${inView} ${toParams(query)}`, async (signal, attempt) => {
    const place = placeFor(tree, query.area);
    const area = place.area?.id ?? place.special;
    const key = `${attempt} ${of}`;
    const last = counted.current;
    const kept = last?.key === key && Date.now() - last.at < COUNTS_HOLD ? last : null;
    const at = kept?.at ?? Date.now();
    const [country, page] = await Promise.all([
      kept?.country ?? fetchCounts({ ...query, area: null, within: null }, signal),
      inView === 'nothing' ? NOTHING : fetchArticles({ ...query, area }, null, signal),
    ]);
    counted.current = { key, of, at, country };
    return { query: { ...query, area }, place, country, page };
  });
  // A list that failed to load takes no counts away that are still right.
  const still = loaded.error && counted.current?.of === of ? counted.current.country : null;
  return { ...loaded, country: loaded.error ? still : (loaded.data?.country ?? null) };
}

/** The rest of a list, page by page, after the first page that came with the snapshot. */
export function useMore<T extends { page: ArticlePage }>(
  snapshot: T | null,
  load: (snapshot: T, cursor: string, signal: AbortSignal) => Promise<ArticlePage>,
) {
  const [more, setMore] = useState<{ of: T; page: ArticlePage } | null>(null);
  const [status, setStatus] = useState<{ of: T; error: Error | null } | null>(null);
  const controller = useRef<AbortController | null>(null);

  useEffect(() => () => controller.current?.abort(), [snapshot]);

  const extra = more && more.of === snapshot ? more.page : null;
  const items = snapshot ? [...snapshot.page.items, ...(extra?.items ?? [])] : [];
  const next = extra ? extra.next : (snapshot?.page.next ?? null);
  const mine = status && status.of === snapshot ? status : null;

  const loadMore = () => {
    if (!snapshot || !next || (mine && !mine.error)) return;
    controller.current?.abort();
    const request = (controller.current = new AbortController());
    setStatus({ of: snapshot, error: null });
    load(snapshot, next, request.signal).then(
      (page) => {
        if (request.signal.aborted) return;
        setMore({ of: snapshot, page: { ...page, items: [...(extra?.items ?? []), ...page.items] } });
        setStatus(null);
      },
      (error: unknown) => {
        if (request.signal.aborted) return;
        setStatus({ of: snapshot, error: asError(error) });
      },
    );
  };

  return { items, next, loadMore, loading: Boolean(mine && !mine.error), error: mine?.error ?? null };
}

export const moreArticles = (of: { query: Query }, cursor: string, signal: AbortSignal) =>
  fetchArticles(of.query, cursor, signal);

/** The time, brought up to date every minute, so that "3 minutes ago" stays true. */
export function useNow(): number {
  const [now, setNow] = useState(Date.now);
  useEffect(() => whileVisible(60_000, () => setNow(Date.now())), []);
  return now;
}

/**
 * How many Articles matching the snapshot's filters arrived after it was loaded, asked every two minutes
 * while the tab is visible. It only counts: nothing on screen changes until the list is loaded again.
 */
export function useNewArticles(snapshot: Snapshot | null): number {
  const [found, setFound] = useState<{ of: Snapshot; count: number } | null>(null);
  useEffect(() => {
    const mark = snapshot?.page.mark;
    if (!snapshot || !mark) return;
    const controller = new AbortController();
    const stop = whileVisible(120_000, () => {
      fetchNewCount(snapshot.query, mark, controller.signal).then(
        (count) => {
          if (!controller.signal.aborted) setFound({ of: snapshot, count });
        },
        () => {}, // the next check will ask again
      );
    });
    return () => {
      stop();
      controller.abort();
    };
  }, [snapshot]);
  return found && found.of === snapshot ? found.count : 0;
}

/** Tehsil outlines, asked for once they are first wanted, then kept. A failed request is tried again, each time after a longer wait. */
export function useTehsils(wanted: boolean): Tehsils | null {
  const [tehsils, setTehsils] = useState<Tehsils | null>(null);
  const missing = wanted && tehsils === null;
  useEffect(() => {
    if (!missing) return;
    const controller = new AbortController();
    let again = 0;
    let wait = 5000;
    const load = () =>
      loadTehsils(controller.signal).then(setTehsils, () => {
        if (controller.signal.aborted) return;
        again = window.setTimeout(load, wait);
        wait = Math.min(2 * wait, 600_000);
      });
    void load();
    return () => {
      controller.abort();
      window.clearTimeout(again);
    };
  }, [missing]);
  return tehsils;
}
