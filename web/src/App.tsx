import { useEffect, useMemo, useRef, useState } from 'react';
import { areaLabel, NONE, placeFor, selectedTally, shownFrom, type AreaTree, type Place } from './areas.ts';
import { has, NO_EVENT, theOne, toggled } from './choice.ts';
import type { Meta } from './api-types.ts';
import { About } from './components/About.tsx';
import { ArticleList } from './components/ArticleList.tsx';
import { ScrollCue } from './components/ScrollCue.tsx';
import { Share } from './components/Share.tsx';
import { Header } from './components/Header.tsx';
import { ListHead, toListTitle } from './components/ListHead.tsx';
import { Breadcrumb } from './components/Navigation.tsx';
import { NewsLanguage } from './components/NewsLanguage.tsx';
import { NewsKept } from './components/NewsKept.tsx';
import { PlaceSearch } from './components/PlaceSearch.tsx';
import { FiltersButton, Rail } from './components/Rail.tsx';
import { SourcePopup } from './components/SourcePopup.tsx';
import { Total } from './components/Total.tsx';
import { YoursLink } from './components/YoursLink.tsx';
import { dayOf } from './dates.ts';
import { allDays } from './elsewhere.ts';
import type { Bounds } from './geometry.ts';
import { AreaLabel, Fill, Name, UiContext, useText } from './i18n/Fill.tsx';
import { format, languageName, nameOf, plural, type Ui } from './i18n/text.ts';
import { asked, isPlaced, languageNames, moreInAll, offered, searchedIn, tidied, translatedInto, withNews, withOnly, writtenIn, type Address } from './languages.ts';
import { MapArea } from './map/MapArea.tsx';
import { Problem, useAreasAgain, stacked, useFailed, useNews, usePage, Waiting, type Go } from './page.tsx';
import { canStandOut, mapHref, placeHref } from './place/address.ts';
import { useKept } from './place/kept.ts';
import { shareHref, viewIn } from './share.ts';
import { countsKey, moreArticles, useMore, useNewArticles, useSnapshot, type Loaded } from './useData.ts';
import { clearFilters, eventBoxes, hasFilters, queryOf, toParams, type Filters, type Query } from './url-state.ts';

export function App() {
  const { address, go, switchTo, meta, tree } = usePage();
  const { ui } = address;
  const [start] = useState(() => viewIn(location.search)); // before the address is written again without it
  const failed = useFailed(meta.error && { error: meta.error, retry: meta.retry }, !meta.error && tree !== null);
  return (
    <UiContext value={ui}>
      {failed || !meta.data || !tree ? (
        <>
          <Header onSwitch={switchTo} />
          <Waiting failed={failed} />
        </>
      ) : (
        <Home meta={meta.data} reload={meta} tree={tree} address={address} go={go} start={start} onSwitch={switchTo} />
      )}
    </UiContext>
  );
}

