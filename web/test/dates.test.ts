import { describe, expect, it } from 'vitest';
import { age, dayOf, formatDateTime, formatDay, isDay, lastDays, formatRange, publishedTime } from '../src/dates.ts';
import { webAddress } from '../src/format.ts';

describe('dates', () => {
  it('shows an instant in Pakistan time, across midnight and the year end', () => {
    expect(formatDateTime('en', '2026-12-27T20:30:00Z')).toBe('28 Dec 2026, 01:30');
    expect(formatDateTime('en', '2026-12-31T19:00:00Z')).toBe('1 Jan 2027, 00:00');
    expect(formatDateTime('en', '2026-12-28T09:10:00Z')).toBe('28 Dec 2026, 14:10');
  });

  it('knows which day it is in Pakistan', () => {
    expect(dayOf(Date.parse('2026-12-31T18:59:59Z'))).toBe('2026-12-31');
    expect(dayOf(Date.parse('2026-12-31T19:00:00Z'))).toBe('2027-01-01');
  });

  it('does not fail on a bad instant', () => {
    expect(formatDateTime('en', 'soon')).toBe('unknown date');
  });

  it('keeps a day a day, whatever the machine time zone', () => {
    expect(formatDay('en', '2024-09-11')).toBe('11 Sep 2024');
    expect(lastDays('2026-12-28', 7)).toEqual({ from: '2026-12-22', to: '2026-12-28' });
    expect(lastDays('2027-01-02', 7)).toEqual({ from: '2026-12-27', to: '2027-01-02' });
  });

  it('accepts only real days', () => {
    expect(isDay('2028-02-29')).toBe(true);
    expect(isDay('2026-02-29')).toBe(false);
    expect(isDay('0202-02-01')).toBe(false);
  });
});

describe('relative times', () => {
  // 28 Dec 2026, 00:30 in Pakistan: half an hour after midnight there, still the 27th in UTC.
  const now = Date.parse('2026-12-27T19:30:00Z');
  const before = (ms: number) => new Date(now - ms).toISOString();
  const minute = 60_000;
  const hour = 60 * minute;

  it.each([
    [0, 'just now'],
    [minute - 1, 'just now'],
    [minute, '1 minute ago'],
    [hour - 1, '59 minutes ago'],
    [hour, '1 hour ago'],
    [3 * hour + 59 * minute, '3 hours ago'],
    [24 * hour - 1, '23 hours ago'],
    [24 * hour, null],
    [48 * hour, null],
    [-2 * minute, 'just now'], // a slow clock here
    [-hour, null],
  ])('%i ms ago is %s', (passed, text) => expect(age('en', before(passed), now)).toBe(text));

  it('counts hours across midnight in Pakistan, and keeps the full Pakistan date beside them', () => {
    const published_at = '2026-12-27T18:30:00Z'; // 27 Dec, 23:30 in Pakistan
    expect(publishedTime('en', { published_at, time_known: true, day: '2026-12-27' }, now)).toEqual({
      value: published_at,
      text: '1 hour ago',
      full: '27 Dec 2026, 23:30 Pakistan time',
    });
  });

  it('shows the day in Pakistan alone from 24 hours on, and its year after half of one', () => {
    const published_at = '2026-12-26T19:30:00Z'; // exactly 24 hours before: 27 Dec, 00:30 in Pakistan
    expect(publishedTime('en', { published_at, time_known: true, day: '2026-12-27' }, now)).toEqual({
      value: published_at,
      text: '27 Dec',
      full: '27 Dec 2026, 00:30 Pakistan time',
    });
    expect(publishedTime('en', { published_at, time_known: true, day: '2026-12-27' }, now + 183 * 24 * hour).text).toBe('27 Dec 2026');
  });

  it('never gives an unknown time a time, however recent the day', () => {
    // Stored as midnight in Pakistan, half an hour before now.
    const article = { published_at: '2026-12-27T19:00:00Z', time_known: false, day: '2026-12-28' };
    expect(publishedTime('en', article, now)).toEqual({ value: '2026-12-28', text: '28 Dec', full: null });
    expect(publishedTime('en', article, now + 72 * hour)).toEqual({ value: '2026-12-28', text: '28 Dec', full: null });
  });

  it('does not fail on a bad instant', () => {
    expect(publishedTime('en', { published_at: 'soon', time_known: true, day: '2026-12-28' }, now).text).toBe('unknown date');
  });
});

describe('Article links', () => {
  it('allows web addresses only', () => {
    expect(webAddress('https://example.org/a')).toBe('https://example.org/a');
    expect(webAddress('javascript:alert(1)')).toBeNull();
  });
});

it('says the month and year of a range once', () => {
  const range = (from: string, to: string) => formatRange('en', { from, to });
  expect(range('2026-12-18', '2026-12-27')).toBe('18–27 Dec 2026');
  expect(range('2026-11-28', '2026-12-03')).toBe('28 Nov–3 Dec 2026');
  expect(range('2026-12-30', '2027-01-02')).toBe('30 Dec 2026–2 Jan 2027');
  expect(range('2026-12-21', '2026-12-21')).toBe('21 Dec 2026');
});
