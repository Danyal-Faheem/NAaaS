// Which level of Admin area the map draws: the more ground is on screen, the higher the level.

import { areaLabel, canonical, childrenOf, isTerminal, shownFrom, type AreaTree } from '../areas.ts';
import type { Area, Lang, Part } from '../api-types.ts';
import { format, ownName, textOf, type Ui } from '../i18n/text.ts';
import { languageNames } from '../languages.ts';
import type { Size } from './layout.ts';

/** 1 provinces, 2 divisions, 3 districts, 4 districts with their tehsils' borders. */
export type Detail = 1 | 2 | 3 | 4;

/** The finest level with circles. A tehsil's number has a ring (`ringsIn`). */
export const COUNTED = 3;

/** Square kilometres on screen below which divisions, districts and tehsils appear. */
const BELOW: [Detail, number][] = [
  [2, 2_400_000],
  [3, 300_000],
  [4, 45_000],
];
/** How far past a limit the map must go to change level, so that it doesn't flicker there. */
const SLACK = 0.08;
/** Typical width of an area at each level, in kilometres. */
const WIDTH: Record<Detail, number> = { 1: 355, 2: 152, 3: 73, 4: 73 };

/** Kilometres per pixel, for the 512-pixel tiles MapLibre counts zoom by. */
export const kmPerPixel = (zoom: number, latitude: number) =>
  (40075.017 * Math.cos((latitude * Math.PI) / 180)) / (512 * 2 ** zoom);

export function detailFor(size: Size, scale: number, before: Detail | null): Detail {
  const ground = size.width * size.height * scale * scale;
  let detail: Detail = 1;
  for (const [finer, limit] of BELOW) {
    const slack = before === null ? 1 : before >= finer ? 1 + SLACK : 1 - SLACK;
    if (ground < limit * slack) detail = finer;
  }
  return detail;
}

/** The largest circle that leaves neighbours of an ordinary width visible. */
export function maxRadiusFor(size: Size, scale: number, detail: Detail): number {
  const byMap = Math.max(16, Math.min(34, Math.min(size.width, size.height) * 0.06));
  return Math.max(12, Math.min(byMap, (WIDTH[detail] / scale) * 0.34));
}

/**
 * The areas counted at a level. One whose lower levels only repeat it (Islamabad) stands for itself at each of them,
 * or its Articles, which name no district, would vanish from the map.
 */
export function areasAt(tree: AreaTree, detail: Detail): Area[] {
  const level = Math.min(detail, COUNTED);
  return [...tree.byId.values()].filter(
    (area) => canonical(tree, area.id) === area.id && (area.level === level || (area.level < level && isTerminal(tree, area.id))),
  );
}

/** The level that shows an area's parts. */
export const detailInside = (tree: AreaTree, area: Area): Detail =>
  (childrenOf(tree, area.id).length && !isTerminal(tree, area.id) ? area.level + 1 : 4) as Detail;

/**
 * The name on the map. Lahore is a division, a district and two tehsils: with tehsil names on the map, it says which
 * one a count is for. Islamabad goes by the name of its only district, and Azad Kashmir by its letters in English:
 * their full names are too long for a phone's map.
 */
export function nameAt(ui: Ui, tree: AreaTree, area: Area, detail: Detail): string {
  if (detail === 4 && area.level === COUNTED) return areaLabel(ui, area);
  if (ui === 'en' && area.id === 'XJK.002') return 'AJK';
  const short = isTerminal(tree, area.id) ? childrenOf(tree, area.id)[0] : undefined;
  return (short && ownName(ui, short)) ?? ownName(ui, area) ?? area.name;
}

/** What a place on the map stands for when it is chosen: a tehsil without Articles, or not on offer, for its district. */
export function targetAt(tree: AreaTree, tallies: Map<string, Part> | null, id: string, district?: string | null): string {
  const hasNone = (tree.byId.get(id)?.level ?? 4) > COUNTED && !tallies?.get(id)?.articles;
  return canonical(tree, hasNone && district ? district : id);
}

/**
 * The line under the map once these tehsils are in view, for news in these languages; null where none of it is placed
 * in tehsils.
 */
export function tehsilLine(ui: Ui, tehsils: Area[], languages: Lang[]): string | null {
  const t = textOf(ui).map.tehsils;
  const from = shownFrom(tehsils, languages);
  if (!from.length) return null;
  return from.length < languages.length ? format(t.some, { language: languageNames(ui, from) }) : t.all;
}
