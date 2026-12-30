import { useEffect, useMemo, useRef, useState } from 'react';
import type { Area, Meta } from '../api-types.ts';
import { areaLabel, type AreaTree, lineage, pendingIn, shownFrom } from '../areas.ts';
import { has, isAll, NO_EVENT, theOne, toggled } from '../choice.ts';
import { About } from '../components/About.tsx';
import { ArticleList } from '../components/ArticleList.tsx';
import { Header } from '../components/Header.tsx';
import { ListHead, toListTitle } from '../components/ListHead.tsx';
import { NewsLanguage } from '../components/NewsLanguage.tsx';
import { NewsKept } from '../components/NewsKept.tsx';
import { PlaceSearch } from '../components/PlaceSearch.tsx';
import { FiltersButton, Rail } from '../components/Rail.tsx';
import { SourcePopup } from '../components/SourcePopup.tsx';
import { Total } from '../components/Total.tsx';
import { dayOf, formatDay } from '../dates.ts';
import { allDays } from '../elsewhere.ts';
import { AreaLabel, Fill, UiContext, useText } from '../i18n/Fill.tsx';
import { format, formatCount, languageName, pluralForm, styleOf, textOf, type Ui } from '../i18n/text.ts';
import { asked, isPlaced, languageNames, moreInAll, offered, searchedIn, tidied, translatedInto, unplacedNames, withNews, withOnly, writtenIn, type Address } from '../languages.ts';
import { inView } from '../missing.ts';
import { Problem, useAreasAgain, stacked, useFailed, useNews, usePage, Waiting, type Go } from '../page.tsx';
import { useNow, type Loaded } from '../useData.ts';
import { clearFilters, eventBoxes, hasFilters, queryOf, type Query } from '../url-state.ts';
import { canStandOut, hrefOf, mapHref, pageOf, placeHref, placeIn, placePath } from './address.ts';
import { ComparedDays } from './Compared.tsx';
import { useMentions, usePlace, type PlaceData } from './data.ts';
import { useKept } from './kept.ts';
import { Around, EventTypes, Places, Section, Sources, Tehsils } from './sections.tsx';
import { StandOut } from './StandOut.tsx';
import { useArrival, useTogether } from './together.ts';
import { TrendChart } from './TrendChart.tsx';
import { KeepButton, YourPlaces, type Visit } from './YourPlaces.tsx';

/** The fewest Source-reports whose course over time says anything. Six columns of one don't. */
const TREND_FROM = 25;

export function PlaceApp() {
  const { address, go, switchTo, meta, tree } = usePage();
  const area = tree ? pageOf(tree, placeIn(location.pathname) ?? '') : undefined;
  const failed = useFailed(meta.error && { error: meta.error, retry: meta.retry }, !meta.error && tree !== null);
  return (
    <UiContext value={address.ui}>
      {!meta.data || !tree || failed ? (
        <>
          <Header home={mapHref(address, null)} onSwitch={switchTo} />
          <Waiting failed={failed} text={textOf(address.ui).list.loading} />
        </>
      ) : area === undefined ? (
        <>
          <Header home={mapHref(address, null)} onSwitch={switchTo} />
          <NoSuchPlace href={mapHref(address, null)} />
        </>
      ) : (
        <Page meta={meta.data} reload={meta} tree={tree} area={area} address={address} go={go} onSwitch={switchTo} />
      )}
    </UiContext>
  );
}

function NoSuchPlace({ href }: { href: string }) {
  const { t } = useText();
  useEffect(() => {
    document.title = t.pageTitle;
  }, [t]);
  return (
    <main className="waiting">
      <div>
        <h1 id="place-name" tabIndex={-1}>{t.place.unknown}</h1>
        <p>
          <a href={href}>{t.place.toMap}</a>
        </p>
      </div>
    </main>
  );
}

const nameIn = (ui: Ui, area: Area | null) => (area ? areaLabel(ui, area) : textOf(ui).pakistan);

