import { useEffect, useId, useRef, useState } from 'react';
import type { Area, Article, Entry, Meta, Report } from '../api-types.ts';
import { errorText } from '../api.ts';
import { placeFor, type AreaTree } from '../areas.ts';
import { theOne } from '../choice.ts';
import { earlierTime, publishedTime } from '../dates.ts';
import { webAddress } from '../format.ts';
import { AreaLabel, Name, useText } from '../i18n/Fill.tsx';
import { headlineLang, LANGUAGES, nameOf, plural, pluralForm, styleOf } from '../i18n/text.ts';
import { useNow } from '../useData.ts';
import type { Query } from '../url-state.ts';
import { EventSymbol } from './EventSymbol.tsx';
import { SourceName } from './SourceName.tsx';

/** Not named in the list. About tells what they are. Pakistan-wide is, since it says what the news is about. */
const UNNAMED = ['UNPLACED', 'OUTSIDE_PAKISTAN', 'INDIAN_ADMINISTERED_KASHMIR'];

/** Of the Sources of one entry, how many are shown before the rest is asked for. */
const SHOWN = 3;

export function Published({ article, now }: { article: Pick<Article, 'published_at' | 'time_known' | 'day'>; now: number }) {
  const { ui, t } = useText();
  const time = publishedTime(ui, article, now);
  return (
    <time dir={LANGUAGES[ui].dir} dateTime={time.value} title={time.full ?? undefined}>
      {time.text}
      {time.full && <span className="visually-hidden">{t.comma}{time.full}</span>}
    </time>
  );
}

/** The headline to show: the publisher's own, or one that a model translated into the language asked for. */
const headlineOf = (article: Article) => article.translated ?? article;

/** The headline again, for a screen reader, beside a link or button that would not say which Article it is for. */
const Headline = ({ article }: { article: Article }) => {
  const { lang, title } = headlineOf(article);
  return (
    <span className="visually-hidden">
      : <bdi lang={headlineLang(lang, title)}>{title}</bdi>
    </span>
  );
};

const sourceOf = (meta: Meta, id: string) => meta.sources.find((s) => s.id === id) ?? { id, name: id };

/** The Sources of an entry with several Articles, each with a link to its own, and in words when it came. */
function Sources({ articles, meta, now }: { articles: Article[]; meta: Meta; now: number }) {
  const { ui, t } = useText();
  const [open, setOpen] = useState(false);
  const id = useId();
  const hidden = articles.length - SHOWN;
  return (
    <>
      <ul id={id} className="article-sources">
        {articles.slice(0, open ? undefined : SHOWN).map((article) => {
          const href = webAddress(article.url);
          const name = <SourceName source={sourceOf(meta, article.source)} />;
          const { text, full } = publishedTime(ui, article, now);
          return (
            <li key={article.id} title={full ?? text}>
              {href ? (
                <a href={href} target="_blank" rel="noopener noreferrer" className="article-source">
                  {name}
                  <Headline article={article} />
                </a>
              ) : (
                <span className="article-source">{name}</span>
              )}
              <span className="visually-hidden">{t.comma}{text}</span>
            </li>
          );
        })}
      </ul>
      {hidden > 0 && (
        <button
          type="button"
          className="link more-sources"
          dir={LANGUAGES[ui].dir}
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen(!open)}
        >
          {open ? t.list.fewerSources : plural(t.list.moreSources, hidden)}
          <Headline article={articles[0]!} />
        </button>
      )}
    </>
  );
}

/**
 * The other versions of a report, each a link that says when it came, and of which Source if the entry has several. Those of a
 * printed paper have a day and no hour, so nobody can say which of one day came first.
 */
function Earlier({ reports, meta, now }: { reports: Report[]; meta: Meta; now: number }) {
  const { ui, t } = useText();
  const versions = reports.flatMap((report) => report.earlier ?? []);
  if (!versions.length) return null;
  const shown = newest(reports); // the entry has its time, so a time without a day is of the same day
  const link = (version: (typeof versions)[number]) => {
    const href = webAddress(version.url);
    const text = (
      <>
        {reports.length > 1 && <><SourceName source={sourceOf(meta, version.source)} /> </>}
        <bdi>{earlierTime(ui, version, shown, now)}</bdi>
      </>
    );
    const { text: when, full } = publishedTime(ui, version, now);
    return href ? (
      <a key={version.id} href={href} target="_blank" rel="noopener noreferrer" className="link" title={full ?? when}>
        {text}
        <Headline article={version} />
      </a>
    ) : (
      <span key={version.id}>{text}</span>
    );
  };
  const before = versions.filter((version) => version.order_known);
  const besides = versions.filter((version) => !version.order_known);
  return (
    <span className="earlier" dir={LANGUAGES[ui].dir}>
      {versions.some((version) => version.changed) && <span>{t.list.updated} ·</span>}
      {before.length > 0 && <span>{pluralForm(t.list.earlier, before.length)}</span>}
      {before.map(link)}
      {besides.length > 0 && <span>{pluralForm(t.list.besides, besides.length)}</span>}
      {besides.map(link)}
    </span>
  );
}

const newest = (articles: Article[]) =>
  articles.reduce((last, one) => (Date.parse(one.published_at) > Date.parse(last.published_at) ? one : last));

interface Pair {
  event: { id: string } | null;
  id: string | null;
}

/** Event types with the places where they are reported, the same ones for each. */
interface Reported {
  types: Meta['event_types'];
  places: { id: string | null; area: Area | null; place: NonNullable<Article['place']> }[];
}

/** Whether the first pair says all that the second does. */
const says = (one: Pair, other: Pair) =>
  (!other.event || other.event.id === one.event?.id) && (other.id === null || other.id === one.id);

