import { useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import type { Area, Change, Counts, EventTally, Meta, Pair } from '../api-types.ts';
import type { AreaTree } from '../areas.ts';
import { theOne } from '../choice.ts';
import { EventSymbol } from '../components/EventSymbol.tsx';
import { leading } from '../events.ts';
import { AreaLabel, Fill, Name, useText } from '../i18n/Fill.tsx';
import { byName, format, formatCount, pluralForm } from '../i18n/text.ts';
import type { Query } from '../url-state.ts';
import { Arrow } from './Compared.tsx';
import { districtPairs, districtRows, withoutReports, type DistrictRow } from './districts.ts';

/** How many rows the table starts with, on a phone and elsewhere. */
const rowsAtFirst = () => (matchMedia('(max-width: 480px)').matches ? 10 : 25);
/** Of the districts without a Source-report, how many are named unasked. */
const NAMED = 40;

export function MostReported({ meta, events }: { meta: Meta; events: EventTally[] }) {
  const top = leading(events);
  const event = top && meta.event_types.find((e) => e.id === top.id);
  return (
    event && (
      <span className="tag">
        <EventSymbol id={event.id} />
        <Name of={event} />
      </span>
    )
  );
}

/** With the number of the chosen days below, where it isn't the one in the column before. */
function BeforeCell({ pair: { now, before }, beside }: { pair: Omit<Pair, 'id'>; beside: number }) {
  const { t } = useText();
  return (
    <td className="number">
      <span className="nowrap">
        <Arrow now={now} before={before} />
        {formatCount(before)}
      </span>
      {now !== beside && <span className="compared">{format(t.place.change.now, { now: formatCount(now) })}</span>}
    </td>
  );
}

/** Every district of the country or of a province: those with Source-reports in a table, the others by name below it. */
export function Districts({ meta, tree, province, query, counts, change, hrefOf }: {
  meta: Meta;
  tree: AreaTree;
  /** Null on Pakistan's page. */
  province: Area | null;
  query: Query;
  counts: Counts;
  change: Change | null;
  hrefOf: (id: string) => string;
}) {
  const { ui, t } = useText();
  const texts = t.place.districts;
  const [sort, setSort] = useState<'reports' | 'change' | 'name'>('reports');
  const [first] = useState(rowsAtFirst);
  const [all, setAll] = useState(false);
  const [named, setNamed] = useState(false);
  const body = useRef<HTMLTableSectionElement>(null);
  const list = useRef<HTMLParagraphElement>(null);

  const every = districtRows(tree, counts, province);
  const rows = every.filter((row) => row.reports > 0);
  const pairs = change && districtPairs(tree, change.areas, province);
  const difference = ({ area }: DistrictRow) => pairs!.get(area.id)!.now - pairs!.get(area.id)!.before;
  const by = sort === 'change' && !pairs ? 'reports' : sort; // other filters can leave nothing to compare
  const inOrder =
    by === 'name'
      ? byName(ui, rows.map((row) => ({ ...row.area, row }))).map(({ row }) => row)
      : by === 'change'
        ? rows.toSorted((a, b) => difference(b) - difference(a)) // the largest rise first
        : rows;
  const without = byName(ui, withoutReports(tree, every));
  const inTable = rows.reduce((sum, row) => sum + row.reports, 0);
  const oneEvent = theOne(query.events) !== null; // then it is the most reported everywhere

  const heading = (order: typeof sort, name: string, title?: string) => (
    <button type="button" className="sort" title={title} onClick={() => setSort(order)}>
      {name}
      <span aria-hidden="true">{by === order ? (order === 'name' ? ' ▲' : ' ▼') : ''}</span>
    </button>
  );
  const nameOf = ({ area, noDistrict }: DistrictRow) => {
    const link = (
      <a href={hrefOf(area.id)}>
        <Name of={area} />
      </a>
    );
    return noDistrict ? <Fill text={texts.noDistrict} values={{ name: link }} /> : link;
  };

  return (
    <>
      {rows.length === 0 ? (
        <p className="muted">{t.place.noReports}</p>
      ) : (
        <>
          <p>
            <Fill
              text={pluralForm(texts.inTable, inTable)}
              values={{ n: formatCount(inTable), all: formatCount(counts.total.reports) }}
            />{' '}
            {inTable < counts.total.reports &&
              (province ? <Fill text={texts.othersIn} values={{ place: <AreaLabel area={province} /> }} /> : texts.others)}
          </p>
          <div className="table-frame">
            <table>
              <thead>
                <tr>
                  <th scope="col" aria-sort={by === 'name' ? 'ascending' : undefined}>
                    {heading('name', t.place.area)}
                  </th>
                  {!province && (
                    <th scope="col" className="if-wide">
                      {texts.province}
                    </th>
                  )}
                  <th scope="col" className="number" aria-sort={by === 'reports' ? 'descending' : undefined}>
                    {heading('reports', t.place.reports)}
                  </th>
                  {pairs && (
                    <th scope="col" className="number" aria-sort={by === 'change' ? 'descending' : undefined}>
                      {heading('change', t.place.change.column, t.place.change.sort)}
                    </th>
                  )}
                  <th scope="col" className="number if-wide">
                    {t.place.articles}
                  </th>
                  {!oneEvent && <th scope="col">{t.place.mostReported}</th>}
                </tr>
              </thead>
              <tbody ref={body}>
                {inOrder.slice(0, all ? undefined : first).map((row) => (
                  <tr key={row.area.id}>
                    <th scope="row">
                      {nameOf(row)}
                      {!province && row.province !== row.area && (
                        <span className="if-narrow">
                          <Name of={row.province} />
                        </span>
                      )}
                    </th>
                    {!province && (
                      <td className="if-wide">
                        <Name of={row.province} />
                      </td>
                    )}
                    <td className="number">{formatCount(row.reports)}</td>
                    {pairs && <BeforeCell pair={pairs.get(row.area.id)!} beside={row.reports} />}
                    <td className="number if-wide">{formatCount(row.articles)}</td>
                    {!oneEvent && (
                      <td>
                        <MostReported meta={meta} events={row.by_event} />
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!all && rows.length > first && (
            <button
              type="button"
              className="button more-rows"
              onClick={() => {
                flushSync(() => setAll(true));
                body.current!.querySelectorAll('a')[first]!.focus(); // the button is gone
              }}
            >
              <Fill text={texts.showAll} values={{ n: formatCount(rows.length) }} />
            </button>
          )}
        </>
      )}
      {without.length > 0 && (
        <p ref={list} className="without">
          {named || without.length <= NAMED ? (
            <>
              <Fill
                text={pluralForm(texts.without, without.length)}
                values={{
                  n: formatCount(without.length),
                  names: without.map((area, i) => (
                    <span key={area.id}>
                      {i > 0 && t.comma}
                      <a href={hrefOf(area.id)}>
                        <Name of={area} />
                      </a>
                    </span>
                  )),
                }}
              />{' '}
              {texts.notNothing}
            </>
          ) : (
            <>
              <Fill text={texts.withoutMany} values={{ n: formatCount(without.length) }} /> {texts.notNothing}{' '}
              <button
                type="button"
                className="link"
                onClick={() => {
                  flushSync(() => setNamed(true));
                  list.current!.querySelector('a')!.focus(); // the button is gone
                }}
              >
                {texts.nameThem}
              </button>
            </>
          )}
        </p>
      )}
    </>
  );
}
