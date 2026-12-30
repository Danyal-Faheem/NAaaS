import { describe, expect, it } from 'vitest';
import { circleBox, circleTouches, leaderEnd, overlaps, placeLabels, radiusFor, type Box } from '../src/map/layout.ts';

const view = { width: 400, height: 300 };

describe('circle scaling', () => {
  it('makes area proportional to the value', () => {
    const area = (value: number) => Math.PI * radiusFor(value, 400, 30) ** 2;
    expect(area(400)).toBeCloseTo(Math.PI * 900);
    expect(area(100)).toBeCloseTo(area(400) / 4);
    expect(area(10)).toBeCloseTo(area(400) / 40);
  });

  it('draws no circle for nothing', () => {
    expect(radiusFor(0, 400, 30)).toBe(0);
    expect(radiusFor(0, 0, 30)).toBe(0);
  });
});

describe('covered counts', () => {
  const text = { x: 90, y: 95, width: 20, height: 10 };

  it('sees a neighbouring circle that reaches into the text', () => {
    expect(circleTouches({ x: 118, y: 110, radius: 14 }, text)).toBe(true);
  });

  it('ignores one that only reaches the corner of its own bounding box', () => {
    expect(circleTouches({ x: 120, y: 115, radius: 14 }, text)).toBe(false);
  });
});

describe('placement', () => {
  it('keeps labels off circles and each other', () => {
    const taken: Box[] = [circleBox(100, 100, 20), circleBox(146, 100, 20)];
    const request = { x: 100, y: 100, radius: 20, sizes: [{ width: 60, height: 16 }] };
    const placed = placeLabels([request, request, request, request, request], taken, view);
    const boxes = placed.filter((label) => label !== null);
    expect(boxes.length).toBeGreaterThan(1);
    expect(placed[0]?.leader).toBe(false);
    for (const [i, a] of boxes.entries()) {
      for (const b of boxes.slice(i + 1)) expect(overlaps(a, b)).toBe(false);
      expect(overlaps(a, circleBox(146, 100, 20))).toBe(false);
    }
  });

  it('joins a label to a boxed-in circle by a line that crosses nothing', () => {
    // Boxes on every side of the circle, with a gap 10 pixels wide leading up.
    const taken: Box[] = [
      { x: 10, y: 107, width: 200, height: 20 },
      { x: 10, y: 60, width: 84, height: 47 },
      { x: 106, y: 60, width: 104, height: 47 },
    ];
    const walls = [...taken];
    const [label] = placeLabels([{ x: 100, y: 100, radius: 5, sizes: [{ width: 60, height: 16 }] }], taken, view);
    expect(label?.leader).toBe(true);
    expect(label!.y + label!.height).toBeLessThan(60);
    expect(leaderEnd({ x: 100, y: 100 }, label!).x).toBeCloseTo(100, 0);
    for (const wall of walls) expect(overlaps(label!, wall)).toBe(false);
  });

  it('leaves out a label when nothing is free within reach', () => {
    const request = { x: 25, y: 25, radius: 10, sizes: [{ width: 60, height: 16 }] };
    expect(placeLabels([request], [], { width: 50, height: 50 })).toEqual([null]);
  });

  it('falls back to the shorter text', () => {
    const narrow = { width: 50, height: 100 };
    const [label] = placeLabels(
      [{ x: 25, y: 50, radius: 10, sizes: [{ width: 80, height: 16 }, { width: 20, height: 16 }] }],
      [],
      narrow,
    );
    expect(label?.choice).toBe(1);
  });
});

