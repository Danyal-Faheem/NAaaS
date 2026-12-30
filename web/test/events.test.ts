import { describe, expect, it } from 'vitest';
import { SYMBOLS } from '../src/event-symbols.ts';
import { EVENT_GROUPS, largestFirst, leading, mostReported } from '../src/events.ts';
import { counts, meta } from './fixtures.ts';

describe('Event type symbols', () => {
  const ids = meta.event_types.map((e) => e.id).sort();
  it('exist once for every Event type', () => {
    expect(Object.keys(SYMBOLS).sort()).toEqual(ids);
    expect(new Set(Object.values(SYMBOLS)).size).toBe(ids.length);
  });
  it('have one colour each', () => {
    expect(EVENT_GROUPS.flatMap((group) => group.events).sort()).toEqual(ids);
  });
  it('use the ids the worker makes from the names', () => {
    for (const { id, name } of meta.event_types) expect(id).toBe(name.toLowerCase().replaceAll(' ', '-'));
  });
});

describe('mostReported', () => {
  it('leaves out Other and keeps the given order for ties', () => {
    const events = [
      { id: 'accident', reports: 2 },
      { id: 'crime', reports: 5 },
      { id: 'health', reports: 5 },
      { id: 'other', reports: 9 },
    ];
    expect(mostReported(events).map((e) => e.id)).toEqual(['crime', 'health', 'accident']);
    expect(mostReported([{ id: 'other', reports: 9 }])).toEqual([]);
  });
});

describe('leading', () => {
  it('is none where two share the first place', () => {
    const [crime, health, accident] = [{ id: 'crime', reports: 5 }, { id: 'health', reports: 5 }, { id: 'accident', reports: 2 }];
    expect(leading([accident, crime])).toEqual(crime);
    expect(leading([crime, health])).toBeNull();
    expect(leading([])).toBeNull();
  });
});

describe('largestFirst', () => {
  it('has Other last however large, keeps the given order for ties and leaves out what is not reported', () => {
    const events = [
      { id: 'accident', reports: 2 },
      { id: 'crime', reports: 0 },
      { id: 'health', reports: 5 },
      { id: 'other', reports: 9 },
      { id: 'education', reports: 5 },
    ];
    expect(largestFirst(events).map((e) => e.id)).toEqual(['health', 'education', 'accident', 'other']);
  });
});

describe('mock counts', () => {
  it("give Event types that add up to each part's Source-reports", () => {
    for (const part of [...counts().parts, ...counts('?area=PAK.004').parts]) {
      expect(part.by_event.reduce((sum, e) => sum + e.reports, 0), part.id).toBe(part.reports);
    }
  });
});
