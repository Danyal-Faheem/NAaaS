import type { Geometry } from 'geojson';
import { describe, expect, it } from 'vitest';
import { interiorPoint, polygonsOf, signedDistance } from '../src/geometry.ts';
import { features } from './fixtures.ts';

const isInside = (geometry: Geometry, [x, y]: [number, number]) =>
  polygonsOf(geometry).some((polygon) => signedDistance(x, y, polygon) > 0);

describe('interior point', () => {
  it('stays inside a U shape, where the middle of the bounding box does not', () => {
    const u: Geometry = {
      type: 'Polygon',
      coordinates: [[[0, 0], [10, 0], [10, 10], [8, 10], [8, 2], [2, 2], [2, 10], [0, 10], [0, 0]]],
    };
    expect(isInside(u, [5, 5])).toBe(false);
    expect(isInside(u, interiorPoint(u))).toBe(true);
  });

  it('avoids holes', () => {
    const ring: Geometry = {
      type: 'Polygon',
      coordinates: [
        [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]],
        [[2, 2], [8, 2], [8, 8], [2, 8], [2, 2]],
      ],
    };
    expect(isInside(ring, interiorPoint(ring))).toBe(true);
  });

  it('uses the largest part of a multipolygon', () => {
    const two: Geometry = {
      type: 'MultiPolygon',
      coordinates: [
        [[[0, 0], [1, 0], [1, 1], [0, 0]]],
        [[[5, 5], [9, 5], [9, 9], [5, 9], [5, 5]]],
      ],
    };
    const [x] = interiorPoint(two);
    expect(x).toBeGreaterThan(5);
  });

  it('is inside every province, division and district', () => {
    for (const level of ['provinces', 'divisions', 'districts']) {
      for (const feature of features(level)) {
        expect(isInside(feature.geometry, interiorPoint(feature.geometry)), feature.properties.id).toBe(true);
      }
    }
  });
});
