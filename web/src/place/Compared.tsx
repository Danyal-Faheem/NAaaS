// The comparison with the period before, as the lists of a place page show it.

import type { Change } from '../api-types.ts';
import { formatRange } from '../dates.ts';
import { useText } from '../i18n/Fill.tsx';
import { format, formatCount, pluralForm } from '../i18n/text.ts';
import { direction } from './change.ts';

/** An arrow up or down where the difference is clear, and nothing where it isn't. */
export function Arrow({ now, before }: { now: number; before: number }) {
  const { t } = useText();
  const way = direction(now, before);
  return (
    way && (
      <>
        <span aria-hidden="true">{way === 'more' ? '↑' : '↓'}</span>
        <span className="visually-hidden">{t.place.change[way]}</span>{' '}
      </>
    )
  );
}

/** Which days are compared, and in how many Sources. */
export function ComparedDays({ change: { now, before, sources } }: { change: Change }) {
  const { ui, t } = useText();
  return (
    <p className="muted">
      {format(pluralForm(t.place.change.line, sources), {
        days: formatRange(ui, now),
        before: formatRange(ui, before),
        n: formatCount(sources),
      })}
    </p>
  );
}
