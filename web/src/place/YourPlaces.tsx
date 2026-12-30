import { Fragment, useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import type { Meta } from '../api-types.ts';
import { ApiError } from '../api.ts';
import type { AreaTree } from '../areas.ts';
import { only } from '../choice.ts';
import { Published } from '../components/ArticleList.tsx';
import { EventSymbol } from '../components/EventSymbol.tsx';
import { addDays, dayOf, formatDateTime, formatDay } from '../dates.ts';
import { AreaLabel, Fill, Name, useText } from '../i18n/Fill.tsx';
import { format, formatCount, plural } from '../i18n/text.ts';
import { Problem, useAreasAgain } from '../page.tsx';
import { useNow, type Loaded } from '../useData.ts';
import { NO_FILTERS, type ViewState } from '../url-state.ts';
import { onceVisible } from '../visible.ts';
import { placeHref } from './address.ts';
import { useNewIn, type NewIn } from './data.ts';
import { HeadlineLink } from './HeadlineLink.tsx';
import { keep, MOST, saw, useKept, visitBefore, type Seen } from './kept.ts';
import { Section } from './sections.tsx';
import { useArrival } from './together.ts';

/** What was new at the last visit is decided once for each opening of the page, whatever is chosen on it. */
export type Visit = RefObject<{ before: Seen | null } | null>;

/** "Your places", on Pakistan's page. Without a place kept it isn't there. */
export function YourPlaces({ tree, ...rest }: Props) {
  const places = useKept(tree);
  return places?.length ? <NewInPlaces tree={tree} places={places} {...rest} /> : null;
}

interface Props {
  meta: Meta;
  reload: Loaded<Meta>;
  tree: AreaTree;
  state: ViewState;
  /** In Pakistan. */
  today: string;
  visit: Visit;
  onArrival: () => void;
}

function NewInPlaces({ meta, reload, tree, state, today, visit, places, onArrival }: Props & { places: string[] }) {
  const { ui, t } = useText();
  const texts = t.place.yours;
  const { before } = (visit.current ??= { before: visitBefore(Date.now()) });
  // In every language, like "What stands out" below it: a place can have news in another one only.
  const { data, error, loading, retry } = useNewIn(places, before?.mark ?? null, ui, today);
  const again = useAreasAgain(error, places.join(), reload);
  // If it isn't a place that the API refuses, it is the mark, of another version or changed by hand. It would for ever.
  const [, startAgain] = useState(0);
  const refused = before !== null && !again && error instanceof ApiError && error.kind === 'refused';
  useEffect(() => {
    if (!refused) return;
    visit.current = { before: null };
    startAgain((n) => n + 1);
  }, [refused]);
  useArrival(data !== null || (error !== null && !again && !refused), onArrival);
  const heading = useRef<HTMLHeadingElement>(null);
  const now = useNow();
  useEffect(() => {
    if (data) return onceVisible(() => saw({ mark: data.mark, at: new Date().toISOString() }, before));
  }, [data]);

  const found = (data?.places ?? []).filter(({ area }) => places.includes(area)); // one can go while the answer is on the page
  const quiet = found.filter(({ events }) => !events.length);
  /** The place's own page, or its Articles since the first day looked at, of one Event type or of all. */
  const linkTo = (id: string, from?: string, event?: string) =>
    placeHref({ ...state, lang: 'all', ...(from && { ...NO_FILTERS, days: null, level: null, from, ...(event && { events: only(event) }) }) }, id);
  return (
    <Section title={texts.title} heading={heading}>
      {error && !again && !refused ? (
        <Problem
          error={error}
          onRetry={() => {
            retry();
            heading.current?.focus(); // the button is about to go
          }}
        />
      ) : !data ? (
        <p role="status">{t.list.loadingMore}</p>
      ) : (
        <div className={loading ? 'is-updating' : undefined} aria-busy={loading}>
          <p className="muted">
            {sinceText(data)} · {t.news.all}
          </p>
          {found.map(({ area: id, events }) => {
            if (!events.length) return null;
            const place = <AreaLabel area={tree.byId.get(id)!} />;
            return (
              <Fragment key={id}>
                <h3 className="your-place">
                  <a href={linkTo(id)}>{place}</a>
                </h3>
                <ul className="stand-out">
                  {events.map(({ event, sources, last_at, time_known, headline }) => (
                    <li key={event}>
                      <EventSymbol id={event} />
                      <p className="stand-out-what">
                        <a href={linkTo(id, data.from, event)}>
                          <Name of={meta.event_types.find((e) => e.id === event) ?? { id: event, name: event }} />
                        </a>{' '}
                        <span className="stand-out-count">
                          {plural(texts.sources, sources)}
                          {' · '}
                          <Published article={{ published_at: last_at, time_known, day: dayOf(Date.parse(last_at)) }} now={now} />
                        </span>
                      </p>
                      {headline && (
                        <p>
                          <HeadlineLink article={headline} />
                        </p>
                      )}
                    </li>
                  ))}
                </ul>
                <a href={linkTo(id, data.from)}>
                  <Fill text={texts.more} values={{ place }} />
                </a>
              </Fragment>
            );
          })}
          {quiet.length > 0 && (
            <p className="muted your-quiet">
              <Fill
                text={texts.nothing}
                values={{
                  places: (
                    <Listed>
                      {quiet.map(({ area }) => (
                        <a key={area} href={linkTo(area)}>
                          <AreaLabel area={tree.byId.get(area)!} />
                        </a>
                      ))}
                    </Listed>
                  ),
                }}
              />
            </p>
          )}
        </div>
      )}
    </Section>
  );

  /** Since the last visit, unless that is longer ago than the answer goes back. */
  function sinceText({ since_known, from }: NewIn): string {
    if (since_known && before) {
      const visited = dayOf(Date.parse(before.at)) >= from;
      return format(texts.since, { time: visited ? format(t.pakistanTime, { time: formatDateTime(ui, before.at) }) : formatDay(ui, from) });
    }
    return from >= addDays(today, -1) ? texts.lately : format(texts.since, { time: formatDay(ui, from) });
  }
}

/** "Lahore, Multan and Quetta", of links. */
function Listed({ children }: { children: ReactNode[] }) {
  const { t } = useText();
  if (children.length < 2) return children;
  return <Fill text={t.and} values={{ a: children.slice(0, -1).flatMap((one, i) => (i ? [t.comma, one] : [one])), b: children.at(-1) }} />;
}

/**
 * On the page of a place, to keep it or no longer. The words say what a press does, so the button has no pressed state:
 * "Remove from your places, pressed" would say the opposite.
 */
export function KeepButton({ tree, id }: { tree: AreaTree; id: string }) {
  const { t } = useText();
  const texts = t.place.yours;
  const places = useKept(tree);
  const [result, setResult] = useState<ReturnType<typeof keep>>('done');
  if (!places) return null;
  const kept = places.includes(id);
  return (
    <>
      <button type="button" className="link" onClick={() => setResult(keep(tree, id, !kept))}>
        {kept ? texts.remove : texts.add}
      </button>
      <span role="status">
        {result === 'failed' && texts.failed}
        {result === 'full' && !kept && <Fill text={texts.full} values={{ n: formatCount(MOST) }} />}
      </span>
    </>
  );
}
