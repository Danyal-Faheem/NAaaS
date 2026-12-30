import { describe, expect, it } from 'vitest';
import { daysWithin } from '../src/missing.ts';

const gap = { from: '2026-12-19', to: '2026-12-28' };

describe('the days missing within the chosen dates', () => {
  it.each([
    ['no dates', null, null, [gap]],
    ['dates around it', '2026-12-01', '2026-12-31', [gap]],
    ['a start inside it', '2026-12-25', null, [{ from: '2026-12-25', to: '2026-12-28' }]],
    ['an end inside it', null, '2026-12-19', [{ from: '2026-12-19', to: '2026-12-19' }]],
    ['both inside it', '2026-12-20', '2026-12-21', [{ from: '2026-12-20', to: '2026-12-21' }]],
    ['its last day', '2026-12-28', '2026-12-31', [{ from: '2026-12-28', to: '2026-12-28' }]],
    ['the days before', null, '2026-12-18', []],
    ['the days after', '2026-12-29', null, []],
  ])('with %s', (_, from, to, days) => expect(daysWithin([gap], from, to)).toEqual(days));
});
