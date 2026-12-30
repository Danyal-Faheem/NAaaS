// Which Sources in view lack days, from the runs of days that /api/meta gives each.

import type { Days, Meta, Source } from './api-types.ts';
import { has } from './choice.ts';
import { sourcesIn } from './languages.ts';
import type { Filters, News } from './url-state.ts';

/** The runs of days within the range, cut to it; an open end counts as unlimited. */
export function daysWithin(runs: Days[], from: string | null, to: string | null): Days[] {
  return runs
    .map((run) => ({
      from: from && from > run.from ? from : run.from,
      to: to && to < run.to ? to : run.to,
    }))
    .filter((run) => run.from <= run.to);
}

/** The Sources that the filters and the news language leave. */
export const inView = (meta: Meta, filters: Filters, news: News): Source[] =>
  sourcesIn(meta, news).filter((s) => has(filters.sources, s.id));
