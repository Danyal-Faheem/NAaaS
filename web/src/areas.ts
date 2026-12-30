// Drill-down over the Admin areas of /api/meta.

import type { Area, Counts, Lang, Meta, Pending, Tally } from './api-types.ts';
import { format, nameOf, textOf, type Ui } from './i18n/text.ts';

/** Where the ids of areas that aren't listed lead. */
type Elsewhere = Pick<Meta, 'retired' | 'not_shown' | 'pending'>;

export interface AreaTree {
  byId: Map<string, Area>;
  children: Map<string | null, Area[]>;
  elsewhere: Elsewhere;
}

export function buildTree(areas: Area[], elsewhere: Elsewhere = {}): AreaTree {
  const byId = new Map(areas.map((a) => [a.id, a]));
  const children = new Map<string | null, Area[]>();
  for (const area of areas) {
    const list = children.get(area.parent);
    if (list) list.push(area);
    else children.set(area.parent, [area]);
  }
  return { byId, children, elsewhere };
}

export function childrenOf(tree: AreaTree, id: string | null): Area[] {
  return tree.children.get(id) ?? [];
}

// Nothing to drill into: no children, or only one that repeats the area's own name all the
// way down (Islamabad Capital Territory > Islamabad > Islamabad). A tehsil never repeats its district:
// the API has none that is all of it, and one alone means that the others aren't on offer.
export function isTerminal(tree: AreaTree, id: string): boolean {
  const children = childrenOf(tree, id);
  if (children.length === 0) return true;
  const [only] = children;
  const name = tree.byId.get(id)?.name ?? '';
  return children.length === 1 && only !== undefined && only.level < 4 && name.startsWith(only.name) && isTerminal(tree, only.id);
}

/** The area itself, or the higher area that stands for it when its level is skipped. */
export function canonical(tree: AreaTree, id: string): string {
  const parent = tree.byId.get(id)?.parent;
  if (!parent) return id;
  const above = canonical(tree, parent);
  return isTerminal(tree, above) ? above : id;
}

/** Whether readers get tehsils at all. The API lists one only where some news language shows it. */
export const hasTehsils = (tree: AreaTree) => [...tree.byId.values()].some((area) => area.level === 4);

/** Of the news languages asked for, those that show any of these tehsils. */
export const shownFrom = (tehsils: Area[], languages: Lang[]) =>
  languages.filter((lang) => tehsils.some((area) => area.shown?.[lang]));

export interface Place {
  /** The selected Admin area, or null for Pakistan or a special value. */
  area: Area | null;
  /** The selected special value (PAKISTAN_WIDE and so on), or null. */
  special: string | null;
}

/** Where one of these leads, if it is among them. */
export const leadsTo = (ids: Record<string, string> | undefined, id: string) => (ids && Object.hasOwn(ids, id) ? ids[id] : undefined);

/** The area itself, or the one that it leads to: in an old link, it may have been switched off or have left the map since,
 *  and a Pending area isn't on it yet. */
export function known(has: (id: string) => boolean, { retired, not_shown, pending }: Elsewhere, id: string): string | null {
  let at: string | undefined = id;
  while (at !== undefined && !has(at)) {
    const from: string = at;
    at = leadsTo(retired, from) ?? leadsTo(not_shown, from) ?? pending?.find((p) => p.id === from)?.leads_to;
  }
  return at ?? null;
}

export function placeFor(tree: AreaTree, id: string | null): Place {
  if (id === null) return { area: null, special: null };
  const near = known((other) => tree.byId.has(other), tree.elsewhere, id);
  if (near === null) return { area: null, special: id };
  return { area: tree.byId.get(canonical(tree, near)) as Area, special: null };
}

/** The Pending areas whose page is that of this area. */
export const pendingIn = (tree: AreaTree, id: string): Pending[] =>
  (tree.elsewhere.pending ?? []).filter((p) => placeFor(tree, p.id).area?.id === id);

export function lineage(tree: AreaTree, id: string | null): Area[] {
  const area = id ? tree.byId.get(id) : undefined;
  return area ? [...lineage(tree, area.parent), area] : [];
}

/** Whether an area is another one or lies in it. Only the parents say so: an id tells where its area was when it got it. */
export function isInside(tree: AreaTree, id: string, area: string): boolean {
  for (let at: string | null | undefined = id; at; at = tree.byId.get(at)?.parent) if (at === area) return true;
  return false;
}

/** An area with its level, for labels and titles; `AreaLabel` is the same for text on the page. */
export const areaLabel = (ui: Ui, area: Area) => format(textOf(ui).areaLabel[area.level], { name: nameOf(ui, area) });

export const NONE: Tally = { reports: 0, articles: 0, no_event: 0 };

/** Source-reports and Articles for what is selected, read from the same counts the map draws. */
export function selectedTally(place: Place, country: Counts): Tally {
  if (!place.area && !place.special) return country.total;
  const among = place.area ? country.areas : [...country.specials, ...country.left_out];
  return among.find((t) => t.id === (place.area?.id ?? place.special)) ?? NONE;
}
