import { Fragment, type ReactNode } from 'react';
import type { Lang, Meta, Source } from '../api-types.ts';
import { fetchCounts } from '../api.ts';
import { ALL } from '../choice.ts';
import { formatDay, formatRange, formatRanges } from '../dates.ts';
import { EVENT_GROUPS } from '../events.ts';
import { Data, Fill, Name, useText } from '../i18n/Fill.tsx';
import { byName, format, formatCount, LANGUAGES, languageName, listOf, pluralForm, sourceReports } from '../i18n/text.ts';
import { defaultNews, languageNames, searchedIn, unplacedNames } from '../languages.ts';
import { DISTRICTS_TEST, EVERYDAY, TEHSILS } from '../tests.ts';
import { useLoad } from '../useData.ts';
import { languagesOf, NO_FILTERS, subjectsOf, toParams, type Query } from '../url-state.ts';
import { EventSymbol } from './EventSymbol.tsx';
import { Popup } from './Popup.tsx';
import { SourceName } from './SourceName.tsx';

/** Whether its news is being collected now. In the sample, and wherever no collector runs, that ends two days after the last time. */
function isCollected({ state, last_collected_at }: Source): boolean {
  return !['blocked', 'stopped', 'paused'].includes(state) && Date.now() - Date.parse(last_collected_at ?? '') < 2 * 86_400_000;
}

