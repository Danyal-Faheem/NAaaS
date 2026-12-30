import type { Meta, Tally } from '../api-types.ts';
import { formatPeriod } from '../dates.ts';
import { Fill, useText } from '../i18n/Fill.tsx';
import { formatCount, languageName, pluralForm, sourceReports } from '../i18n/text.ts';
import { asked, translatedInto, unplacedNames } from '../languages.ts';
import type { Query } from '../url-state.ts';

/** "500 Source-reports in all languages and 20 more Articles that are only listed, last 7 days." Most of what a word or a Subject
 *  finds may report no event, so that no circle counts it: "4 Source-reports in English from 4 Articles, plus 56 that report no event,
 *  last 7 days." */
export function Total({ meta, query, tally, notPlaced }: {
  meta: Meta;
  query: Query;
  tally: Tally;
  /** How many of the Articles listed are in no count, since they have no place. */
  notPlaced: number;
}) {
  const { ui, t } = useText();
  const { placed } = asked(meta, query);
  const period = formatPeriod(ui, query, meta);
  if (notPlaced && !placed) {
    const total = (
      <Fill
        text={pluralForm(t.listedOnly.total, notPlaced)}
        values={{ n: <b>{formatCount(notPlaced)}</b>, language: unplacedNames(ui, meta, query) }}
      />
    );
    return <Fill text={t.total} values={{ total, period }} />;
  }
  const reports = <b>{sourceReports(ui, tally.reports)}</b>;
  const from = tally.articles - tally.no_event;
  // Articles with a translated headline aren't in that language.
  const translated = translatedInto(meta, query.lang);
  const language = languageName(ui, query.lang ?? 'all');
  const counted =
    (query.q || query.subject) && tally.no_event ? (
      <Fill
        text={pluralForm(t.plusNoEvent, tally.no_event)}
        values={{
          counted: <Fill text={pluralForm(translated ? t.tally : t.ways.tally, from)} values={{ reports, language, n: formatCount(from) }} />,
          n: formatCount(tally.no_event),
        }}
      />
    ) : (
      <Fill text={translated ? '{reports}' : pluralForm(t.headline, tally.reports)} values={{ reports, language }} />
    );
  const total = notPlaced ? (
    <Fill text={pluralForm(t.listedOnly.more, notPlaced)} values={{ counted, n: formatCount(notPlaced) }} />
  ) : (
    counted
  );
  return <Fill text={t.total} values={{ total, period }} />;
}
