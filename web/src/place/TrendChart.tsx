import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type PointerEvent, type ReactNode } from 'react';
import type { Day, Source } from '../api-types.ts';
import { formatDay, formatRange } from '../dates.ts';
import { Fill, useText } from '../i18n/Fill.tsx';
import { byName, format, formatCount, LANGUAGES, nameOf, plural, sourceReports, textOf, type Ui } from '../i18n/text.ts';
import { byWeek, columnsOf, gapsOf, joinsOf, ticksFor, type Column } from './trend.ts';

const HEIGHT = 220;
/** Above the columns there is room for the triangles, under them for the dates. */
const TOP = 26;
const BOTTOM = 26;
const RIGHT = 10;
const THICKEST = 24;
/** Between two dates on the axis, and between two triangles that each have their number. */
const DATE_ROOM = 72;
const COUNT_ROOM = 30;
/** The width of the details. */
const DETAILS = 280;

const namesOf = (ui: Ui, sources: Source[]) =>
  byName(ui, sources)
    .map((s) => nameOf(ui, s))
    .join(textOf(ui).comma);

/** Why a column holds less than a whole day or week. */
const notesOf = (ui: Ui, { partial, ongoing }: Column, weekly: boolean): string[] => {
  const { trend } = textOf(ui);
  return [...(partial ? [trend.partial] : []), ...(ongoing ? [weekly ? trend.weekNotOver : trend.dayNotOver] : [])];
};

/** What the chart says about a day or week, line by line. The first line is the figure drawn. */
function detailsOf(ui: Ui, column: Column, weekly: boolean): string[] {
  const { trend } = textOf(ui);
  const missing = column.missing.length;
  return [
    sourceReports(ui, column.reports),
    plural(trend.articles, column.articles),
    ...(column.articles ? [plural(trend.noEvent, column.no_event)] : []),
    ...(missing ? [plural(weekly ? trend.missingInWeek : trend.missing, missing)] : []),
    ...notesOf(ui, column, weekly),
    // Last, because the names are a list of their own.
    ...(column.joined.length ? [format(trend.joined, { names: namesOf(ui, column.joined) })] : []),
  ];
}

/** "15 Dec": the year is in the details. */
const shortDay = (ui: Ui, day: string) => formatDay(ui, day).split(' ').slice(0, 2).join(' ');

const triangle = (x: number, y: number) => `M${x - 5} ${y - 8}h10l-5 8z`;

/** Rounded at the top, where the figure is; square on the axis. */
function bar(x: number, y: number, width: number, height: number): string {
  const r = Math.min(4, width / 2, height);
  return `M${x} ${y + height}v${r - height}q0 ${-r} ${r} ${-r}h${width - 2 * r}q${r} 0 ${r} ${r}v${height - r}z`;
}

