import { describe, expect, it } from 'vitest';
import { buildTree } from '../src/areas.ts';
import { hrefOf, mapHref, pageOf, placeHref, placeIn } from '../src/place/address.ts';
import { EMPTY_STATE, parseSearch } from '../src/url-state.ts';
import { meta } from './fixtures.ts';

const tree = buildTree(meta.areas);
const at = (path: string) => pageOf(tree, placeIn(path)!);
const search = '?ui=ur&from=2026-12-20&to=2026-12-28&event=crime&event=health&source=dawn&lang=all';
const state = parseSearch(search);

describe('the address of a place page', () => {
  it('names an area or Pakistan', () => {
    expect(at('/place/PAK.004')!.name).toBe('Punjab');
    expect(at('/place/PAK.004.005.002/')!.name).toBe('Lahore');
    expect(at('/place/pakistan')).toBeNull();
  });

  it('is not that of the map', () => {
    for (const path of ['/', '/index.html', '/places', '/geo/place/PAK.004']) expect(placeIn(path), path).toBeNull();
  });

  it('can name no place there is, nor one of the special values', () => {
    const paths = ['/place', '/place/', '/place/PAK.999', '/place/PAK.004/x', '/place/%E0%A4%A', '/place/UNPLACED', '/place/__proto__'];
    for (const path of paths) expect(at(path), path).toBeUndefined();
  });

  it('is one for all levels of Islamabad', () => {
    for (const id of ['PAK.002', 'PAK.002.001', 'PAK.002.001.001']) {
      expect(at(`/place/${id}`)!.id).toBe('PAK.002');
      expect(hrefOf(tree, EMPTY_STATE, id)).toBe('/place/PAK.002');
    }
  });

  it('carries the filters and both languages, there and back', () => {
    expect(placeHref({ ...state, area: 'PAK.004' }, 'PAK.004')).toBe(`/place/PAK.004${search}`);
    expect(placeHref(state, null)).toBe(`/place/pakistan${search}`);
    expect(mapHref(state, 'PAK.004')).toBe(`/${search}&area=PAK.004`);
    expect(mapHref(EMPTY_STATE, null)).toBe('/');
  });

  it('is reached from every place but the special values, which are on the map', () => {
    expect(hrefOf(tree, state, 'PAK.004.005')).toBe(`/place/PAK.004.005${search}`);
    expect(hrefOf(tree, state, null)).toBe(`/place/pakistan${search}`);
    expect(hrefOf(tree, state, 'UNPLACED')).toBe(`/${search}&area=UNPLACED`);
  });
});
