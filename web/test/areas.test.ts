import { describe, expect, it } from 'vitest';
import {
  buildTree,
  canonical,
  childrenOf,
  isTerminal,
  lineage,
  placeFor,
  selectedTally,
} from '../src/areas.ts';
import { counts, meta } from './fixtures.ts';

const tree = buildTree(meta.areas);
const ICT = 'PAK.002';
const PUNJAB = 'PAK.004';
const LAHORE_DIVISION = 'PAK.004.005';
const LAHORE = 'PAK.004.005.002';

describe('choosing an area', () => {
  it('treats a special value as the country view', () => {
    expect(placeFor(tree, 'UNPLACED')).toEqual({ area: null, special: 'UNPLACED' });
  });

  it('skips the Islamabad levels that repeat one name', () => {
    expect(childrenOf(tree, ICT)).toHaveLength(1);
    expect(isTerminal(tree, ICT)).toBe(true);
    for (const deeper of ['PAK.002.001', 'PAK.002.001.001']) {
      expect(canonical(tree, deeper)).toBe(ICT);
      expect(placeFor(tree, deeper).area?.id).toBe(ICT);
    }
  });

  it('skips nothing else', () => {
    const skipped = meta.areas.filter((a) => canonical(tree, a.id) !== a.id).map((a) => a.id);
    expect(skipped.sort()).toEqual(['PAK.002.001', 'PAK.002.001.001']);
  });

  it("doesn't skip a tehsil, even the only one on offer that starts like its district", () => {
    const area = (id: string, level: 1 | 2 | 3 | 4, name: string) => ({ id, level, name, parent: id.includes('.') ? id.slice(0, -2) : null });
    const few = buildTree([area('P', 1, 'Punjab'), area('P.1', 2, 'Multan'), area('P.1.1', 3, 'Multan City'), area('P.1.1.1', 4, 'Multan')]);
    expect(isTerminal(few, 'P.1.1')).toBe(false);
    expect(placeFor(few, 'P.1.1.1').area?.id).toBe('P.1.1.1');
  });

  it('builds the breadcrumb from the top down', () => {
    expect(lineage(tree, LAHORE).map((a) => a.name)).toEqual(['Punjab', 'Lahore', 'Lahore']);
    expect(lineage(tree, ICT).map((a) => a.name)).toEqual(['Islamabad Capital Territory']);
    expect(lineage(tree, null)).toEqual([]);
  });
});

describe('the id in an old link', () => {
  const [TEHSIL, HIDDEN] = ['PAK.004.005.002.001', 'PAK.004.005.002.002'];
  const later = buildTree(meta.areas.filter((a) => a.level < 4), { retired: { gone: HIDDEN }, not_shown: { [HIDDEN]: 'PAK.005.003.001', [TEHSIL]: LAHORE } });

  it('leads where the API says, whatever the id looks like', () => {
    expect(placeFor(later, TEHSIL).area?.id).toBe(LAHORE);
    expect(placeFor(later, HIDDEN).area?.id).toBe('PAK.005.003.001');
    expect(placeFor(later, 'gone').area?.id).toBe('PAK.005.003.001');
  });

  it('leads nowhere when nobody ever had it', () => {
    for (const id of ['PAK.004.999', '__proto__', 'constructor', '']) expect(placeFor(later, id).area, id).toBeNull();
  });
});

describe('the total for a selection', () => {
  const totalFor = (id: string | null) => {
    return selectedTally(placeFor(tree, id), counts()).articles;
  };

  it('equals the number of Articles the list reports, at every kind of place', () => {
    for (const id of [null, ICT, PUNJAB, LAHORE_DIVISION, LAHORE, 'UNPLACED', 'PAKISTAN_WIDE']) {
      const inside = counts(id ? `?area=${id}` : '').total.articles;
      expect(totalFor(id), String(id)).toBe(inside);
    }
  });

  it('leaves foreign news out of the country total and still counts it when chosen', () => {
    const country = counts('?exclude_outside_pakistan=true');
    const outside = placeFor(tree, 'OUTSIDE_PAKISTAN');
    const chosen = counts('?area=OUTSIDE_PAKISTAN').total;
    expect(chosen.articles).toBeGreaterThan(0);
    expect(selectedTally(outside, country)).toMatchObject(chosen);
    expect(selectedTally(placeFor(tree, null), country).articles).toBe(counts().total.articles - chosen.articles);
  });

  it('matches the circle that was clicked', () => {
    const clicked = counts().parts.find((p) => p.id === ICT)!;
    expect(totalFor(ICT)).toBe(clicked.articles);
  });
});