interface Props {
  meta: Meta;
  tree: AreaTree;
  items: Entry[];
  /** What was asked for: its one area or one Event type isn't said again with every Article. */
  query: Pick<Query, 'area' | 'events'>;
  next: string | null;
  loadingMore: boolean;
  moreError: Error | null;
  onMore: () => void;
  /** What the button for more says, if not "Load more". */
  moreText?: string;
  /** Chooses an Article's place. */
  onSelect?: (area: string) => void;
  /** In place of `onSelect`, where a place is a link. */
  hrefOf?: (area: string) => string;
}

export function ArticleList({ meta, tree, items, query, next, loadingMore, moreError, onMore, moreText, onSelect, hrefOf }: Props) {
  const { ui, t } = useText();
  const now = useNow();
  const { dir } = LANGUAGES[ui];
  /** The first Article that "Load more" brings gets the focus, or the keyboard would go on below all of them. */
  const list = useRef<HTMLOListElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const before = useRef<number | null>(null);
  useEffect(() => {
    const first = before.current;
    if (first === null || items.length <= first) return;
    before.current = null;
    // Not from elsewhere on the page. The button goes with the last Articles, and the focus with it.
    if ([button.current, document.body].includes(document.activeElement as HTMLElement)) list.current?.children[first]?.querySelector('a')?.focus();
  }, [items.length]);
  const events = new Map(meta.event_types.map((e) => [e.id, e]));
  const chosen = theOne(query.events) !== null;
  return (
    <>
      <ol ref={list} className="articles">
        {items.map(({ also = [], ...article }) => {
          const href = webAddress(article.url);
          const { lang, title } = headlineOf(article);
          const all = [article, ...also];
          // Each Article is counted by its own Event type and place, so the entry shows every pair once, without what
          // the reader has chosen.
          const pairs = [
            ...new Map(
              all.flatMap((one) => {
                if (!one.place) return [];
                const { area, special } = placeFor(tree, one.place.id);
                const event = chosen || !one.event ? null : (events.get(one.event) ?? null);
                const found = UNNAMED.includes(special ?? '') ? null : (area?.id ?? special);
                const id = found === query.area ? null : found;
                return event || id !== null ? [[`${event?.id} ${id}`, { event, id, area, place: one.place }] as const] : [];
              }),
            ).values(),
          ];
          const shown = pairs.filter((pair) => !pairs.some((other) => other !== pair && says(other, pair)));
          // Each Event type is named once, with its places after it. Those with the same places stand before them together.
          const groups = new Map<string, Reported>();
          for (const type of new Set(shown.map(({ event }) => event))) {
            const places = shown.filter(({ event }) => event === type);
            const key = places.map(({ id }) => id).sort().join(' ');
            groups.set(key, { types: [...(groups.get(key)?.types ?? []), ...(type ? [type] : [])], places });
          }
          const style = styleOf(headlineLang(lang, title));
          // Everything about an Article follows the direction of its headline, and each detail has its own.
          return (
            <li key={article.id} className="article" dir={style.dir}>
              <h3 {...style}>
                {href ? (
                  <a href={href} target="_blank" rel="noopener noreferrer">
                    {title}
                  </a>
                ) : (
                  title
                )}
              </h3>
              {article.translated && (
                <>
                  <p className="machine">
                    <span dir={dir}>{t.list.translated}</span>
                  </p>
                  {/* Its own direction: a line that is cut ends where its language does. */}
                  <p className="original" dir={styleOf(headlineLang(article.lang, article.title)).dir}>
                    <span className="visually-hidden">{t.list.original} </span>
                    <span {...styleOf(headlineLang(article.lang, article.title))}>{article.title}</span>
                  </p>
                </>
              )}
              <div className="article-facts">
                {also.length ? (
                  <Sources articles={all} meta={meta} now={now} />
                ) : (
                  <span className="article-source">
                    <SourceName source={sourceOf(meta, article.source)} />
                  </span>
                )}
                <Published article={newest(all)} now={now} />
                <Earlier reports={all} meta={meta} now={now} />
                {all.every(({ place }) => !place) && <span dir={dir}>{t.listedOnly.article}</span>}
                {[...groups].map(([key, { types, places }]) => (
                  <span key={key} className="what">
                    {types.map((event) => (
                      <span key={event.id} className="tag" title={nameOf(ui, event)}>
                        <EventSymbol id={event.id} />
                        <span className="tag-name">
                          <Name of={event} />
                        </span>
                      </span>
                    ))}
                    {places.map(({ id, area, place }) => {
                      if (id === null) return null;
                      const name = (
                        <>
                          <span className="visually-hidden">{t.list.place} </span>
                          {area ? <AreaLabel area={area} /> : <Name of={place} />}
                        </>
                      );
                      return hrefOf ? (
                        <a key={id} className="link place" dir={dir} href={hrefOf(id)}>
                          {name}
                        </a>
                      ) : (
                        <button key={id} type="button" className="link place" dir={dir} onClick={() => onSelect?.(id)}>
                          {name}
                        </button>
                      );
                    })}
                  </span>
                ))}
              </div>
            </li>
          );
        })}
      </ol>
      {moreError && (
        <p className="field-problem" role="alert">
          {errorText(ui, moreError)}
        </p>
      )}
      {next && (
        // Not `disabled` while it loads, which would take the keyboard focus from it.
        <button ref={button} type="button" className="button more" onClick={() => {
            if (loadingMore) return;
            before.current = items.length;
            onMore();
          }} aria-disabled={loadingMore}>
          {loadingMore ? t.list.loadingMore : moreError ? t.tryAgain : (moreText ?? t.list.more)}
        </button>
      )}
    </>
  );
}
