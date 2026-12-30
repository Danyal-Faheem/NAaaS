// The columns of the trend chart, and what is known to distort them: Sources that join, and days without some of them.

import type { Day, Source, Tally } from '../api-types.ts';
import { NONE } from '../areas.ts';
import { addDays } from '../dates.ts';
import { daysWithin } from '../missing.ts';

/** With more days than this, about two months, there is one column per week. */
const LONG = 62;

/** One day, or a week from Monday to Sunday. */
export interface Column extends Tally {
  from: string;
  to: string;
  /** Where it starts among the days, and how many it holds. */
  start: number;
  length: number;
  /** A week that the range cuts off. */
  partial: boolean;
  /** Today, or the week it is in: not over yet. */
  ongoing: boolean;
  /** The Sources whose first day this is. Those there from the chart's first day on join nothing. */
  joined: Source[];
  /** The Sources of which we hold few or no Articles on it, or on some day of the week. */
  missing: Source[];
}

export const byWeek = (days: Day[]) => days.length > LONG;

const fromMonday = (day: string) => (new Date(`${day}T00:00:00Z`).getUTCDay() + 6) % 7;

/** Every day is in one column, so the columns add up to the total of the days. `today` is the day it is in Pakistan. */
export function columnsOf(days: Day[], sources: Source[], today: string): Column[] {
  const weekly = byWeek(days);
  const groups: Day[][] = [];
  for (const day of days) {
    const last = groups.at(-1);
    if (weekly && last && fromMonday(day.day) > 0) last.push(day);
    else groups.push([day]);
  }
  let start = 0;
  return groups.map((group) => {
    const [from, to] = [group[0]!.day, group.at(-1)!.day];
    const tally = group.reduce<Tally>(
      (sum, day) => ({
        reports: sum.reports + day.reports,
        articles: sum.articles + day.articles,
        no_event: sum.no_event + day.no_event,
      }),
      NONE,
    );
    const sunday = addDays(from, 6 - fromMonday(from));
    const ongoing = from <= today && today <= (weekly ? sunday : to);
    // Until the first Article of today is read, the days end yesterday.
    const cut = from !== addDays(sunday, -6) || (to < sunday && !(ongoing && to >= addDays(today, -1)));
    const column = {
      ...tally,
      from,
      to,
      start,
      length: group.length,
      partial: weekly && cut,
      ongoing,
      joined: sources.filter((s) => s.first_day && s.first_day > days[0]!.day && s.first_day >= from && s.first_day <= to),
      missing: sources.filter((s) => daysWithin(s.missing, from, to).length > 0),
    };
    start += group.length;
    return column;
  });
}

/** The days on which Sources join, one mark for all that join on the same day. */
export function joinsOf(days: Day[], sources: Source[]): { index: number; count: number }[] {
  return days.flatMap(({ day }, index) => {
    const count = index > 0 ? sources.filter((s) => s.first_day === day).length : 0;
    return count ? [{ index, count }] : [];
  });
}

/** The runs of days on which at least one of the Sources is missing. */
export function gapsOf(days: Day[], sources: Source[]): { start: number; length: number }[] {
  const runs: { start: number; length: number }[] = [];
  days.forEach(({ day }, index) => {
    if (!sources.some((s) => daysWithin(s.missing, day, day).length)) return;
    const last = runs.at(-1);
    if (last && last.start + last.length === index) last.length += 1;
    else runs.push({ start: index, length: 1 });
  });
  return runs;
}

/** Marks for an axis from 0 to at least `most`: whole round numbers, at most five of them. */
export function ticksFor(most: number): number[] {
  let step = 1;
  for (let power = 1; step * 4 < most; power *= 10) {
    step = [power, 2 * power, 5 * power].find((s) => s * 4 >= most) ?? step;
  }
  const count = Math.max(1, Math.ceil(most / step));
  return Array.from({ length: count + 1 }, (_, i) => i * step);
}
