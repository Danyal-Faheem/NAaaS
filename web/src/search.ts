// Finding an Admin area by its English name, or its name in any other language of the portal.

import type { Area, Pending } from './api-types.ts';
import { canonical, placeFor, type AreaTree } from './areas.ts';

// One letter for those that the languages and their keyboards write differently, the Urdu one. Fathatan and the other
// diacritics are gone by the time these are replaced.
const SAME_LETTER: [RegExp, string][] = [
  [/[\u064a\u0649\u06d0\u06cd\u06ce\u0754\u06d2]/g, '\u06cc'], // yeh: ي ى ې ۍ ێ ݔ ے
  [/[\u0643\u06aa]/g, '\u06a9'], // kaf: ك ڪ
  [/\u06ab/g, '\u06af'], // gaf: ګ
  [/[\u0647\u06be\u06c3\u0629\u06d5]/g, '\u06c1'], // heh: ه ھ ۃ ة ە
  [/[\u06c6\u06cf]/g, '\u0648'], // waw: ۆ ۏ
  [/[\u06ba\u06bb\u06bc\u0768]/g, '\u0646'], // noon: ں ڻ ڼ ݨ
  [/[\u067c\u067d]/g, '\u0679'], // the hard t: ټ ٽ
  [/[\u0689\u068a]/g, '\u0688'], // the hard d: ډ ڊ
  [/[\u0693\u0699]/g, '\u0691'], // the hard r: ړ ڙ
];

/** Other names in common use, by the name the area list has. */
const ALIASES: Record<string, string[]> = {
  Balochistan: ['Baluchistan'],
  'Khyber Pakhtunkhwa': ['KPK', 'کے پی کے'], // KP is the start of it
  'Azad Jammu and Kashmir': ['AJK'],
  'Gilgit-Baltistan': ['GB'],
  'Islamabad Capital Territory': ['ICT', 'Isb'],
  'Dera Ghazi Khan': ['DG Khan'],
  'Dera Ismail Khan': ['DI Khan'],
  'D. I. Khan': ['Dera Ismail Khan'],
  'Killa Abdullah': ['Qila Abdullah'],
  'Killa Saifullah': ['Qila Saifullah'],
  Rawalpindi: ['Pindi', 'پنڈی'],
  'Shaheed Benazirabad': ['Nawabshah', 'نواب شاہ'],
  'Shaheed Benazir Abad': ['Nawabshah', 'نواب شاہ'],
};

/** A name or query as compared: no case, accents, diacritics, joiners or punctuation, one form per letter. */
export function fold(text: string): string {
  // Decompose first: it splits letters carrying a hamza into the plain (Arabic) letter and a mark.
  let out = text.normalize('NFKD').replace(/[\p{M}\p{Cf}\u0640]/gu, '');
  for (const [from, to] of SAME_LETTER) out = out.replace(from, to);
  return out
    .toLowerCase()
    .replace(/['\u2018\u2019.]/g, '')
    .replace(/[\p{P}\p{S}\s]+/gu, ' ')
    .trim();
}

export const MOST_WORDS = 6;

/** The words of a search in the headlines, near enough to how the API counts them. */
export const wordsOf = (text: string): string[] =>
  text
    .normalize('NFKD')
    .toLowerCase()
    .replace(/[\p{M}\p{Cf}\u0640'\u2018\u2019]/gu, '')
    .replace(/([a-z])-([0-9])/g, '$1$2')
    .match(/[\p{L}\p{N}]+/gu) ?? [];

/** Whether the API takes it as a search. */
export function isSearch(text: string): boolean {
  const words = wordsOf(text);
  return text.length <= 100 && words.length <= MOST_WORDS && words.join('').length > 1;
}

export interface Suggestion {
  area: Area;
  /** What the area is part of, which with its level tells areas of one name apart. */
  parent: Area | null;
  /** For a Pending area, the one that its news counts in, whose page is its own as well. */
  countedIn?: Area;
}

interface Entry extends Suggestion {
  names: string[];
}

const namesOf = ({ name, names, also = [] }: Pick<Area, 'name' | 'names'> & Partial<Pick<Pending, 'also'>>) =>
  [...new Set([name, ...Object.values(names ?? {}), ...(ALIASES[name] ?? []), ...also].map(fold))].filter(Boolean);

export function searchIndex(tree: AreaTree): Entry[] {
  const pending = (tree.elsewhere.pending ?? []).map((area) => ({ area, countedIn: placeFor(tree, area.id).area }));
  // The new district of a tehsil that is listed itself: both are one place, which appears once.
  const same = (area: Area) => pending.filter(({ countedIn }) => area.level === 4 && countedIn?.id === area.id);
  const listed: Entry[] = [...tree.byId.values()]
    .filter((area) => canonical(tree, area.id) === area.id) // an area that stands for another level appears once
    .map((area) => {
      const parent = area.parent ? tree.byId.get(area.parent) : undefined;
      return {
        area,
        parent: parent ?? null,
        names: [area, ...same(area).map((other) => other.area)].flatMap(namesOf),
      };
    });
  for (const { area, countedIn } of pending) {
    if (countedIn && countedIn.level < 4) listed.push({ area: { ...area, parent: null }, parent: null, countedIn, names: namesOf(area) });
  }
  return listed;
}

// Lower is better: the whole name, the start of it, the start of a later word, the starts of words in any order
// ("Lower Dir" for Dir Lower), and last without regard to spaces, since Urdu compounds are written both joined and apart.
// Nothing matches inside a word: who types "war" doesn't mean Peshawar.
function rank(name: string, query: string): number {
  if (name === query) return -1;
  if (name.startsWith(query)) return 0;
  if (name.includes(` ${query}`)) return 1;
  if (query.split(' ').every((word) => ` ${name}`.includes(` ${word}`))) return 2;
  const joined = query.replaceAll(' ', '');
  return name.split(' ').some((_, i, words) => words.slice(i).join('').startsWith(joined)) ? 3 : Infinity;
}

export function findAreas(index: Entry[], typed: string): Suggestion[] {
  const query = fold(typed);
  if (!query) return [];
  const found = index
    .map((entry) => ({ entry, rank: Math.min(...entry.names.map((name) => rank(name, query))) }))
    .filter((match) => match.rank < Infinity)
    .sort(
      (a, b) =>
        a.rank - b.rank ||
        Number(Boolean(a.entry.countedIn)) - Number(Boolean(b.entry.countedIn)) || // who types "Gujrat" means the city
        a.entry.area.level - b.entry.area.level ||
        a.entry.area.name.localeCompare(b.entry.area.name),
    )
    .map(({ entry }) => entry);
  // Most divisions have a district of their name. It comes directly before the division: who types "Multan" means the city.
  for (const district of found.filter(({ area }) => area.level === 3)) {
    const division = found.find(({ area }) => area.id === district.area.parent);
    if (!division?.names.some((name) => district.names.includes(name))) continue;
    const at = Math.min(found.indexOf(district), found.indexOf(division));
    found.splice(at, 0, ...[district, division].map((entry) => found.splice(found.indexOf(entry), 1)[0]!));
  }
  return found.map(({ area, parent, countedIn }) => ({ area, parent, countedIn }));
}
