// Days are YYYY-MM-DD strings in Pakistan time; arithmetic on them is done in UTC so the
// viewer's own time zone never shifts them.

import type { Article, Days, Meta } from './api-types.ts';
import { format, formatCount, plural, textOf, type Ui } from './i18n/text.ts';
import type { Query } from './url-state.ts';

export function isDay(value: string): boolean {
  // The year floor rejects the half-typed years a date input emits.
  if (!/^20\d\d-\d\d-\d\d$/.test(value)) return false;
  const time = Date.parse(`${value}T00:00:00Z`);
  return !Number.isNaN(time) && new Date(time).toISOString().startsWith(value);
}

export function addDays(day: string, days: number): string {
  const date = new Date(`${day}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + days);
  return date.toISOString().slice(0, 10);
}

export function lastDays(lastDay: string, count: number): { from: string; to: string } {
  return { from: addDays(lastDay, 1 - count), to: lastDay };
}

/** "18–27 Dec 2026": the month and year are said once if both days share them. */
export function formatRange(ui: Ui, { from, to }: Days): string {
  if (from === to) return formatDay(ui, from);
  const parts = from.slice(0, 7) === to.slice(0, 7) ? 1 : from.slice(0, 4) === to.slice(0, 4) ? 2 : 3;
  const start = formatDay(ui, from).split(' ').slice(0, parts).join(' ');
  return format(textOf(ui).range, { from: start, to: formatDay(ui, to) });
}

export const formatRanges = (ui: Ui, runs: Days[]) => runs.map((run) => formatRange(ui, run)).join(textOf(ui).comma);

/** Which days a view is of, for the end of a sentence: "last 7 days", "since 20 Dec 2026". Days without any Articles yet aren't named. */
export function formatPeriod(ui: Ui, { days, from, to }: Query, { first_day, last_day }: Meta): string {
  const { period } = textOf(ui);
  if (days && days !== 'all') return format(period.last, { n: formatCount(days) });
  const start = from && first_day && from < first_day ? first_day : from;
  const end = to && last_day && to > last_day ? last_day : to;
  if (start && end && start <= end) return formatRange(ui, { from: start, to: end });
  if (from && to) return formatRange(ui, { from, to });
  if (to) return format(period.until, { day: formatDay(ui, to) });
  return format(period.since, { day: formatDay(ui, start ?? first_day ?? dayOf(Date.now())) });
}

const karachi = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Karachi',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});

const inKarachi = (time: number) => new Map(karachi.formatToParts(time).map((p) => [p.type, p.value]));

/** The day it is in Pakistan at this time. */
export function dayOf(time: number): string {
  const parts = inKarachi(time);
  return `${parts.get('year')}-${parts.get('month')}-${parts.get('day')}`;
}

export function formatDay(ui: Ui, day: string): string {
  const [year, month, date] = day.split('-').map(Number);
  return `${date} ${textOf(ui).months.split(' ')[month! - 1]} ${year}`;
}

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const CLOCK_SKEW = 5 * MINUTE;

/** "3 hours ago" for the last 24 hours; null for anything older, or further ahead than a slow clock explains. */
export function age(ui: Ui, instant: string, now: number): string | null {
  const passed = now - Date.parse(instant);
  if (!(passed >= -CLOCK_SKEW && passed < 24 * HOUR)) return null;
  const { justNow, ago } = textOf(ui);
  if (passed < MINUTE) return justNow;
  return passed < HOUR ? plural(ago.minute, Math.floor(passed / MINUTE)) : plural(ago.hour, Math.floor(passed / HOUR));
}

type PublishedAt = Pick<Article, 'published_at' | 'time_known' | 'day'>;

export interface ShownTime {
  /** The `datetime` attribute. */
  value: string;
  text: string;
  /** The date and time in full, where they are known and `text` doesn't give them. */
  full: string | null;
}

/** When an Article was published, as the list says it: "3 hours ago", and older than a day the day alone. */
export function publishedTime(ui: Ui, article: PublishedAt, now: number): ShownTime {
  if (!article.time_known) return { value: article.day, text: shortDay(ui, article.day, now), full: null };
  const time = Date.parse(article.published_at);
  const full = formatDateTime(ui, article.published_at);
  if (Number.isNaN(time)) return { value: article.published_at, text: full, full: null };
  return {
    value: article.published_at,
    text: age(ui, article.published_at, now) ?? shortDay(ui, dayOf(time), now),
    full: format(textOf(ui).pakistanTime, { time: full }),
  };
}

/** When an earlier version of a report came, beside its newest: "11:00" on the same day, or "28 Dec, 23:10". */
export function earlierTime(ui: Ui, earlier: PublishedAt, newest: PublishedAt, now: number): string {
  const day = shortDay(ui, earlier.day, now);
  if (!earlier.time_known || Number.isNaN(Date.parse(earlier.published_at))) return day;
  const parts = inKarachi(Date.parse(earlier.published_at));
  const time = `${parts.get('hour')}:${parts.get('minute')}`;
  return earlier.day === newest.day ? time : format(textOf(ui).dateTime, { date: day, time });
}

/** "27 Dec", and with its year once that isn't plain any more, after half a year. */
function shortDay(ui: Ui, day: string, now: number): string {
  const text = formatDay(ui, day);
  return Math.abs(now - Date.parse(`${day}T00:00:00Z`)) < 183 * 24 * HOUR ? text.slice(0, text.lastIndexOf(' ')) : text;
}

export function formatDateTime(ui: Ui, instant: string): string {
  const time = Date.parse(instant);
  if (Number.isNaN(time)) return textOf(ui).unknownDate;
  const parts = inKarachi(time);
  return format(textOf(ui).dateTime, { date: formatDay(ui, dayOf(time)), time: `${parts.get('hour')}:${parts.get('minute')}` });
}
