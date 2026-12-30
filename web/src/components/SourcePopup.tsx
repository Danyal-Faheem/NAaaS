import type { Source, Tally } from '../api-types.ts';
import { formatDateTime, formatDay, formatRanges } from '../dates.ts';
import { Fill, useText } from '../i18n/Fill.tsx';
import { format, languageName, newsName, tallyText } from '../i18n/text.ts';
import { Popup } from './Popup.tsx';
import { SourceName } from './SourceName.tsx';

/** The name of a Source, which opens its popup. */
export function SourceButton({ source, id, onOpen }: { source: Source; id?: string; onOpen: (id: string) => void }) {
  return (
    <button
      type="button"
      id={id}
      className="source-button"
      aria-haspopup="dialog"
      onClick={(event) => {
        event.currentTarget.focus(); // Safari doesn't on a click, and the popup gives the focus back
        onOpen(source.id);
      }}
    >
      <SourceName source={source} />
    </button>
  );
}

export function SourcePopup({ source, tally, unplaced, only, onOnly, onClose }: {
  source: Source;
  /** What the Source adds to the counts of the whole country; null while there are none to show. */
  tally: Tally | null;
  /** No model places its language, so it adds nothing to them. */
  unplaced: boolean;
  /** The Source is the only one chosen. */
  only: boolean;
  /** Shows only this Source, or all of them again. */
  onOnly: (source: Source | null) => void;
  onClose: () => void;
}) {
  const { ui, t } = useText();
  const { state, note, missing, first_day, last_collected_at } = source;
  return (
    <Popup
      title={<SourceName source={source} />}
      actions={
        <button className="button" onClick={() => onOnly(only ? null : source)}>
          {only ? t.status.showAll : t.status.showOnly}
        </button>
      }
      onClose={onClose}
    >
      <p className="muted">{newsName(ui, source.lang)}</p>
      <p>{state === 'ok' ? t.status.ok : (t.status.notes[state] ?? note)}</p>
      <dl className="facts">
        <dt>{t.status.collected}</dt>
        <dd>
          {last_collected_at
            ? format(t.pakistanTime, { time: formatDateTime(ui, last_collected_at) })
            : t.status.never}
        </dd>
        {first_day && (
          <>
            <dt>{t.status.since}</dt>
            <dd>{formatDay(ui, first_day)}</dd>
          </>
        )}
        <dt>{t.status.missing}</dt>
        <dd>{missing.length ? formatRanges(ui, missing) : t.status.noneMissing}</dd>
      </dl>
      {unplaced && (
        <p>
          <Fill text={t.listedOnly.source} values={{ language: languageName(ui, source.lang) }} />
        </p>
      )}
      {tally && !unplaced && (
        <p>
          <Fill text={t.status.inCountry} values={{ tally: tallyText(ui, tally) }} />
        </p>
      )}
    </Popup>
  );
}
