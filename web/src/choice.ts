// What is ticked in a list of boxes, for the Event types and the Sources.

/**
 * All but some, or only some. A list starts with everything ticked, so leaving something out keeps "all but": a link to it
 * then stays short, and has what we add to the list later. "Only" begins when the reader ticks from nothing.
 */
export interface Choice {
  only: boolean;
  ids: string[];
}

export const ALL: Choice = { only: false, ids: [] };
export const NOTHING: Choice = { only: true, ids: [] };
/** Among the Event types: the Articles that report none. So every Article is under exactly one box. */
export const NO_EVENT = 'NO_EVENT';

export const only = (id: string): Choice => ({ only: true, ids: [id] });
export const has = (choice: Choice, id: string) => choice.ids.includes(id) === choice.only;
export const isAll = (choice: Choice) => !choice.only && !choice.ids.length;
export const isNothing = (choice: Choice) => choice.only && !choice.ids.length;
/** The one that is chosen; null where there are more, or none. */
export const theOne = (choice: Choice) => (choice.only && choice.ids.length === 1 ? choice.ids[0]! : null);

/** The choice after a press on a box, in a list that has these. */
export function toggled(choice: Choice, id: string, list: string[]): Choice {
  const ids = choice.ids.includes(id) ? choice.ids.filter((other) => other !== id) : [...choice.ids, id];
  const next = { ...choice, ids };
  if (list.every((one) => has(next, one))) return ALL;
  return list.some((one) => has(next, one)) ? next : NOTHING;
}

const NONE = 'none';

/** From an address or for one: `event` or `source` names only some, `not_event` or `not_source` what is left out. */
export function readChoice(params: URLSearchParams, name: string): Choice {
  const list = (key: string) => [...new Set(params.getAll(key).filter(Boolean))];
  const named = list(name);
  if (!named.length) return { only: false, ids: list(`not_${name}`) };
  return { only: true, ids: named.filter((id) => id !== NONE) };
}

export function writeChoice(params: URLSearchParams, name: string, choice: Choice): void {
  if (isNothing(choice)) params.append(name, NONE);
  for (const id of choice.ids) params.append(choice.only ? name : `not_${name}`, id);
}

/** Without what a list doesn't have. A choice of nothing else says nothing about that list, so it is all of it. */
export function within(choice: Choice, list: Set<string>): Choice {
  const ids = choice.ids.filter((id) => list.has(id));
  return ids.length || isNothing(choice) ? { ...choice, ids } : ALL;
}
