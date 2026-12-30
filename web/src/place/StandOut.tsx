import { useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import type { Area, Meta } from '../api-types.ts';
import type { AreaTree } from '../areas.ts';
import { only } from '../choice.ts';
import { EventSymbol } from '../components/EventSymbol.tsx';
import { formatRange } from '../dates.ts';
import { AreaLabel, Fill, Name, useText } from '../i18n/Fill.tsx';
import { format, formatCount } from '../i18n/text.ts';
import { Problem } from '../page.tsx';
import { NO_FILTERS, type ViewState } from '../url-state.ts';
import { placeHref } from './address.ts';
import { useStandOut, type StandingRow } from './data.ts';
import { HeadlineLink } from './HeadlineLink.tsx';
import { Section } from './sections.tsx';
import { useArrival } from './together.ts';

/** How many rows there are before the rest is asked for. */
const FIRST = 5;

/**
 * The places where more Sources than usual report the same Event type, over the last two days of the page. It loads apart,
 * and the page of an area has it only where there is something. Pakistan's always says how it is.
 */
export function StandOut({ meta, tree, area, state, to, today, onArrival }: {
  meta: Meta;
  tree: AreaTree;
  /** Null on Pakistan's page. */
  area: Area | null;
  state: ViewState;
  /** The last day of the page, or null for the last one we have. */
  to: string | null;
  /** In Pakistan. */
  today: string;
  onArrival: () => void;
}) {
  const { ui, t } = useText();
  const texts = t.place.standout;
  const { data, error, loading, retry } = useStandOut(area?.id ?? null, to, today, ui);
  useArrival(data !== null || error !== null, onArrival);
  const [all, setAll] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const list = useRef<HTMLOListElement>(null);
  if (area && !data?.rows.length) return null;

  const days = data?.from && data.to ? formatRange(ui, { from: data.from, to: data.to }) : '';
  const rows = data?.rows ?? [];
  // The Articles counted here are in every language, whatever the page shows.
  const there = { ...state, ...NO_FILTERS, lang: 'all', days: null, level: null, from: data?.from ?? null, to: data?.to ?? null };
  const eventName = (event: string) => <Name of={meta.event_types.find((e) => e.id === event) ?? { id: event, name: event }} />;
  /** Leads to the Articles counted, by the name of the place, or on its own page by that of the Event type. */
  const link = ({ area: id, event }: StandingRow) => (
    <a href={placeHref({ ...there, events: only(event) }, id)}>
      {id === area?.id ? eventName(event) : <AreaLabel area={tree.byId.get(id)!} />}
    </a>
  );
  const count = ({ sources, usual }: StandingRow) => (
    <span className="stand-out-count">
      {format(usual < 0.5 ? texts.countNone : texts.count, { n: formatCount(sources), usual: formatCount(Math.round(usual)) })}
    </span>
  );
  return (
    <Section title={texts.title} heading={heading}>
      {error ? (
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
            {data.too_few_days ? (
              <Fill text={texts.tooFew} values={{ days }} />
            ) : (
              <>
                {(rows.length > 0 || !data.unread) && <Fill text={rows.length ? texts.intro : texts.nothing} values={{ days }} />}
                {data.unread && (
                  <>
                    {' '}
                    <Fill text={texts.unread} values={{ days }} />
                  </>
                )}
              </>
            )}
          </p>
          <ol ref={list} className="stand-out">
            {rows.slice(0, all ? undefined : FIRST).map((row) => (
              <li key={`${row.area} ${row.event}`}>
                <EventSymbol id={row.event} />
                <p className="stand-out-what">
                  {link(row)} {row.area !== area?.id && <><span>{eventName(row.event)}</span> </>}
                  {count(row)}
                </p>
                <p>
                  <HeadlineLink article={row.headline} />
                </p>
                {row.inside.length > 0 && (
                  <ul className="stand-out-inside">
                    {row.inside.map((smaller) => (
                      <li key={smaller.area}>
                        <p className="stand-out-what">
                          {link(smaller)} {count(smaller)}
                        </p>
                        {smaller.headline && (
                          <p>
                            <HeadlineLink article={smaller.headline} />
                          </p>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ol>
          {!all && rows.length > FIRST && (
            <button
              type="button"
              className="link"
              onClick={() => {
                flushSync(() => setAll(true));
                list.current!.children[FIRST]!.querySelector('a')!.focus(); // the button is gone
              }}
            >
              <Fill text={t.place.districts.showAll} values={{ n: formatCount(rows.length) }} />
            </button>
          )}
        </div>
      )}
    </Section>
  );
}