function Page({ meta, reload, tree, area, address, go, onSwitch }: {
  meta: Meta;
  reload: Loaded<Meta>;
  tree: AreaTree;
  /** Null on Pakistan's page. */
  area: Area | null;
  address: Address;
  go: Go;
  onSwitch: (ui: Ui) => void;
}) {
  const { ui, t } = useText();
  const id = area?.id ?? null;
  // The path names the area, so the query doesn't.
  const state = useMemo(() => tidied({ ...address, area: null }, meta), [address, meta]);
  // The lower levels of Islamabad lead to its one page.
  useEffect(() => {
    if (location.pathname !== placePath(id)) history.replaceState(null, '', placePath(id) + location.search);
  }, [id]);
  useEffect(() => go(state, 'replaceState'), [state]);

  const choice = useNews(state, meta, go);
  const { news, pick: pickNews } = choice;
  const query: Query = { ...queryOf(state, news, meta), area: id };
  const today = dayOf(useNow());
  const { data, more, error: failure, loading, retry } = usePlace(query, area, today);
  const again = useAreasAgain(failure ?? more.error, id, reload);
  const error = again ? null : failure;

  const visit: Visit = useRef(null);
  const list = useRef<HTMLElement>(null);
  // Other Articles start at the top of the list. "Load more" changes no data.
  const searched = useRef(false);
  useEffect(() => {
    list.current?.scrollTo(0, 0);
    if (searched.current) list.current?.scrollIntoView(); // what is above it has another height now
    searched.current = false;
  }, [data]);

  const [filtersOpen, setFiltersOpen] = useState(false);
  const [about, setAbout] = useState(false);
  /** The Source whose popup is open. */
  const [popup, setPopup] = useState<string | null>(null);
  const popupSource = meta.sources.find((s) => s.id === popup);

  const name = nameIn(ui, area);
  useEffect(() => {
    document.title = format(t.placeTitle, { place: name });
  }, [t, name]);
  /** The name in Urdu on an English page, whose reader hasn't loaded the Urdu texts, and in English on the others. */
  const other = ui === 'en' ? 'ur' : 'en';
  const otherName = other === 'en' ? nameIn('en', area) : area ? area.names?.ur : 'پاکستان';
  const placeName = area ? <AreaLabel area={area} /> : t.pakistan;
  const linkTo = (place: string | null) => hrefOf(tree, state, place);
  const updating = loading && data !== null;
  const { placed } = asked(meta, (data ?? { query }).query);
  const tehsil = area?.level === 4 ? area : null;
  const written = writtenIn(meta, (data ?? { query }).query);
  /** Of this news nothing can be listed for the area or the search, however many days are asked for. */
  const asking = (data ?? { query }).query;
  const headlines = searchedIn(meta, asking);
  const never = (Boolean(asking.q || asking.subject) && !headlines.any) || (area !== null && (!placed || (tehsil !== null && !shownFrom([tehsil], written).length)));
  const counted = data && placed && !(tehsil && !data.counts.total.articles) ? data.counts : null; // else there is nothing to count
  const yours = !area && canStandOut(state);
  const standOut = !tehsil && canStandOut(state);
  const kept = useKept(tree);
  const { waiting, arrived } = useTogether({ figures: true, yours: yours && Boolean(kept?.length), standOut });
  useArrival(data !== null || error !== null, () => arrived('figures'));
  /** For a button that goes when it is pressed. */
  const toName = () => document.getElementById('place-name')?.focus();

  return (
    <>
      <Header
        home={mapHref(state, null)}
        onSwitch={onSwitch}
        onAbout={() => setAbout(true)}
        news={<NewsLanguage meta={meta} news={news} onPick={pickNews} />}
        search={
          <PlaceSearch
            tree={tree}
            q={state.q}
            subject={state.subject}
            subjects={offered(state, meta)}
            onSelect={(found) => location.assign(linkTo(found))}
            onSearch={(words) => {
              go({ ...state, ...words });
              if (!(words.q || words.subject) || !stacked()) return;
              toListTitle(); // which also puts a phone's keyboard away
              list.current?.scrollIntoView();
              searched.current = words.q !== state.q || words.subject !== state.subject;
            }}
          />
        }
        filters={<FiltersButton state={state} open={filtersOpen} onToggle={() => setFiltersOpen((open) => !open)} />}
      />
      <main className={`place-layout${waiting ? ' is-waiting' : ''}`}>
        <Rail
          open={filtersOpen}
          total={data && !loading ? data.page.total : null}
          onClose={() => {
            setFiltersOpen(false);
            toName();
          }}
          meta={meta}
          state={state}
          news={news}
          onChange={(patch) => go({ ...state, ...patch })}
          onPickNews={pickNews}
          onOpenSource={setPopup}
        />

        <div className="place-page">
          <div className="place-head">
            <div className="place-names">
              <h1 id="place-name" tabIndex={-1}>
                {placeName}
              </h1>
              {otherName && <p {...styleOf(other)}>{otherName}</p>}
            </div>
            <div className="crumbs">
              {area && (
                <nav aria-label={t.breadcrumb}>
                  <ol className="breadcrumb">
                    {[null, ...lineage(tree, area.id).slice(0, -1)].map((above) => (
                      <li key={above?.id ?? 'pakistan'}>
                        <a href={linkTo(above?.id ?? null)}>{above ? <AreaLabel area={above} /> : t.pakistan}</a>
                      </li>
                    ))}
                  </ol>
                </nav>
              )}
              <a href={mapHref(state, id)}>{t.place.showOnMap}</a>
              {id && <KeepButton key={id} tree={tree} id={id} />}
            </div>
            <p className="totals" aria-live="polite">
              {data ? (
                <Total meta={meta} query={data.query} tally={data.counts.total} notPlaced={data.counts.not_placed ?? 0} />
              ) : error ? (
                t.countsMissing
              ) : (
                t.countsLoading
              )}
              {updating && <span className="updating">{t.updating}</span>}
            </p>
            {area && data?.above && placed && (
              <Around meta={meta} tree={tree} area={area} query={data.query} above={data.above} hrefOf={linkTo} />
            )}
            {area &&
              pendingIn(tree, area.id).map((one) => (
                <p key={one.id} className="muted">
                  <Fill
                    text={t.place.pending}
                    values={{
                      place: <AreaLabel area={{ ...one, parent: null }} />,
                      text: (
                        <a href={one.source} target="_blank" rel="noopener noreferrer">
                          {format(t.place.official, { day: formatDay(ui, one.named_on) })}
                        </a>
                      ),
                    }}
                  />
                </p>
              ))}
            <NewsKept news={choice} onPicked={toName} />
          </div>
          {yours && (
            <YourPlaces meta={meta} reload={reload} tree={tree} state={state} today={today} visit={visit} onArrival={() => arrived('yours')} />
          )}
          {standOut && (
            <StandOut meta={meta} tree={tree} area={area} state={state} to={query.to} today={today} onArrival={() => arrived('standOut')} />
          )}
          {error && (
            <Problem
              error={error}
              onRetry={() => {
                retry();
                toName();
              }}
              onClear={
                hasFilters(state)
                  ? () => {
                      go(clearFilters(state));
                      toName();
                    }
                  : undefined
              }
            />
          )}
          {/* Empty with an Event type chosen, it still has the link to the others. */}
          {counted && (counted.by_event.length > 0 || !isAll(state.events)) && (
            <div className={updating ? 'is-updating' : undefined} aria-busy={loading}>
              <EventTypes
                meta={meta}
                events={counted.by_event}
                change={data!.change}
                dated={counted.total.reports < TREND_FROM}
                chosen={state.events}
                onChoose={(events) => go({ ...state, events })}
                hrefOf={(events) => placeHref({ ...state, events }, id)}
              />
            </div>
          )}
        </div>

        {!error && (
          <section ref={list} className={`list${updating ? ' is-updating' : ''}`} aria-labelledby="list-title" aria-busy={loading}>
            <ListHead
              list={data && { query: data.query, total: data.page.total }}
              loading={loading}
              of={area ? 'inArea' : 'home'}
              place={placeName}
              searched={languageNames(ui, headlines.languages, 'or')}
              language={asking.lang && !translatedInto(meta, asking.lang) ? languageName(ui, asking.lang) : undefined}
              eventsOnly={!has(state.events, NO_EVENT)}
              onEventsOnly={placed && !state.events.only ? () => go({ ...state, events: toggled(state.events, NO_EVENT, eventBoxes(meta)) }) : undefined}
              onAllLanguages={
                moreInAll(state, news, meta)
                  ? { query: { ...queryOf(withNews(state, 'all', meta), 'all', meta), area: id }, onClick: () => pickNews('all', true) }
                  : undefined
              }
              onAllDays={
                never ? undefined : { query: { ...queryOf(allDays(state), news, meta), area: id }, onClick: () => go(allDays(state)) }
              }
              onClear={hasFilters(state) ? () => go(clearFilters(state)) : undefined}
            />
            {!data ? (
              <p className="list-message" role="status">
                {t.list.loading}
              </p>
            ) : data.page.total > 0 ? (
              <ArticleList
                meta={meta}
                tree={tree}
                items={more.items}
                query={data.query}
                next={more.next}
                loadingMore={more.loading}
                moreError={more.error}
                onMore={more.loadMore}
                hrefOf={linkTo}
              />
            ) : !placed && (area || data.query.events.only) ? (
              <p className="list-message">
                <Fill text={t.listedOnly.about} values={{ language: unplacedNames(ui, meta, data.query) }} />
              </p>
            ) : tehsil ? (
              <p className="list-message">
                {shownFrom([tehsil], written).length ? (
                  t.place.tehsils.none
                ) : (
                  <Fill text={t.list.districtOnly} values={{ language: languageNames(ui, written) }} />
                )}
              </p>
            ) : null}
          </section>
        )}

        <div className={`place-rest${updating ? ' is-updating' : ''}`} aria-busy={loading}>
          {data && counted && (
            <>
              <Trend meta={meta} data={data} />
              {area?.level === 3 && (
                <Tehsils meta={meta} tree={tree} district={area} query={data.query} counts={counted} hrefOf={linkTo} />
              )}
              <Places
                meta={meta}
                tree={tree}
                area={area}
                query={data.query}
                counts={counted}
                change={data.change}
                level={state.level}
                onLevel={(level) => go({ ...state, level })}
                hrefOf={linkTo}
              />
              {counted.by_source.length > 0 && <Sources meta={meta} query={data.query} tallies={counted.by_source} onOpen={setPopup} />}
              {/* Not for a tehsil: the names of places that an Article mentions aren't checked at that level. */}
              {id && !tehsil && <Mentioned query={{ ...query, area: id }} today={today} meta={meta} tree={tree} hrefOf={linkTo} />}
            </>
          )}
        </div>
      </main>
      {about && (
        <About meta={meta} query={query} hrefOf={(special) => mapHref(state, special)} onClose={() => setAbout(false)} />
      )}
      {popupSource && (
        <SourcePopup
          source={popupSource}
          tally={null} // the popup's figures are of the whole country, and the table has those of the place
          unplaced={!isPlaced(meta, popupSource.lang)}
          only={theOne(state.sources) === popup}
          onOnly={(source) => go(withOnly(state, source, meta))}
          onClose={() => setPopup(null)}
        />
      )}
    </>
  );
}