/** All that the pages leave unsaid about their figures, and what the map doesn't show. */
export function About({ meta, query, hrefOf, onSelect, onClose }: {
  meta: Meta;
  /** The filters of the page. Its area doesn't matter here: what isn't on the map is in none. */
  query: Query;
  /** The page that lists the Articles of a special value. */
  hrefOf: (special: string) => string;
  /** Lists them on this page instead. */
  onSelect?: (special: string) => void;
  onClose: () => void;
}) {
  const { ui, t } = useText();
  const tehsils = meta.areas.filter((area) => area.level === 4);
  const version = meta.boundary_version;
  const { processed, waiting, failed } = meta.articles;
  const unplaced = unplacedNames(ui, meta, { lang: null, sources: ALL });
  const named = languagesOf(meta).flatMap(({ id, surest }) => (surest ? [id] : []));
  /** What a looser rule adds, each with the languages in which it does: `also` follows `area` for those with both. */
  const looser = (['area', 'also', 'country'] as const).flatMap((what) => {
    const langs = languagesOf(meta).filter(({ looser = [] }) =>
      what === 'also' ? looser.length > 1 : looser.includes(what) && (what === 'area' || looser.length === 1),
    );
    return langs.length ? [{ what, language: listOf(ui, langs.map(({ id }) => languageName(ui, id))) }] : [];
  });
  /** The languages whose Articles the models read. A translated headline has the place of its original. */
  const read = languagesOf(meta).flatMap(({ id, placed, surest, translated }) => (placed && !surest && !translated ? [id] : []));
  const tested = languagesOf(meta).flatMap(({ id, tested }) => (tested ? [id] : []));
  const inLanguages = [...new Set(meta.sources.map((s) => s.lang))]
    .map((lang) => ({ lang, n: meta.sources.filter((s) => s.lang === lang).length }))
    .sort((a, b) => b.n - a.n)
    .map(({ lang, n }) => format(t.about.inLanguage, { language: languageName(ui, lang), n: formatCount(n) }));
  const translated = languagesOf(meta).flatMap(({ id, translated }) => (translated ? [{ id, ...translated }] : []));
  const events = new Map(meta.event_types.map((e) => [e.id, e]));
  const missing = byName(ui, meta.sources.filter((s) => s.missing.length));

  const country = { ...query, area: null, within: null };
  const { data: counts } = useLoad(`counts ${toParams(country)}`, (signal) => fetchCounts(country, signal));
  const offMap = counts && new Map([...counts.specials, ...counts.left_out].map((s) => [s.id, s.reports]));

  return (
    <Popup title={t.about.title} wide onClose={onClose}>
      <p>
        <Fill
          text={t.about.whatText}
          values={{
            n: formatCount(meta.sources.length),
            languages: listOf(ui, inLanguages),
            day: meta.first_day ? formatDay(ui, meta.first_day) : '',
            active: formatCount(meta.sources.filter(isCollected).length),
          }}
        />
      </p>
      {waiting + failed > 0 && (
        <p>
          <Fill
            text={failed > 0 ? t.status.processedFailed : t.status.processed}
            values={{
              processed: formatCount(processed),
              waiting: formatCount(waiting),
              failed: formatCount(failed),
            }}
          />
        </p>
      )}

      <h3>{t.about.why}</h3>
      <p>
        <Fill text={t.about.whyText} values={{ language: listOf(ui, read.map((lang) => languageName(ui, lang))) }} />{' '}
        {!tested.length && <b>{t.about.untested}</b>}
      </p>
      {named.length > 0 && (
        <>
          <p>
            <Fill text={t.about.named.how} values={{ language: listOf(ui, named.map((lang) => languageName(ui, lang))) }} />{' '}
            {looser.map(({ what, language }) => (
              <Fragment key={what}>
                <Fill text={t.about.named.looser[what]} values={{ language }} />{' '}
              </Fragment>
            ))}
            {t.about.named.rest} <b>{t.about.named.untested}</b>
          </p>
          <ul>
            {named.map((lang) => (
              <PlacedShare key={lang} lang={lang} />
            ))}
          </ul>
        </>
      )}
      {LANGUAGES[ui].draft && <p>{t.draft}</p>}

      {tested.length > 0 && <HowOftenRight meta={meta} tested={tested} untested={read.filter((lang) => !tested.includes(lang))} />}

      <h3>{t.about.counting}</h3>
      <p>{t.about.sourceReport}</p>
      <p>{t.about.noEvent}</p>
      <p>{t.about.standout}</p>
      <p>{t.about.change}</p>
      <p>{t.about.kept}</p>

      <h3>{t.about.offMap}</h3>
      <p>{t.about.offMapText}</p>
      <ul className="off-map">
        {meta.specials.map((special) => (
          <li key={special.id}>
            <a
              href={hrefOf(special.id)}
              onClick={(event) => {
                if (!onSelect || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                event.preventDefault();
                event.currentTarget.closest('dialog')!.close(); // while it is open, nothing behind it can have the focus
                onSelect(special.id);
              }}
            >
              <Name of={special} />
            </a>
            {offMap && <b>{sourceReports(ui, offMap.get(special.id) ?? 0)}</b>}
            <span>{t.about.specials[special.id]}</span>
          </li>
        ))}
      </ul>
      <p>{t.about.unnamed}</p>
      {unplaced && (
        <p>
          <Fill text={t.listedOnly.about} values={{ language: unplaced }} />
        </p>
      )}

      {defaultNews(ui, meta) === 'all' && (
        <p>
          <Fill text={t.about.noNews} values={{ language: languageName(ui, ui) }} />
        </p>
      )}
      {translated.length > 0 && (
        <>
          <h3>{t.about.translated}</h3>
          <p>
            <Fill
              text={t.about.translatedText}
              values={{ language: listOf(ui, translated.map(({ id }) => languageName(ui, id))) }}
            />
          </p>
          <ul>
            {translated.map(({ id, articles, ...days }) => (
              <li key={id}>
                <Fill
                  text={pluralForm(t.about.translatedDays, articles)}
                  values={{ language: languageName(ui, id), n: formatCount(articles), days: formatRange(ui, days) }}
                />
              </li>
            ))}
          </ul>
          <p>
            <Fill text={t.about.translatedSign} values={{ sign: t.list.translated }} />
          </p>
        </>
      )}

      <h3>{t.status.missing}</h3>
      <p>{t.about.missingText}</p>
      {missing.length > 0 && (
        <ul className="missing-days">
          {missing.map((source) => (
            <li key={source.id}>
              <SourceName source={source} />: <Data>{formatRanges(ui, source.missing)}</Data>
            </li>
          ))}
        </ul>
      )}

      <h3>{t.about.map}</h3>
      <ul className="signs">
        <Sign of={<span className="key key-circle" />}>{t.about.circle}</Sign>
        <Sign of={<EventSymbol id="politics-and-governance" size={14} />}>{t.about.symbolsText}</Sign>
        {tehsils.length > 0 && <Sign of={<span className="key ring" />}>{t.about.withTehsils.ring}</Sign>}
        <Sign of={<span className="key key-hatch" />}>{t.about.hatch}</Sign>
        <Sign of={<span className="key key-control" />}>{t.about.control}</Sign>
      </ul>
      <dl className="groups">
        {EVENT_GROUPS.map((group) => (
          <div key={group.id}>
            <dt>{t.eventGroups[group.id]}</dt>
            {group.events.map((id) => (
              <dd key={id}>
                <EventSymbol id={id} />
                <Name of={events.get(id) ?? { id, name: id }} />
              </dd>
            ))}
          </div>
        ))}
      </dl>
      {tehsils.length ? (
        <p>
          {t.about.withTehsils.zoom} {t.about.withTehsils.how}{' '}
          <Fill text={t.about.withTehsils.right} values={inWords(TEHSILS)} /> {t.about.tested.judged}
        </p>
      ) : (
        <p>{t.about.zoom}</p>
      )}
      <p>{t.about.disclaimer}</p>

      <h3>{t.about.list}</h3>
      <p>{t.about.follows}</p>
      <p>
        {t.about.grouped} <Fill text={t.about.versions} values={{ updated: t.list.updated }} />
      </p>
      <p>
        <Fill text={t.about.search} values={{ languages: languageNames(ui, searchedIn(meta, { lang: null, sources: ALL }).languages) }} />{' '}
        {t.about.unchecked} {subjectsOf(meta).length > 0 && <Fill text={t.about.subject} values={{ subject: t.subjects.roads }} />}
      </p>

      <h3>{t.about.credits}</h3>
      <p>
        <Fill
          text={t.about.version}
          values={{ name: version.name, day: formatDay(ui, version.valid_on), licence: version.licence }}
        />{' '}
        <Fill text={t.about.shapes} values={{ name: 'HDX COD-AB', licence: 'CC BY-IGO 3.0' }} />{' '}
        <Fill
          text={t.about.symbolCredit}
          values={{ name: 'Phosphor Icons', licence: <a href="/licences/phosphor-icons.txt">{t.about.mit}</a> }}
        />{' '}
        <Fill
          text={t.about.fontCredit}
          values={{
            name: 'Noto Nastaliq Urdu, Noto Naskh Arabic',
            licence: <a href="/licences/noto-fonts.txt">{t.about.ofl}</a>,
          }}
        />{' '}
        <Fill
          text={t.about.pictureCredit}
          values={{
            name: (
              <a href="https://registry.opendata.aws/sentinel-s2-l2a-mosaic-120/">
                <Data>Sentinel-2 L2A 120m Mosaic</Data>
              </a>
            ),
            licence: (
              <a href="https://creativecommons.org/licenses/by/4.0/">
                <Data>CC BY 4.0</Data>
              </a>
            ),
            years: '2019–2020',
          }}
        />{' '}
        {tested.length > 0 && (
          <Fill
            text={t.about.records}
            values={{
              name: (
                <a href="https://ucdp.uu.se/downloads/">
                  <Data>UCDP Candidate Events Dataset 26.0 (Hegre et al. 2020)</Data>
                </a>
              ),
              licence: 'CC BY 4.0',
            }}
          />
        )}
      </p>
    </Popup>
  );
}

const inWords = (figures: Record<string, number>) => Object.fromEntries(Object.entries(figures).map(([key, n]) => [key, formatCount(n)]));

/** The answer in short, what AI readers found in everyday news, and the one test of the districts with what it covers. */
function HowOftenRight({ meta, tested, untested }: { meta: Meta; tested: Lang[]; untested: Lang[] }) {
  const { ui, t } = useText();
  const { events, share, low, high, better, worse } = DISTRICTS_TEST;
  /** With its names in the other languages, which come with the areas. */
  const area = (of: { id: string; name: string }) => <Name of={meta.areas.find((a) => a.id === of.id) ?? of} />;
  const languages = (of: Lang[]) => listOf(ui, of.map((lang) => languageName(ui, lang)));
  return (
    <>
      <h3>{t.about.tested.right}</h3>
      <p>
        <b>{t.about.tested.short}</b> <Fill text={t.about.tested.read} values={inWords(EVERYDAY)} /> {t.about.tested.judged}
      </p>
      <p>
        <Fill text={t.about.tested.districts} values={{ language: languages(tested), data: 'UCDP', ...inWords({ n: events, share, low, high }) }} />{' '}
        <Fill text={t.about.tested.covers} values={{ better: area(better), worse: area(worse) }} />{' '}
        {untested.length > 0 && <Fill text={t.about.tested.notYet} values={{ language: languages(untested) }} />}
      </p>
    </>
  );
}

/** How many Articles of a language have a place, of all that we list. */
function PlacedShare({ lang }: { lang: Lang }) {
  const { ui, t } = useText();
  const all = { ...NO_FILTERS, lang, area: null };
  const { data } = useLoad(`counts ${toParams(all)}`, (signal) => fetchCounts(all, signal));
  if (!data) return null;
  const { articles } = data.total;
  return (
    <li>
      <Fill
        text={pluralForm(t.about.named.share, articles)}
        values={{ language: languageName(ui, lang), n: formatCount(articles), all: formatCount(articles + (data.not_placed ?? 0)) }}
      />
    </li>
  );
}

const Sign = ({ of, children }: { of: ReactNode; children: ReactNode }) => (
  <li>
    {of}
    <span>{children}</span>
  </li>
);
