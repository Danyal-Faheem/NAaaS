// Real shapes and made-up counts: every district's own view with tehsils on, and what the map says of them.
import { describe, expect, it } from 'vitest';
import type { Area, Counts, Meta } from '../src/api-types.ts';
import { buildTree } from '../src/areas.ts';
import { ALL, only } from '../src/choice.ts';
import { contains, polygonsOf } from '../src/geometry.ts';
import { UIS } from '../src/i18n/text.ts';
import { writtenIn } from '../src/languages.ts';
import { targetAt, tehsilLine } from '../src/map/detail.ts';
import { apiWith } from './fixtures.ts';
import { shapes, viewOf } from './view.ts';

const api = apiWith({ tehsils: ['en', 'ur'] });
const meta = api('/api/meta').body as Meta;
const counts = api('/api/counts').body as Counts;
const tree = buildTree(meta.areas);
const tallies = new Map(counts.areas.map((a) => [a.id, a]));
const districts = meta.areas.filter((a) => a.level === 3);
const TAXILA = 'PAK.004.007.004.005';
const PINDI = 'PAK.004.007.004';

describe('the rings of tehsils', () => {
  const sizes = [[1284, 770], [804, 497], [390, 410]] as const;

  it.each(sizes)('are clear of everything in all district views at %ix%i', (width, height) => {
    expect(districts).toHaveLength(163);
    let wanted = 0;
    let drawn = 0;
    for (const district of districts) {
      const { camera, circles, rings, names, forbidden } = viewOf(district.id, { width, height }, tallies, 0, tree);
      const signs = [...circles.filter((c) => c.radius), ...rings];
      for (const ring of rings) {
        expect(tallies.get(ring.area.id)!.reports, ring.area.name).toBeGreaterThan(0);
        for (const other of signs) {
          if (other === ring) continue;
          expect(Math.hypot(other.x - ring.x, other.y - ring.y), `${ring.area.name} in ${district.name}`).toBeGreaterThan(
            other.radius + ring.radius,
          );
        }
        const own = polygonsOf(shapes.get(ring.area.id)!.geometry).map((p) => p.map((r) => r.map(camera.project)));
        expect(own.some((polygon) => contains(ring.x, ring.y, polygon)), ring.area.name).toBe(true);
        expect(forbidden({ x: ring.x - 4, y: ring.y - 4, width: 8, height: 8 }), ring.area.name).toBe(false);
      }
      for (const label of names.values()) expect(forbidden(label), label.text.name).toBe(false);
      const parts = meta.areas.filter((a) => a.parent === district.id && tallies.get(a.id)?.reports);
      wanted += parts.length;
      drawn += parts.filter((a) => rings.some((r) => r.area.id === a.id)).length;
    }
    expect(drawn / wanted).toBeGreaterThan(0.97);
  });

  it('come only at the level of tehsils', () => {
    expect(viewOf('PAK.004.007', { width: 804, height: 497 }, tallies, 0, tree).rings).toEqual([]);
  });
});

describe('choosing a place on the map', () => {
  const id = (area: string, some = tallies) => targetAt(tree, some, area, PINDI);

  it('chooses a tehsil with Articles, and the district of any other', () => {
    expect(tallies.get(TAXILA)!.articles).toBeGreaterThan(0);
    expect(id(TAXILA)).toBe(TAXILA);
    expect(id(TAXILA, new Map())).toBe(PINDI);
    expect(id('PAK.004.007.004.999')).toBe(PINDI);
    expect(targetAt(tree, tallies, 'PAK.004.007')).toBe('PAK.004.007');
    expect(targetAt(tree, null, 'PAK.002.001.001.001', 'PAK.002.001.001')).toBe('PAK.002');
  });
});

describe('the line under the map', () => {
  const some = (shown: Area['shown']) => [{ ...tree.byId.get(TAXILA)!, shown }];

  it('says which news is placed in tehsils, and leaves how sure that is to About', () => {
    const line = (shown: Area['shown']) => tehsilLine('en', some(shown), ['en', 'ur']);
    expect(line({})).toBeNull();
    expect(line({ en: ['all', true], ur: ['all', true] })).toBe('Showing districts and tehsils');
    expect(line({ en: ['all', true], ur: ['surest', false] })).toBe('Showing districts and tehsils');
    expect(line({ ur: ['all', true] })).toBe('Showing districts, and tehsils from Urdu news only');
    expect(line({ ur: ['surest', false] })).toBe('Showing districts, and tehsils from Urdu news only');
    expect(tehsilLine('en', some({ ur: ['surest', false] }), ['ur'])).toBe('Showing districts and tehsils');
  });

  it.each(UIS)('has its two forms in the %s portal', (ui) => {
    const forms: Area['shown'][] = [
      { en: ['all', true], ur: ['all', true] },
      { ur: ['surest', false] },
    ];
    const lines = forms.map((shown) => tehsilLine(ui, some(shown), ['en', 'ur'])!);
    expect(new Set(lines).size).toBe(2);
    for (const line of lines) expect(line).not.toMatch(/[{}]|undefined/);
  });

  it('goes by the languages of the news asked for', () => {
    const urdu = meta.sources.find((s) => s.lang === 'ur')!.id;
    expect(writtenIn(meta, { lang: null, sources: ALL }).sort()).toEqual(['en', 'ps', 'ur']); // Sindhi is only listed
    expect(writtenIn(meta, { lang: 'ur', sources: ALL })).toEqual(['ur']);
    expect(writtenIn(meta, { lang: null, sources: only(urdu) })).toEqual(['ur']);
    expect(writtenIn(meta, { lang: 'en', sources: only(urdu) })).toEqual([]);
  });
});
