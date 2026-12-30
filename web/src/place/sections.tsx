// The lists of a place page that are read from its counts.

import { useId, useRef, type ReactNode, type Ref } from 'react';
import type { Area, Change, Counts, IdTally, Meta, Pair, Part, Tally } from '../api-types.ts';
import { childrenOf, hasTehsils, isTerminal, shownFrom, type AreaTree } from '../areas.ts';
import { ALL, isAll, only, theOne, type Choice } from '../choice.ts';
import { EventSymbol } from '../components/EventSymbol.tsx';
import { SourceName } from '../components/SourceName.tsx';
import { SourceButton } from '../components/SourcePopup.tsx';
import { largestFirst } from '../events.ts';
import { AreaLabel, Fill, Name, useText } from '../i18n/Fill.tsx';
import { format, formatCount, languageName, listOf, nameOf, pluralForm } from '../i18n/text.ts';
import { languageNames, translatedInto, writtenIn } from '../languages.ts';
import { useTehsils } from '../useData.ts';
import type { Query, ViewState } from '../url-state.ts';
import { inPage } from './address.ts';
import { Arrow, ComparedDays } from './Compared.tsx';
import { Districts, MostReported } from './Districts.tsx';
import { placesCsv, placesFile, rowsOf, save } from './file.ts';

export function Section({ title, action, heading, children }: {
  title: ReactNode;
  /** At the other end of the heading's line. */
  action?: ReactNode;
  /** Of a section that can take the focus. */
  heading?: Ref<HTMLHeadingElement>;
  children: ReactNode;
}) {
  const id = useId();
  return (
    <section className="place-section" aria-labelledby={id}>
      <div className="section-head">
        <h2 id={id} ref={heading} tabIndex={heading ? -1 : undefined}>
          {title}
        </h2>
        {action}
      </div>
      {children}
    </section>
  );
}

/** Each name filters the page by that Event type. */
export function EventTypes({ meta, events, change, dated, chosen, onChoose, hrefOf }: {
  meta: Meta;
  events: IdTally[];
  change: Change | null;
  /** Whether to say here which days are compared, because there is no trend to say it under. */
  dated: boolean;
  /** The filter. */
  chosen: Choice;
  onChoose: (events: Choice) => void;
  /** The address of the page with that filter. */
  hrefOf: (events: Choice) => string;
}) {
  const { t } = useText();
  const heading = useRef<HTMLHeadingElement>(null);
  const shown = largestFirst(events);
  const most = Math.max(...shown.map((e) => e.reports));
  const names = new Map(meta.event_types.map((e) => [e.id, e]));
  return (
    <Section
      title={t.place.events}
      heading={heading}
      action={
        !isAll(chosen) && (
          <a
            href={hrefOf(ALL)}
            onClick={inPage(() => {
              onChoose(ALL);
              (shown.length ? heading.current : document.getElementById('place-name'))?.focus(); // the link is about to go, and an empty section too
            })}
          >
            {t.place.allEvents}
          </a>
        )
      }
    >
      {!shown.length && <p className="muted">{t.place.noReports}</p>}
      <ul className={change ? 'bars is-compared' : 'bars'}>
        {shown.map(({ id, reports }) => (
          <li key={id}>
            <span className="tag">
              <EventSymbol id={id} />
              <a
                href={hrefOf(only(id))}
                onClick={inPage(() => onChoose(only(id)))}
                aria-current={theOne(chosen) === id ? 'true' : undefined}
              >
                <Name of={names.get(id) ?? { id, name: id }} />
              </a>
            </span>{' '}
            <span className="bar">
              <span style={{ width: `calc((100% - 6ch) * ${reports / most})` }} />
              <b>{formatCount(reports)}</b>
            </span>
            <Against pair={change?.by_event.find((e) => e.id === id)} beside={reports} />
          </li>
        ))}
      </ul>
      {change && dated && <ComparedDays change={change} />}
    </Section>
  );
}

/** The two numbers of a comparison. The first is left out where it is the number beside it, which is often of other days and Sources. */
function Against({ pair, beside }: { pair: Pair | undefined; beside: number }) {
  const { t } = useText();
  if (!pair || (!pair.now && !pair.before)) return null;
  const { now, before } = pair;
  return (
    <span className="compared">
      {' '}
      <Arrow now={now} before={before} />
      {format(now === beside ? t.place.change.before : t.place.change.pair, { now: formatCount(now), before: formatCount(before) })}
    </span>
  );
}

const byReports = (a: Part, b: Part) => b.reports - a.reports || b.articles - a.articles;

