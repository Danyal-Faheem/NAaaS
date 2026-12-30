// The addresses of the place pages: /place/pakistan and /place/<area id>, with the filters of the map page.

import type { MouseEvent } from 'react';
import type { Area } from '../api-types.ts';
import { canonical, known, placeFor, type AreaTree } from '../areas.ts';
import { ALL, isAll, NO_EVENT } from '../choice.ts';
import { toSearch, type ViewState } from '../url-state.ts';

const COUNTRY = 'pakistan';

/** What the path names, whether or not there is such a place; null on every other page. */
export function placeIn(path: string): string | null {
  const found = /^\/place(?:\/(.*?))?\/?$/.exec(path);
  if (!found) return null;
  try {
    return decodeURIComponent(found[1] ?? '');
  } catch {
    return ''; // a broken escape
  }
}

/** The area whose page that is, null for Pakistan's page, or undefined where there is none. */
export function pageOf(tree: AreaTree, name: string): Area | null | undefined {
  if (name === COUNTRY) return null;
  const near = known((id) => tree.byId.has(id), tree.elsewhere, name);
  return near === null ? undefined : tree.byId.get(canonical(tree, near));
}

export const placePath = (area: string | null) => `/place/${encodeURIComponent(area ?? COUNTRY)}`;

/** Links carry the filters and both languages. */
export const placeHref = (state: ViewState, area: string | null) =>
  placePath(area) + toSearch({ ...state, area: null });

export const mapHref = (state: ViewState, area: string | null) => `/${toSearch({ ...state, area, level: null })}`;

/** Pakistan's page with "Your places", which isn't there beside a choice that it doesn't follow. The days stay. */
export const yoursHref = (state: ViewState) =>
  placeHref(canStandOut(state) ? state : { ...state, events: ALL, sources: ALL, q: null, subject: null }, null);

/** The page of an area or Pakistan. A special value has none, so it is chosen on the map. */
export function hrefOf(tree: AreaTree, state: ViewState, id: string | null): string {
  const { area, special } = placeFor(tree, id);
  return special ? mapHref(state, special) : placeHref(state, area?.id ?? null);
}

/** For a link to another state of the page it is on: a plain press changes the page, any other opens a tab or window. */
export const inPage = (change: () => void) => (event: MouseEvent) => {
  if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
  event.preventDefault();
  change();
};

/** Whether what the reader asked for can have "What stands out": it counts all Sources, every Event type and every headline. */
export const canStandOut = ({ events, sources, q, subject }: ViewState) =>
  !events.only && events.ids.every((id) => id === NO_EVENT) && isAll(sources) && !q && !subject;
