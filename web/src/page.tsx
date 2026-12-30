// What the map page and the place pages have in common: the address, the languages and the first data.

import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { ApiError, errorText, fetchMeta } from './api.ts';
import type { Meta } from './api-types.ts';
import { buildTree } from './areas.ts';
import { dayOf } from './dates.ts';
import { useText } from './i18n/Fill.tsx';
import { isLoaded, loadText, setPageLanguage, type Ui } from './i18n/text.ts';
import { here, newsFor, save, withNews, withUi, type Address } from './languages.ts';
import { useLoad, type Loaded } from './useData.ts';
import { parseSearch, toSearch, type News } from './url-state.ts';
import { whileVisible } from './visible.ts';

/** With fewer Articles than this in one language, a list offers all of them. */
export const FEW = 10;

/** The one-column layout, where the map, its totals and the list are reached by scrolling the page. */
export const stacked = () => matchMedia('(max-width: 899px)').matches;

export const reducedMotion = () => matchMedia('(prefers-reduced-motion: reduce)').matches;

export type Go = (next: Address, how?: 'pushState' | 'replaceState') => void;

function useAddress() {
  const [state, setState] = useState(here);
  useEffect(() => {
    const show = () => setState(here());
    const onPop = () => {
      const { ui } = here();
      if (isLoaded(ui)) show();
      else loadText(ui).then(show, () => location.reload()); // which says what failed, and offers to try again
    };
    addEventListener('popstate', onPop);
    return () => removeEventListener('popstate', onPop);
  }, []);
  // Only the query changes here. Another path is another page, which is opened by a link.
  const go: Go = (next, how = 'pushState') => {
    const same = toSearch(next) === toSearch(parseSearch(location.search));
    if (same && (how === 'pushState' || toSearch(next) === location.search)) return; // a shared view, for one, is no part of the state
    history[how](null, '', toSearch(next));
    setState(next);
  };
  return [state, go] as const;
}

export function usePage() {
  const [address, go] = useAddress();
  const { ui } = address;
  const loaded = useLoad('meta', fetchMeta);
  // A page that is up keeps what it has if loading it again fails.
  const last = useRef<Meta | null>(null);
  if (loaded.data) last.current = loaded.data;
  const meta: Loaded<Meta> = { ...loaded, data: last.current, error: last.current ? null : loaded.error };
  const tree = useMemo(() => (meta.data ? buildTree(meta.data.areas, meta.data) : null), [meta.data]);

  // The last days that one can choose, and the ranges that end with them, move with the day in Pakistan. Until something
  // is published on the new one, the last day is still the old, so it is asked for again.
  const loadedAt = useRef(0);
  useEffect(() => {
    loadedAt.current = Date.now();
  }, [loaded.data]);
  useEffect(
    () =>
      whileVisible(60_000, () => {
        const now = Date.now();
        const today = dayOf(now);
        const behind = (last.current?.last_day ?? today) < today;
        if (!last.current || (dayOf(loadedAt.current) === today && !(behind && now - loadedAt.current > 600_000))) return;
        loadedAt.current = now;
        meta.retry();
      }),
    [meta.retry],
  );

  useLayoutEffect(() => {
    setPageLanguage(ui);
  }, [ui]);
  // A copied address then opens in this language.
  useEffect(() => go(address, 'replaceState'), []);
  /** The language last asked for, and the address when its text arrives, which may have changed meanwhile. */
  const wanted = useRef(ui);
  const latest = useRef(address);
  latest.current = address;
  const switchTo = async (next: Ui) => {
    save('ui', next);
    wanted.current = next;
    try {
      await loadText(next);
    } catch {
      location.assign(toSearch(withUi(latest.current, next, last.current))); // the new page says what failed
      return;
    }
    if (wanted.current === next) go(withUi(latest.current, next, last.current));
  };
  return { address, go, switchTo, meta, tree };
}

/**
 * While a page is open, its area can be switched off, and the API then refuses to answer for it. So a refusal loads the
 * areas again, once, and the address goes to the nearest that is left. Says whether that is going on.
 */
export function useAreasAgain(error: Error | null, area: string | null, meta: Pick<Loaded<Meta>, 'loading' | 'retry'>): boolean {
  const refusal = area !== null && error instanceof ApiError && error.kind === 'refused' ? error : null;
  const [answered, setAnswered] = useState<Error | null>(null);
  useLayoutEffect(() => {
    if (!refusal) return;
    meta.retry();
    setAnswered(refusal);
  }, [refusal]);
  return refusal !== null && (answered !== refusal || meta.loading);
}

/** The news language shown, and how to choose another. */
export function useNews(state: Address, meta: Meta, go: Go) {
  const { ui } = state;
  const news = newsFor(state, meta);
  const usual = newsFor({ ...state, lang: null }, meta);
  /** The portal language that the news language was last chosen in. */
  const [chosenIn, setChosenIn] = useState(ui);
  /** once: for what is on the page now, and not for the next visits. */
  const pick = (choice: News, once = false) => {
    const next = withNews(state, choice, meta);
    if (!once) save('news', next.lang);
    setChosenIn(ui);
    go(next);
  };
  return { news, usual, pick, kept: Boolean(state.lang) && ui !== chosenIn && news !== usual };
}

export function Problem({ error, onRetry, onClear }: { error: Error; onRetry: () => void; onClear?: () => void }) {
  const { ui, t } = useText();
  return (
    <div className="problem" role="alert">
      <p>{errorText(ui, error)}</p>
      <div className="problem-actions">
        <button type="button" className="button" onClick={onRetry}>
          {t.tryAgain}
        </button>
        {onClear && (
          <button type="button" className="button" onClick={onClear}>
            {t.clearFilters}
          </button>
        )}
      </div>
    </div>
  );
}

interface Failed {
  error: Error;
  retry: () => void;
}

/**
 * A failure that leaves no page at all, for `Waiting`. Once "Try again" has led to a page, its heading gets the focus,
 * which would otherwise be lost with the button.
 */
export function useFailed(failed: Failed | null, ready: boolean): Failed | null {
  const pressed = useRef(false);
  useEffect(() => {
    if (!ready || !pressed.current) return;
    pressed.current = false;
    if (document.activeElement === document.body) document.querySelector('h1')?.focus();
  }, [ready]);
  return (
    failed && {
      error: failed.error,
      retry: () => {
        pressed.current = true;
        failed.retry();
      },
    }
  );
}

/** Before the first data, or in its place when that failed. */
export function Waiting({ failed, text }: {
  failed: Failed | null;
  /** What is loading, if not the map. */
  text?: string;
}) {
  const { t } = useText();
  useEffect(() => {
    document.title = t.pageTitle;
  }, [t]);
  return (
    <main className="waiting">
      {failed ? <Problem error={failed.error} onRetry={failed.retry} /> : <p role="status">{text ?? t.loading}</p>}
    </main>
  );
}