/** The child areas, and in a sentence what is counted in the area only; or, if asked for, every district. */
export function Places({ meta, tree, area, query, counts, change, level, onLevel, hrefOf }: {
  meta: Meta;
  tree: AreaTree;
  area: Area | null;
  query: Query;
  counts: Counts;
  change: Change | null;
  level: ViewState['level'];
  onLevel: (level: ViewState['level']) => void;
  hrefOf: (id: string | null) => string;
}) {
  const { t } = useText();
  const n = (count: number) => formatCount(count);

  // `Tehsils` has those of a district. Islamabad's lower levels only repeat it.
  if (area && (area.level >= 3 || isTerminal(tree, area.id))) return null;

  const name = area ? <AreaLabel area={area} /> : t.pakistan;
  const sum = (tallies: Tally[]) => tallies.reduce((all, { reports }) => all + reports, 0);
  // On Pakistan's page these are the special values, which About tells apart.
  const rest = area ? counts.not_specified.reports : sum(counts.specials);
  const title = <Fill text={t.place.inside} values={{ place: name }} />;
  const oneEvent = theOne(query.events) !== null; // then it is the most reported everywhere
  // The children of a division are its districts.
  const choice = (!area || area.level === 1) && (
    <div className="switch" role="group" aria-label={t.place.districts.choose}>
      {([null, 'district'] as const).map((one) => (
        <button key={one} type="button" aria-pressed={level === one} onClick={() => onLevel(one)}>
          {one ? t.place.districts.districts : area ? t.place.districts.divisions : t.place.districts.provinces}
        </button>
      ))}
    </div>
  );
  const districts = Boolean(choice) && level === 'district';
  const inside = districts || area?.level === 2 ? 'districts' : area ? 'divisions' : 'provinces';
  const file = (
    <button
      type="button"
      className="link"
      aria-label={t.place.districts.download}
      title={t.place.districts.download}
      onClick={() => save(placesFile(meta, query, area, inside), placesCsv(tree, meta, query, rowsOf(tree, counts, area, districts), counts))}
    >
      <bdi lang="en">CSV</bdi>
    </button>
  );
  if (districts) {
    return (
      <Section title={title} action={file}>
        {choice}
        <Districts meta={meta} tree={tree} province={area} query={query} counts={counts} change={change} hrefOf={hrefOf} />
      </Section>
    );
  }
  return (
    <Section title={title} action={file}>
      {choice}
      <div className="table-frame">
        <table>
          <thead>
            <tr>
              <th scope="col">{t.place.area}</th>
              <th scope="col" className="number">
                {t.place.reports}
              </th>
              <th scope="col" className="number">
                {t.place.articles}
              </th>
              {!oneEvent && <th scope="col">{t.place.mostReported}</th>}
            </tr>
          </thead>
          <tbody>
            {counts.parts.toSorted(byReports).map((part) => {
              return (
                <tr key={part.id}>
                  <th scope="row">
                    <a href={hrefOf(part.id)}>
                      <AreaLabel area={tree.byId.get(part.id)!} />
                    </a>
                  </th>
                  <td className="number">{n(part.reports)}</td>
                  <td className="number">{n(part.articles)}</td>
                  {!oneEvent && (
                    <td>
                      <MostReported meta={meta} events={part.by_event} />
                    </td>
                  )}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {rest > 0 && (
        <p>
          <Fill
            text={pluralForm(t.place.rest[(area?.level ?? 0) as 0 | 1 | 2], rest)}
            values={{ n: n(rest), place: name }}
          />
        </p>
      )}
    </Section>
  );
}

/** A district's tehsils: those with Articles in a table, and in sentences why the others have none. */
export function Tehsils({ meta, tree, district, query, counts, hrefOf }: {
  meta: Meta;
  tree: AreaTree;
  district: Area;
  query: Query;
  counts: Counts;
  hrefOf: (id: string) => string;
}) {
  const { ui, t } = useText();
  const on = hasTehsils(tree);
  const all = (useTehsils(on)?.all.features ?? []).map((f) => f.properties).filter((of) => of.parent === district.id);
  const offered = childrenOf(tree, district.id);
  const place = <AreaLabel area={district} />;
  if (!on || (!offered.length && all.length < 2)) return null;
  if (!offered.length) {
    return (
      <Section title={<Fill text={t.place.inside} values={{ place }} />}>
        <p>
          <Fill text={t.place.tehsils.notSplit} values={{ place }} />
        </p>
      </Section>
    );
  }

  const written = writtenIn(meta, query);
  const from = shownFrom(offered, written);
  const others = written.filter((lang) => !from.includes(lang));
  const parts = counts.parts.filter((part) => part.articles && tree.byId.has(part.id)).toSorted(byReports);
  const without = offered.filter((tehsil) => shownFrom([tehsil], from).length && !parts.some((part) => part.id === tehsil.id));
  const sameName = all.find((of) => of.name === district.name && !tree.byId.has(of.id));
  const inCity = all.filter((of) => of.name.startsWith(`${district.name} `)).length > 1;
  const row = (id: string, name: ReactNode, { reports, articles }: Tally) => (
    <tr key={id}>
      <th scope="row">{name}</th>
      <td className="number">{formatCount(reports)}</td>
      <td className="number">{formatCount(articles)}</td>
    </tr>
  );
  return (
    <Section title={<Fill text={t.place.inside} values={{ place }} />}>
      {parts.length > 0 && (
        <div className="table-frame">
          <table>
            <thead>
              <tr>
                <th scope="col">{t.place.area}</th>
                <th scope="col" className="number">
                  {t.place.reports}
                </th>
                <th scope="col" className="number">
                  {t.place.articles}
                </th>
              </tr>
            </thead>
            <tbody>
              {row('only', t.place.tehsils.only, counts.not_specified)}
              {parts.map((part) =>
                row(
                  part.id,
                  <a href={hrefOf(part.id)}>
                    <AreaLabel area={tree.byId.get(part.id)!} />
                  </a>,
                  part,
                ),
              )}
            </tbody>
            <tfoot>{row('total', t.trend.total, counts.total)}</tfoot>
          </table>
        </div>
      )}
      {without.length > 0 && (
        <p>
          <Fill
            text={t.place.tehsils.without}
            // Isolated, or English names among others would change the order of the list.
            values={{ names: listOf(ui, without.map((tehsil) => `\u2068${nameOf(ui, tehsil)}\u2069`)) }}
          />
        </p>
      )}
      {sameName && (
        <p>
          <Fill
            text={t.place.tehsils.sameName}
            values={{
              tehsil: <Fill text={t.areaLabel[4]} values={{ name: <Name of={sameName} /> }} />,
              name: <Name of={district} />,
            }}
          />
        </p>
      )}
      {inCity && (
        <p>
          <Fill text={t.place.tehsils.bareName} values={{ name: <Name of={district} /> }} />
        </p>
      )}
      {others.length > 0 && (
        <p>
          <Fill text={t.list.districtOnly} values={{ language: languageNames(ui, others) }} />
        </p>
      )}
    </Section>
  );
}

/** Below the total of a district or tehsil: what may be about it but is counted in the area around it. */
export function Around({ meta, tree, area, query, above, hrefOf }: {
  meta: Meta;
  tree: AreaTree;
  area: Area;
  query: Query;
  /** The counts of the area around it. */
  above: Counts;
  hrefOf: (id: string) => string;
}) {
  const { ui, t } = useText();
  const tehsil = area.level === 4;
  const written = writtenIn(meta, query);
  const from = tehsil ? shownFrom([area], written) : written;
  if (!from.length) return null; // the list says why it is empty
  const others = written.filter((lang) => !from.includes(lang));
  const { reports } = above.not_specified;
  const place = (
    <a href={hrefOf(above.area!)}>
      <AreaLabel area={tree.byId.get(above.area!)!} />
    </a>
  );
  return (
    <>
      {reports > 0 && (
        <p>
          <Fill text={pluralForm(tehsil ? t.place.tehsils.around : t.place.around, reports)} values={{ n: formatCount(reports), place }} />
        </p>
      )}
      {others.length > 0 && (
        <p>
          <Fill text={t.list.districtOnly} values={{ language: languageNames(ui, others) }} />
        </p>
      )}
    </>
  );
}

export function Sources({ meta, query, tallies, onOpen }: {
  meta: Meta;
  query: Query;
  tallies: IdTally[];
  onOpen: (id: string) => void;
}) {
  const { ui, t } = useText();
  const severalLanguages = !query.lang || translatedInto(meta, query.lang);
  const sources = new Map(meta.sources.map((s) => [s.id, s]));
  return (
    <Section title={t.place.sources}>
      <div className="table-frame">
        <table>
          <thead>
            <tr>
              <th scope="col">{t.filters.source}</th>
              {severalLanguages && <th scope="col">{t.place.language}</th>}
              <th scope="col" className="number">
                {t.place.reports}
              </th>
              <th scope="col" className="number">
                {t.place.articles}
              </th>
            </tr>
          </thead>
          <tbody>
            {tallies.map(({ id, reports, articles }) => {
              const source = sources.get(id);
              return (
                <tr key={id}>
                  <th scope="row">
                    {source ? <SourceButton source={source} onOpen={onOpen} /> : <SourceName source={{ id, name: id }} />}
                  </th>
                  {severalLanguages && <td>{source && languageName(ui, source.lang)}</td>}
                  <td className="number">{formatCount(reports)}</td>
                  <td className="number">{formatCount(articles)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </Section>
  );
}