function Home({ meta, reload, tree, address, go, start, onSwitch }: {
  meta: Meta;
  reload: Loaded<Meta>;
  tree: AreaTree;
  address: Address;
  go: Go;
  /** Where the map opens, from a link that somebody shared. */
  start: Bounds | null;
  onSwitch: (ui: Ui) => void;
}) {
  const { ui, t } = useText();
  const state = useMemo(() => {
    const known = tidied(address, meta);
    const place = placeFor(tree, known.area);
    return { ...known, area: place.area?.id ?? place.special, level: null };
  }, [address, meta, tree]);
  // Tidy unknown values and skipped levels out of the address.
  useEffect(() => go(state, 'replaceState'), [state]);

  const choice = useNews(state, meta, go);
  const { news, pick: pickNews } = choice;

  const [visit, setVisit] = useState(0);
  const viewOf = (area: string | null) => `${area ?? ''} ${visit}`;
  /** What the map last showed, and the choice of area and visit that it was showing. `at` is null where the reader hasn't moved it. */
  const [view, setView] = useState<{ of: string; areas: string[] | null; at: Bounds | null }>({ of: viewOf(state.area), areas: null, at: start });
  const query = queryOf(state, news, meta);
  // Special values are nowhere on the map, nor is news that no model places, so a list of those doesn't follow it.
  const inView = (query: Query): Query => {
    const onMap = placeFor(tree, state.area).special === null && asked(meta, query).placed;
    return { ...query, within: onMap && view.of === viewOf(state.area) ? view.areas : null };
  };
  const seen = view.of === viewOf(state.area) ? view : null;
  const follow = (areas: string[] | null, left: boolean, at: Bounds | null = null) => {
    const area = left ? null : state.area;
    const now = { of: viewOf(area), areas, at };
    setView((old) => (JSON.stringify(old) === JSON.stringify(now) ? old : now));
    if (left) go({ ...state, area }, 'replaceState');
  };

  const viewed = inView(query);
  const snapshot = useSnapshot(viewed, tree);
  const { country } = snapshot;
  const data = snapshot.error ? null : snapshot.data;
  const more = useMore(data, moreArticles);
  const again = useAreasAgain(snapshot.error ?? more.error, state.area, reload);
  const error = again ? null : snapshot.error;
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [about, setAbout] = useState(false);
  /** The Source whose popup is open. */
  const [popup, setPopup] = useState<string | null>(null);
  const popupSource = meta.sources.find((s) => s.id === popup);

  const kept = useKept(tree);
  const list = useRef<HTMLElement>(null);
  const stage = useRef<HTMLElement>(null);
  const shown = data ? toParams(data.query).toString() : null;
  useEffect(() => {
    if (shown !== null) list.current?.scrollTo(0, 0);
  }, [shown]);

  const select = (area: string | null) => {
    go({ ...state, area });
    setVisit((n) => n + 1);
  };
  // From the search or an Article, which in the one-column layout can be far from the map and totals.
  const choose = (area: string) => {
    select(placeFor(tree, area).area?.id ?? area);
    if (!stacked()) return;
    stage.current?.focus({ preventScroll: true }); // also puts a phone's keyboard away
    stage.current?.scrollIntoView();
  };

  const search = (words: Pick<Filters, 'q' | 'subject'>) => {
    go({ ...state, ...words });
    if (!(words.q || words.subject) || !stacked()) return;
    toListTitle();
    list.current?.scrollIntoView();
  };

  const newArticles = useNewArticles(data);
  const showNew = () => {
    snapshot.retry();
    if (dayOf(Date.now()) > (meta.last_day ?? '')) reload.retry(); // the last 7 days are others after midnight
    toListTitle(); // the button is about to go
    list.current?.scrollTo(0, 0);
    if (stacked()) list.current?.scrollIntoView();
  };

  // Map, list and totals all read the snapshot, so they never disagree. The map moves to a new selection at once.
  const place: Place = data?.place ?? placeFor(tree, state.area);
  const selected = placeFor(tree, state.area).area;
  const tallies = useMemo(() => (country ? new Map(country.areas.map((a) => [a.id, a])) : null), [country]);
  const tally = country ? selectedTally(place, country) : null;
  const special = meta.specials.find((s) => s.id === place.special);
  const placeTitle = place.area ? areaLabel(ui, place.area) : special ? nameOf(ui, special) : t.pakistan;
  const placeName = place.area ? <AreaLabel area={place.area} /> : special ? <Name of={special} /> : t.pakistan;
  const updating = snapshot.loading && data !== null;
  const updatingCounts = updating && countsKey(data.query) !== countsKey(viewed);
  /** The areas in view that the list on screen is limited to. */
  const listed = data?.query.within;

  useEffect(() => {
    document.title = format(t.placeTitle, { place: placeTitle });
  }, [t, placeTitle]);

  const home = !place.area && !place.special;
  const clear = () => go(clearFilters(state));

  const { placed, surest, listedOnly } = asked(meta, (data ?? { query }).query);
  /** The box for Articles that report none, the other way round. Not beside a choice of only some Event types, nor for news in which we find none. */
  const eventsOnly = placed && !state.events.only ? () => go({ ...state, events: toggled(state.events, NO_EVENT, eventBoxes(meta)) }) : undefined;
  const written = writtenIn(meta, (data ?? { query }).query);
  const tehsil = place.area?.level === 4 ? place.area : null;
  const districtOnly = tehsil !== null && !shownFrom([tehsil], written).length;
  const asking = (data ?? { query }).query;
  const headlines = searchedIn(meta, asking);
  /** Neither more days nor more areas have what is searched, if this news isn't. */
  const inVain = Boolean(asking.q || asking.subject) && !headlines.any;
  /** Whether the place has any Articles, in view or not. */
  const some = !tally || tally.articles > 0 || (home && Boolean(country?.not_placed));
  // An empty list says it already where this news is counted nowhere in the place, and a count of zero would say that nothing was reported.
  const uncounted = data?.page.total === 0 && !listed && (inVain || districtOnly || !placed);
  const district = tehsil && tree.byId.get(tehsil.parent!)!;

  return (
    <div className="app">
      <Header
        onSwitch={onSwitch}
        onAbout={() => setAbout(true)}
        news={<NewsLanguage meta={meta} news={news} onPick={pickNews} />}
        search={<PlaceSearch tree={tree} q={state.q} subject={state.subject} subjects={offered(state, meta)} onSelect={choose} onSearch={search} />}
        filters={<FiltersButton state={state} open={filtersOpen} onToggle={() => setFiltersOpen((open) => !open)} />}
      />
      <main className="layout">
        <Rail
          open={filtersOpen}
          total={data && !snapshot.loading ? data.page.total : null}
          onClose={() => {
            setFiltersOpen(false);
            stage.current?.focus({ preventScroll: true });
          }}
          meta={meta}
          state={state}
          news={news}
          onChange={(patch) => go({ ...state, ...patch })}
          onPickNews={pickNews}
          onOpenSource={setPopup}
        />

        <section ref={stage} className="stage" aria-label={t.map.region} tabIndex={-1}>
          <div className="stage-head">
            <div className="crumbs">
              <Breadcrumb tree={tree} place={placeFor(tree, state.area)} meta={meta} onSelect={select} />
              {state.area === null && Boolean(kept?.length) && (
                <YoursLink state={state} places={kept!} wait={!data} />
              )}
              {(selected || state.area === null) && (
                <a href={placeHref(state, state.area)}>
                  {!selected && canStandOut(state) ? (
                    t.place.standout.title
                  ) : (
                    <Fill text={t.place.open} values={{ place: selected ? <AreaLabel area={selected} /> : t.pakistan }} />
                  )}
                </a>
              )}
              <Share href={shareHref(state, news, meta, seen?.at ?? null)} />
            </div>
            <p className="totals" aria-live="polite">
              {uncounted ? null : tally ? (
                <Total
                  meta={meta}
                  query={(data ?? { query }).query}
                  tally={tally}
                  notPlaced={(home && country?.not_placed) || 0} // the counts are of the whole country
                />
              ) : error ? (
                t.countsMissing
              ) : (
                t.countsLoading
              )}
              {updatingCounts && <span className="updating">{t.updating}</span>}
            </p>
            <NewsKept news={choice} onPicked={() => stage.current?.focus({ preventScroll: true })} />
          </div>
          <MapArea
            wait={!snapshot.data && !snapshot.error}
            tree={tree}
            selected={selected}
            visit={visit}
            start={start}
            tallies={tallies}
            eventTypes={meta.event_types}
            languages={written}
            onSelect={select}
            onView={follow}
            onAgain={() => stage.current?.focus({ preventScroll: true })}
          />
        </section>

        <section ref={list} className={`list${updating ? ' is-updating' : ''}`} aria-labelledby="list-title" aria-busy={snapshot.loading}>
          <ListHead
            list={data && { query: data.query, total: data.page.total }}
            loading={snapshot.loading}
            of={listed ? 'inView' : home ? 'home' : place.special ? 'special' : 'inArea'}
            place={placeName}
            searched={languageNames(ui, headlines.languages, 'or')}
            language={asking.lang && !translatedInto(meta, asking.lang) ? languageName(ui, asking.lang) : undefined}
            eventsOnly={!has(state.events, NO_EVENT)}
            onEventsOnly={eventsOnly}
            onShowAll={inVain || !some ? undefined : () => select(state.area)}
            // More days don't help in a tehsil if this news is placed in districts only.
            onAllDays={districtOnly || inVain ? undefined : { query: inView(queryOf(allDays(state), news, meta)), onClick: () => go(allDays(state)) }}
            onAllLanguages={
              moreInAll(state, news, meta)
                ? { query: inView(queryOf(withNews(state, 'all', meta), 'all', meta)), onClick: () => pickNews('all', true) }
                : undefined
            }
            onClear={hasFilters(state) ? clear : undefined}
            leave={
              home
                ? undefined
                : {
                    text: tehsil ? <Fill text={t.list.showArea} values={{ place: <AreaLabel area={district!} /> }} /> : t.list.showCountry,
                    onClick: () => select(district?.id ?? null),
                  }
            }
            unmapped={
              (surest || !placed) && !place.special && country
                ? { n: country.not_placed ?? 0, language: languageNames(ui, [...written, ...listedOnly]), onShow: () => select(null) }
                : null
            }
          >
            <div role="status">
              {newArticles > 0 && !snapshot.loading && (
                <button type="button" className="button new-articles" onClick={showNew}>
                  {plural(t.list.new, newArticles)}
                </button>
              )}
            </div>
          </ListHead>
          {error ? (
            <Problem
              error={error}
              onRetry={() => {
                snapshot.retry();
                toListTitle();
              }}
              onClear={
                hasFilters(state)
                  ? () => {
                      clear();
                      toListTitle();
                    }
                  : undefined
              }
            />
          ) : !data ? (
            <p className="list-message" role="status">
              {t.list.loading}
            </p>
          ) : data.page.total === 0 ? null : (
            <ArticleList
              meta={meta}
              tree={tree}
              items={more.items}
              query={data.query}
              next={more.next}
              loadingMore={more.loading}
              moreError={more.error}
              onMore={more.loadMore}
              onSelect={choose}
            />
          )}
          <ScrollCue />
        </section>
      </main>
      {about && (
        <About
          meta={meta}
          query={query}
          hrefOf={(special) => mapHref(state, special)}
          onSelect={(special) => {
            setAbout(false);
            select(special);
            toListTitle(); // the link is gone
            if (stacked()) list.current?.scrollIntoView();
          }}
          onClose={() => setAbout(false)}
        />
      )}
      {popupSource && (
        <SourcePopup
          source={popupSource}
          tally={
            // Of another language than the news shown it has none, which would read as if it had published nothing.
            country && (country.by_source.find((s) => s.id === popup) ?? (news === 'all' || news === popupSource.lang ? NONE : null))
          }
          unplaced={!isPlaced(meta, popupSource.lang)}
          only={theOne(state.sources) === popup}
          onOnly={(source) => go(withOnly(state, source, meta))}
          onClose={() => setPopup(null)}
        />
      )}
    </div>
  );
}
