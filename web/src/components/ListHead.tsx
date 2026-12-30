import type { ReactNode } from 'react';
import { csvHref } from '../api.ts';
import { isNothing } from '../choice.ts';
import { useElsewhere, type Way } from '../elsewhere.ts';
import { Fill, useText } from '../i18n/Fill.tsx';
import { formatCount, pluralForm } from '../i18n/text.ts';
import { FEW } from '../page.tsx';
import type { Query } from '../url-state.ts';

interface Props {
  /** What is listed, once that is known. */
  list: { query: Query; total: number } | null;
  /** While another list is on its way, this one asks for nothing more. */
  loading: boolean;
  /** What it is a list of. In a view of the map that the reader chose, `place` is what one can go back to. */
  of: 'home' | 'inArea' | 'special' | 'inView';
  place?: ReactNode;
  /** Where a searched word or a Subject is looked for: "English or Urdu". */
  searched: string;
  /** The news language, for a list that has none of it. Absent for all languages, and where the news is only translated into it. */
  language?: string;
  eventsOnly: boolean;
  /** Absent where it would change nothing, or leave nothing. */
  onEventsOnly?: (on: boolean) => void;
  /** Ways to more Articles, each absent where it can lead to none. An empty list finds out what these two lead to. */
  onAllDays?: Way;
  onAllLanguages?: Way;
  onShowAll?: () => void;
  onClear?: () => void;
  /** To a larger area, from one that has no Articles. */
  leave?: { text: ReactNode; onClick: () => void };
  /** Articles without a place, for a list that is empty because of that. */
  unmapped?: { n: number; language: string; onShow: () => void } | null;
  /** The button for new Articles. */
  children?: ReactNode;
}

/** For a button in the list that goes when it is pressed. */
export const toListTitle = () => document.getElementById('list-title')?.focus({ preventScroll: true });

/**
 * "17 Articles in Quetta district", the box for events only, and a link to more. An empty list says so, and has up to two
 * links, each with the number of Articles it leads to.
 */
export function ListHead({ list, loading, of, place, searched, language, eventsOnly, onEventsOnly, leave, unmapped, children, ...on }: Props) {
  const { t } = useText();
  const total = list?.total ?? null;
  const { q, subject } = list?.query ?? {};
  const forms = subject ? t.list.onSubject : q ? t.list.headlines : t.list.articles;
  /** No box is ticked, so more days, areas or languages would have none either. */
  const unticked = list !== null && (isNothing(list.query.events) || isNothing(list.query.sources));
  const inLanguage = language !== undefined && !subject && !q && !unticked;
  const none = inLanguage ? t.ways.none : forms.none;
  const what = list && (
    <Fill
      text={list.total ? pluralForm(forms, list.total) : none}
      values={{ n: formatCount(list.total), q, subject: subject && t.subjects[subject], language: inLanguage ? language : searched }}
    />
  );
  const all = of === 'inView' && on.onShowAll && { text: <Fill text={t.list.showAllOf} values={{ place }} />, onClick: on.onShowAll };
  const days = list?.query.days === 'all' ? undefined : on.onAllDays;
  const languages = list?.query.lang ? on.onAllLanguages : undefined;
  // With no area in view there is nothing to ask for.
  const asks = !loading && total === 0 && !unticked && list?.query.within?.length !== 0;
  const found = useElsewhere(asks ? languages : undefined, asks ? days : undefined);
  const elsewhere = [
    { way: languages, n: found?.[0], forms: t.ways.allLanguages, text: t.news.showAll },
    { way: days, n: found?.[1], forms: t.ways.allDays, text: t.filters.showAllDays },
  ].flatMap(({ way, n = 0, forms, text }) => {
    if (!way || (found !== null && !n)) return [];
    return { n, text: n ? <Fill text={pluralForm(forms, n)} values={{ n: formatCount(n) }} /> : text, onClick: way.onClick };
  });
  const clear = on.onClear && { text: t.clearFilters, onClick: on.onClear };
  const back = clear || leave;
  let ways: { text: ReactNode; onClick: () => void }[] = [];
  if (unticked) ways = clear ? [clear] : [];
  else if (total === 0) {
    ways = [...(all ? [all] : []), ...elsewhere.toSorted((a, b) => b.n - a.n)].slice(0, 2);
    if (!ways.length && found !== undefined && !loading && back) ways = [back];
  } else if (all) ways = [all];
  else if (total !== null && total < FEW && languages) ways = [{ text: t.news.showAll, onClick: languages.onClick }];
  return (
    <div className="list-head">
      <div className="list-title">
        <h2 id="list-title" tabIndex={-1}>
          <span aria-live="polite">{what === null ? t.list.title : of === 'home' ? what : <Fill text={t.list[of]} values={{ what, place }} />}</span>
        </h2>
        {list && list.total > 0 && (
          <a href={csvHref(list.query)} download aria-label={t.place.csv} title={t.place.csv}>
            <bdi lang="en">CSV</bdi>
          </a>
        )}
      </div>
      <div className="list-ways">
        {onEventsOnly && (eventsOnly || total !== 0) && (
          <label className="events-only">
            <input type="checkbox" checked={eventsOnly} onChange={(event) => onEventsOnly(event.target.checked)} />
            {t.list.eventsOnly}
          </label>
        )}
        {ways.map((way, i) => (
          <button
            key={i}
            type="button"
            className="link"
            onClick={() => {
              way.onClick();
              toListTitle();
            }}
          >
            {way.text}
          </button>
        ))}
      </div>
      {total === 0 && unmapped && unmapped.n > 0 && (
        <p>
          <Fill text={pluralForm(t.list.unmapped, unmapped.n)} values={{ n: formatCount(unmapped.n), language: unmapped.language }} />{' '}
          <button
            type="button"
            className="link"
            onClick={() => {
              unmapped.onShow();
              toListTitle();
            }}
          >
            {t.list.showThem}
          </button>
        </p>
      )}
      {children}
    </div>
  );
}
