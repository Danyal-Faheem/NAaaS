import { useEffect, useId, useRef, useState, type ReactNode } from 'react';
import type { Meta, Named, Source } from '../api-types.ts';
import { ALL, has, NOTHING, only, theOne, toggled, type Choice } from '../choice.ts';
import { isDay } from '../dates.ts';
import { Fill, Name, useText } from '../i18n/Fill.tsx';
import { byName, format, formatCount, languageName, nameOf, newsName } from '../i18n/text.ts';
import { sourcesIn, withSources, type Address } from '../languages.ts';
import { stacked } from '../page.tsx';
import { clearFilters, daysOf, eventBoxes, hasFilters, languagesOf, RANGES, type News } from '../url-state.ts';
import { EventSymbol } from './EventSymbol.tsx';
import { NoNewsYet } from './NewsLanguage.tsx';
import { SourceButton } from './SourcePopup.tsx';

export interface Props {
  meta: Meta;
  state: Address;
  news: News;
  onChange: (patch: Partial<Address>) => void;
  onPickNews: (choice: News) => void;
  onOpenSource: (id: string) => void;
}

function DateField({ label, value, meta, onCommit }: {
  label: string;
  value: string | null;
  meta: Meta;
  onCommit: (day: string | null) => void;
}) {
  const [draft, setDraft] = useState(value ?? '');
  useEffect(() => setDraft(value ?? ''), [value]);
  return (
    <label className="field">
      <span>{label}</span>
      <input
        type="date"
        value={draft}
        min={meta.first_day ?? undefined}
        max={meta.last_day ?? undefined}
        onChange={(event) => {
          const next = event.target.value;
          setDraft(next);
          if (next === '') onCommit(null);
          else if (isDay(next)) onCommit(next);
        }}
      />
    </label>
  );
}

/** A list of boxes that say exactly what is shown. All are ticked until the reader leaves something out. */
function Choices({ legend, all, boxes, choice, folded = false, onChoose, children }: {
  legend: string;
  /** What stands beside it while all are ticked. */
  all: string;
  /** What the boxes are for. */
  boxes: string[];
  choice: Choice;
  /** Closed until a box is unticked or the reader opens it. */
  folded?: boolean;
  onChoose: (choice: Choice) => void;
  children: ReactNode;
}) {
  const { t } = useText();
  const list = useRef<HTMLDetailsElement>(null);
  const [open] = useState(!folded); // from then on it is the reader's
  const ticked = boxes.filter((id) => has(choice, id)).length;
  const every = ticked === boxes.length;
  useEffect(() => {
    if (!every) list.current!.open = true;
  }, [every]);
  return (
    <details ref={list} className="choices" open={open}>
      <summary>
        <span className="rail-title">{legend}</span>
        <span className="summary-note">
          {every ? all : <Fill text={t.filters.selected} values={{ n: formatCount(ticked) }} />}
        </span>
      </summary>
      <fieldset>
        <legend className="visually-hidden">{legend}</legend>
        {/* Both stay where they are, so that the focus does too. */}
        <div className="choices-all">
          <button type="button" className="link" aria-disabled={every} onClick={() => every || onChoose(ALL)}>
            {t.filters.selectAll}
          </button>
          <button type="button" className="link" aria-disabled={!ticked} onClick={() => ticked && onChoose(NOTHING)}>
            {t.filters.selectNone}
          </button>
        </div>
        {children}
      </fieldset>
    </details>
  );
}

/** The box of an Event type or of the Articles that report none, and a press that unticks all the others. */
function EventRow({ id, type, checked, onToggle, onOnly }: {
  id: string;
  /** Absent for the Articles that report none. */
  type?: Named;
  checked: boolean;
  onToggle: () => void;
  onOnly: () => void;
}) {
  const { ui, t } = useText();
  return (
    <div className="event-row">
      <label className="check">
        <input type="checkbox" checked={checked} onChange={onToggle} />
        <EventSymbol id={id} />
        {type ? <Name of={type} /> : t.filters.noEvent}
      </label>
      <button
        type="button"
        className="link"
        aria-label={format(t.filters.onlyThis, { event: type ? nameOf(ui, type) : t.filters.noEvent })}
        onClick={onOnly}
      >
        {t.filters.only}
      </button>
    </div>
  );
}

