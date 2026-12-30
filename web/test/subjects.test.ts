import { describe, expect, it } from 'vitest';
import { textOf } from '../src/i18n/text.ts';
import { findSubjects } from '../src/subjects.ts';
import { subjectsOf } from '../src/url-state.ts';
import { meta } from './fixtures.ts';

const all = subjectsOf(meta).map(({ id }) => id);
const found = (typed: string, ui: 'en' | 'ur' | 'sd' = 'en') => {
  const { named, related } = findSubjects(all, textOf(ui).subjects, typed);
  return [...named, ...related];
};

describe('a Subject is found', () => {
  it.each([
    ['closed roads', 'roads'],
    ['Motorway', 'roads'],
    ['school holidays', 'schools'],
    ['loadshedding', 'power_gas'],
    ['load-shedding', 'power_gas'],
    ['petrol', 'prices'],
    ['the price of flour', 'prices'],
    ['quake', 'earthquakes'],
    ['سڑک بند', 'roads'],
    ['زلزلہ', 'earthquakes'],
    ['لوڈشیڈنگ', 'power_gas'],
  ])('by its name or another word for it, in every portal: %s', (typed, id) => {
    for (const ui of ['en', 'ur', 'sd'] as const) expect(found(typed, ui), ui).toEqual([id]);
  });

  it('by its name in the language of the portal', () => {
    for (const ui of ['ur', 'sd'] as const) for (const id of all) expect(found(textOf(ui).subjects[id]!, ui), id).toContain(id);
  });

  it('not by a single letter, a word that only joins others, or a word that it lacks', () => {
    for (const typed of ['', 's', 'and', 'اور', 'fog in lahore', 'war']) expect(found(typed), typed).toEqual([]);
  });

  it('and is told apart by whether its name has the words', () => {
    const names = textOf('en').subjects;
    expect(findSubjects(all, names, 'closed roads')).toEqual({ named: ['roads'], related: [] });
    for (const typed of ['sugar', 'university', 'یونیورسٹی']) expect(findSubjects(all, names, typed), typed).toMatchObject({ named: [], related: [expect.any(String)] });
  });

  it('only among those on offer', () => {
    expect(findSubjects(['polio'], textOf('en').subjects, 'closed roads')).toEqual({ named: [], related: [] });
  });
});