function Columns({ days, columns, sources, title }: {
  days: Day[];
  columns: Column[];
  sources: Source[];
  title: string;
}) {
  const { ui, t } = useText();
  const frame = useRef<HTMLDivElement>(null);
  const slider = useRef<HTMLInputElement>(null);
  const [width, setWidth] = useState(640);
  /** The column that the pointer or the keys last chose, from the last one on. */
  const [chosen, setChosen] = useState(columns.length - 1);
  const [open, setOpen] = useState(false);
  /** By the pointer, not the keys, so the focus needs no outline. */
  const [pointed, setPointed] = useState(false);
  const weekly = byWeek(days);

  // Drawn at its real size, so that the text stays readable on a phone.
  useLayoutEffect(() => {
    const element = frame.current!;
    const measure = () => setWidth(element.clientWidth || 640);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  // A finger leaves the details open; a tap elsewhere closes them.
  useEffect(() => {
    if (!open) return;
    const close = (event: Event) => {
      if (!frame.current!.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('pointerdown', close);
    return () => document.removeEventListener('pointerdown', close);
  }, [open]);

  const ticks = ticksFor(Math.max(...columns.map((c) => c.reports)));
  const most = ticks.at(-1)!;
  const left = 12 + 8 * formatCount(most).length;
  const perDay = (width - left - RIGHT) / days.length;
  const bottom = HEIGHT - BOTTOM;
  const yOf = (value: number) => bottom - (value / most) * (bottom - TOP);
  const xOf = (day: number) => left + day * perDay;
  const middleOf = (column: Column) => xOf(column.start + column.length / 2);
  const thickness = (column: Column) => Math.max(1, Math.min(THICKEST, column.length * perDay - 2));

  const every = Math.max(1, Math.ceil(DATE_ROOM / (perDay * (weekly ? 7 : 1))));
  const dates = columns
    .filter((c) => !c.partial)
    .filter((c, i) => i % every === 0 && middleOf(c) + DATE_ROOM / 3 < width);
  const joins = joinsOf(days, sources).map(({ index, count }) => ({ x: xOf(index + 0.5), count }));

  const at = Math.min(chosen, columns.length - 1);
  const column = columns[at]!;
  const details = detailsOf(ui, column, weekly);

  const choose = (event: PointerEvent) => {
    const day = Math.floor((event.clientX - frame.current!.getBoundingClientRect().left - left) / perDay);
    const found = columns.findIndex((c) => day < c.start + c.length);
    setChosen(day < 0 ? 0 : found < 0 ? columns.length - 1 : found);
    setOpen(true);
    setPointed(true);
  };

  return (
    <div
      ref={frame}
      className={`trend-chart${pointed ? ' is-pointed' : ''}`}
      dir="ltr" // time runs to the right in every language
      onMouseDown={(event) => {
        event.preventDefault(); // or the focus would leave the slider again
        slider.current!.focus({ preventScroll: true });
      }}
      onPointerDown={choose}
      onPointerMove={choose}
      onPointerLeave={(event) => {
        if (event.pointerType !== 'mouse') return; // a finger that is lifted
        setOpen(false);
        setPointed(false);
      }}
    >
      {/* A slider gives screen readers and the keyboard one stop, on which the arrow keys move through time. */}
      <input
        ref={slider}
        type="range"
        className="visually-hidden"
        dir="ltr"
        min={0}
        max={columns.length - 1}
        value={at}
        aria-label={format(t.trend.keys, { title })}
        aria-valuetext={[formatRange(ui, column), ...details].join(t.comma)}
        onChange={(event) => {
          setChosen(Number(event.target.value));
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => {
          setOpen(false);
          setPointed(false);
        }}
        onKeyDown={(event) => {
          setPointed(false);
          if (event.key === 'Escape') setOpen(false);
        }}
      />
      <svg width={width} height={HEIGHT} aria-hidden="true">
        {gapsOf(days, sources).map(({ start, length }) => (
          <rect key={start} className="trend-gap" x={xOf(start)} y={bottom + 1} width={length * perDay} height={3} />
        ))}
        {ticks.map((tick) => (
          <g key={tick}>
            <line className={tick ? 'trend-grid' : 'trend-axis'} x1={left} x2={width - RIGHT} y1={yOf(tick)} y2={yOf(tick)} />
            <text className="trend-tick" x={left - 6} y={yOf(tick) + 4} textAnchor="end">
              {formatCount(tick)}
            </text>
          </g>
        ))}
        {open && (
          <rect className="trend-chosen" x={xOf(column.start)} y={TOP - 6} width={column.length * perDay} height={bottom - TOP + 6} />
        )}
        {joins.map(({ x, count }, i) => (
          <g key={x} className="trend-join">
            <line x1={x} x2={x} y1={TOP - 10} y2={bottom} />
            <path d={triangle(x, TOP - 6)} />
            {(joins[i + 1]?.x ?? Infinity) - x >= COUNT_ROOM && x + COUNT_ROOM < width && (
              <text x={x + 8} y={TOP - 7}>
                +{formatCount(count)}
              </text>
            )}
          </g>
        ))}
        {columns.map((c, i) =>
          c.reports > 0 ? (
            <path
              key={c.from}
              className={`trend-column${c.partial || c.ongoing ? ' is-light' : ''}${open && i === at ? ' is-chosen' : ''}`}
              d={bar(middleOf(c) - thickness(c) / 2, yOf(c.reports), thickness(c), bottom - yOf(c.reports))}
            />
          ) : null,
        )}
        {dates.map((c) => (
          <text key={c.from} className="trend-date" x={middleOf(c)} y={HEIGHT - 6} textAnchor="middle" direction={LANGUAGES[ui].dir}>
            {shortDay(ui, c.from)}
          </text>
        ))}
      </svg>
      {open && (
        <div
          className="trend-details"
          aria-hidden="true" // the slider says the same
          dir={LANGUAGES[ui].dir}
          // Under the chart, where it covers no column, and as near to its own as there is room.
          style={{ width: DETAILS, left: Math.max(0, Math.min(middleOf(column) - DETAILS / 2, width - DETAILS)) }}
        >
          <b>{formatRange(ui, column)}</b>
          {details.map((line, i) => (
            <span key={i} className={i === 0 ? 'trend-value' : undefined}>
              {line}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

function Table({ columns, title, weekly }: { columns: Column[]; title: string; weekly: boolean }) {
  const { ui, t } = useText();
  const sum = (key: 'reports' | 'articles' | 'no_event') => formatCount(columns.reduce((all, c) => all + c[key], 0));
  return (
    <div className="table-frame trend-table" role="group" aria-label={title} tabIndex={0}>
      <table>
        <thead>
          <tr>
            <th scope="col">{weekly ? t.trend.week : t.trend.day}</th>
            <th scope="col" className="number">
              {t.place.reports}
            </th>
            <th scope="col" className="number">
              {t.place.articles}
            </th>
            <th scope="col" className="number">
              {t.trend.noEventTitle}
            </th>
            <th scope="col" className="number">
              {t.trend.missingTitle}
            </th>
            <th scope="col">{t.trend.joinedTitle}</th>
          </tr>
        </thead>
        <tbody>
          {columns.map((c) => (
            <tr key={c.from}>
              <th scope="row">
                {formatRange(ui, c)}
                {notesOf(ui, c, weekly).map((note) => (
                  <span key={note} className="hint">
                    {' '}
                    {note}
                  </span>
                ))}
              </th>
              <td className="number">{formatCount(c.reports)}</td>
              <td className="number">{formatCount(c.articles)}</td>
              <td className="number">{formatCount(c.no_event)}</td>
              <td className="number">{formatCount(c.missing.length)}</td>
              <td>{namesOf(ui, c.joined)}</td>
            </tr>
          ))}
        </tbody>
        <tfoot>
          <tr>
            <th scope="row">{t.trend.total}</th>
            <td className="number">{sum('reports')}</td>
            <td className="number">{sum('articles')}</td>
            <td className="number">{sum('no_event')}</td>
            <td />
            <td />
          </tr>
        </tfoot>
      </table>
    </div>
  );
}

const joinSign = (
  <svg className="trend-join" width="10" height="9" aria-hidden="true">
    <path d={triangle(5, 8)} />
  </svg>
);

/** Source-reports over time, of one day or more. `sources` are those that the filters leave, whether or not they have Articles here. */
export function TrendChart({ days, sources, today, children }: {
  days: Day[];
  sources: Source[];
  today: string;
  /** Below all of it. */
  children?: ReactNode;
}) {
  const { t } = useText();
  const id = useId();
  const [table, setTable] = useState(false);
  const columns = useMemo(() => columnsOf(days, sources, today), [days, sources, today]);
  const weekly = byWeek(days);
  const title = weekly ? t.trend.byWeek : t.trend.byDay;
  const drawn = columns.filter((c) => c.reports > 0);
  const cut = drawn.some((c) => c.partial);
  const ongoing = drawn.some((c) => c.ongoing);
  const lighter = !ongoing ? t.trend.light.cut : cut ? t.trend.light.both : weekly ? t.trend.light.week : t.trend.light.day;
  return (
    <section className="place-section" aria-labelledby={id}>
      <div className="section-head">
        <h2 id={id}>{title}</h2>
        <button type="button" className="link" onClick={() => setTable(!table)}>
          {table ? t.trend.showChart : t.trend.showTable}
        </button>
      </div>
      {table ? (
        <Table columns={columns} title={title} weekly={weekly} />
      ) : (
        <Columns key={days[0]!.day} days={days} columns={columns} sources={sources} title={title} />
      )}
      {!table && (
        <p className="muted">
          {joinsOf(days, sources).length > 0 && (
            <>
              <Fill text={t.trend.join} values={{ join: joinSign }} />{' '}
            </>
          )}
          {columns.some((c) => c.missing.length) && (
            <>
              <Fill text={t.trend.gap} values={{ gap: <span className="key trend-key-gap" /> }} />{' '}
            </>
          )}
          {t.trend.rise}
          {(cut || ongoing) && (
            <>
              {' '}
              <Fill text={lighter} values={{ light: <span className="key trend-key-light" /> }} />
            </>
          )}
        </p>
      )}
      {children}
    </section>
  );
}

