// The places that a reader keeps, and what was new at the last visits. All of it is in this browser only: the API is told
// the places to look for and the mark, never who asks.

import { useSyncExternalStore } from 'react';
import { canonical, leadsTo, type AreaTree } from '../areas.ts';

export const MOST = 8;
const KEY = 'naaas-places';
/** A visit goes on for this long after its last page, so that loading the page again doesn't empty the section. */
const VISIT = 30 * 60_000;

/** What the API had by then, and when that was. */
export interface Seen {
  mark: string;
  at: string;
}

interface Kept {
  places: string[];
  /** The last answer shown, and the one of the visit before, since which things are new. */
  seen: Seen | null;
  before: Seen | null;
}

const seenOf = (value: unknown): Seen | null => {
  const { mark, at } = (value ?? {}) as Partial<Seen>;
  return typeof mark === 'string' && typeof at === 'string' && !Number.isNaN(Date.parse(at)) ? { mark, at } : null;
};

/** Whatever is stored: a reader can change it, and so can another version of the page. */
export function parseKept(text: string | null): Kept {
  let value: Partial<Record<keyof Kept, unknown>> | null = null;
  try {
    value = JSON.parse(text ?? 'null');
  } catch {
    // As if there were nothing.
  }
  const places = Array.isArray(value?.places) ? value.places.filter((id): id is string => typeof id === 'string') : [];
  return { places: [...new Set(places)].slice(0, MOST), seen: seenOf(value?.seen), before: seenOf(value?.before) };
}

/** Null where the browser keeps nothing. */
function stored(): string | null {
  try {
    return localStorage.getItem(KEY) ?? '';
  } catch {
    return null;
  }
}

const listeners = new Set<() => void>();

/** Another tab may have written since this one read, so each change starts from what is there now. False if it can't be kept. */
function change(to: (kept: Kept) => Kept): boolean {
  try {
    localStorage.setItem(KEY, JSON.stringify(to(parseKept(stored()))));
  } catch {
    return false;
  }
  listeners.forEach((listener) => listener());
  return true;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  addEventListener('storage', listener); // another tab
  addEventListener('pageshow', listener); // back to a page that the browser had put aside
  return () => {
    listeners.delete(listener);
    removeEventListener('storage', listener);
    removeEventListener('pageshow', listener);
  };
}

/**
 * The places kept that still have a page, in the order they were added, or null where nothing can be kept. A tehsil that is
 * switched off stays stored until the next change, in case it comes back.
 */
export function useKept(tree: AreaTree): string[] | null {
  const text = useSyncExternalStore(subscribe, stored, stored);
  return text === null ? null : withPage(tree, parseKept(text).places);
}

/** The mark of what was on the page when the reader last saw it, or null before the first time. */
export const useSeen = (): string | null => parseKept(useSyncExternalStore(subscribe, stored, stored)).seen?.mark ?? null;

const withPage = (tree: AreaTree, places: string[]) => [
  ...new Set(places.map((id) => leadsTo(tree.elsewhere.retired, id) ?? id).filter((id) => tree.byId.has(id)).map((id) => canonical(tree, id))),
];

/** Whether the place is now as wanted: a ninth isn't kept. */
export function keep(tree: AreaTree, id: string, wanted: boolean): 'done' | 'full' | 'failed' {
  let full = false;
  const done = change((kept) => {
    const others = withPage(tree, kept.places).filter((other) => other !== id);
    full = wanted && others.length >= MOST;
    return { ...kept, places: wanted && !full ? [...others, id] : full ? kept.places : others };
  });
  return !done ? 'failed' : full ? 'full' : 'done';
}

/** The visit before the one that begins or goes on now, or null for a first visit. */
export function visitBefore(now: number): Seen | null {
  const { seen, before } = parseKept(stored());
  return seen && Math.abs(now - Date.parse(seen.at)) > VISIT ? seen : before;
}

/** Only once an answer is on the page and the tab is looked at: what nobody has seen is still new next time. */
export const saw = (seen: Seen, before: Seen | null) => void change((kept) => ({ ...kept, seen, before }));