/** The box filters; the name opens the Source's popup. */
function SourceRow({ source, checked, onToggle, onOpen }: {
  source: Source;
  checked: boolean;
  onToggle: () => void;
  onOpen: (id: string) => void;
}) {
  const { ui, t } = useText();
  const id = useId();
  return (
    <div className="source-row">
      <label>
        <input type="checkbox" aria-labelledby={id} checked={checked} onChange={onToggle} />
      </label>
      <SourceButton source={source} id={id} onOpen={onOpen} />
      {/* The language is said only where it isn't the portal's. */}
      {source.lang !== ui && <span className="hint">{languageName(ui, source.lang)}</span>}
      {source.state !== 'ok' && (
        <span className="sign">
          <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
            <path d="M8 1.5 15 14.5H1ZM8 6v4M8 12v1" />
          </svg>
          <span className="visually-hidden">{t.status.states[source.state]}</span>
        </span>
      )}
    </div>
  );
}

export function FilterRail({ meta, state, news, onChange, onPickNews, onOpenSource }: Props) {
  const { ui, t } = useText();
  const heading = useRef<HTMLHeadingElement>(null);
  const events = eventBoxes(meta);
  // Those of the news shown: the boxes of another language would change nothing.
  const sources = byName(ui, sourcesIn(meta, news));
  const chooseSources = (choice: Choice) => {
    const { sources, lang } = withSources(state, choice, news, meta);
    onChange({ sources, lang });
  };
  return (
    <form className="filters" aria-label={t.filters.title} onSubmit={(event) => event.preventDefault()}>
      <div className="rail-head">
        <h2 ref={heading} tabIndex={-1}>
          {t.filters.title}
        </h2>
        {hasFilters(state) && (
          <button
            type="button"
            className="link"
            onClick={() => {
              onChange(clearFilters(state));
              heading.current!.focus(); // the button is about to go
            }}
          >
            {t.clearFilters}
          </button>
        )}
      </div>

      <div className="quick" role="group" aria-label={t.filters.quick}>
        {RANGES.map((days) => (
          <button
            key={days}
            type="button"
            aria-pressed={daysOf(state) === days}
            onClick={() => onChange({ days, from: null, to: null })}
          >
            {days === 'all' ? t.filters.allDays : format(t.filters.lastDays, { n: formatCount(days) })}
          </button>
        ))}
      </div>
      <div className="dates">
        <DateField label={t.filters.from} value={state.from} meta={meta} onCommit={(from) => onChange({ from, days: null })} />
        <DateField label={t.filters.to} value={state.to} meta={meta} onCommit={(to) => onChange({ to, days: null })} />
      </div>
      {state.from && state.to && state.from > state.to && (
        <p className="field-problem" role="alert">
          {t.filters.wrongOrder}
        </p>
      )}

      <label className="field">
        <span>{t.news.label}</span>
        <select value={news} onChange={(event) => onPickNews(event.target.value)}>
          <option value="all">{t.news.all}</option>
          {languagesOf(meta).map(({ id }) => (
            <option key={id} value={id}>
              {newsName(ui, id)}
            </option>
          ))}
        </select>
      </label>
      <NoNewsYet meta={meta} news={news} onPick={onPickNews} />

      <Choices legend={t.filters.eventType} all={t.filters.all} boxes={events} choice={state.events} onChoose={(events) => onChange({ events })}>
        {events.map((id) => (
          <EventRow
            key={id}
            id={id}
            type={meta.event_types.find((e) => e.id === id)}
            checked={has(state.events, id)}
            onToggle={() => onChange({ events: toggled(state.events, id, events) })}
            onOnly={() => theOne(state.events) === id || onChange({ events: only(id) })}
          />
        ))}
      </Choices>
      {sources.length > 0 && (
        <Choices
          legend={t.filters.source}
          all={format(t.filters.allOf, { n: formatCount(sources.length) })}
          boxes={sources.map((s) => s.id)}
          choice={state.sources}
          folded={stacked()}
          onChoose={chooseSources}
        >
          {sources.map((source) => (
            <SourceRow
              key={source.id}
              source={source}
              checked={has(state.sources, source.id)}
              onToggle={() => chooseSources(toggled(state.sources, source.id, sources.map((s) => s.id)))}
              onOpen={onOpenSource}
            />
          ))}
          {sources.length < meta.sources.length && (
            <button type="button" className="link choices-more" onClick={() => onPickNews('all')}>
              {t.news.showAll}
            </button>
          )}
        </Choices>
      )}
    </form>
  );
}