interface ListProps {
  meta: Meta;
  tree: AreaTree;
  hrefOf: (area: string) => string;
}

function Trend({ meta, data: { counts, days, query, today, change } }: { meta: Meta; data: PlaceData }) {
  // The others are in no count, so they neither join it nor are missing from it.
  const sources = useMemo(
    () => inView(meta, query, query.lang ?? 'all').filter((s) => isPlaced(meta, s.lang)),
    [meta, query],
  );
  // Before and after the days whose headlines were translated there is nothing to count, which isn't a count of zero.
  const shown = useMemo(() => {
    const window = translatedInto(meta, query.lang);
    return window ? days.filter(({ day }) => day >= window.from && day <= window.to) : days;
  }, [meta, query, days]);
  if (counts.total.reports < TREND_FROM || !shown.length) return null;
  return (
    <TrendChart days={shown} sources={sources} today={today}>
      {change && <ComparedDays change={change} />}
    </TrendChart>
  );
}

/** Articles that name the place and are counted elsewhere, foreign news included. */
function Mentioned({ query, today, ...list }: ListProps & { query: Query & { area: string }; today: string }) {
  const { t } = useText();
  const { data, more, error, loading, retry } = useMentions(query, today);
  const heading = useRef<HTMLHeadingElement>(null);
  return (
    <Section title={t.place.mentioned.title} heading={heading}>
      {error ? (
        <Problem
          error={error}
          onRetry={() => {
            retry();
            heading.current?.focus(); // the button is about to go
          }}
        />
      ) : !data ? (
        <p role="status">{t.list.loading}</p>
      ) : !data.page.total ? (
        <p className={`muted${loading ? ' is-updating' : ''}`}>{t.place.mentioned.none}</p>
      ) : (
        <div className={loading ? 'is-updating' : undefined} aria-busy={loading}>
          <p>
            <Fill
              text={pluralForm(t.place.mentioned.count, data.page.total)}
              values={{ n: <b>{formatCount(data.page.total)}</b> }}
            />
          </p>
          <ArticleList
            {...list}
            items={more.items}
            query={query}
            next={more.next}
            loadingMore={more.loading}
            moreError={more.error}
            onMore={more.loadMore}
            moreText={t.place.mentioned.more}
          />
        </div>
      )}
    </Section>
  );
}
