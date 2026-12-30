import type { Ref } from 'react';
import { useText } from '../i18n/Fill.tsx';
import { EventSymbol } from './EventSymbol.tsx';

/** What the map's signs mean, in a few words. The rest is in the About popup. */
export function Legend({ ref, rings }: { ref?: Ref<HTMLUListElement>; rings: boolean }) {
  const { t } = useText();
  return (
    <ul ref={ref} className="legend" aria-label={t.legend.title}>
      <li>
        <span className="key key-circle" />
        {t.legend.circle}
      </li>
      <li>
        <EventSymbol id="politics-and-governance" size={14} />
        {t.legend.symbol}
      </li>
      {rings && (
        <li>
          <span className="key ring" />
          {t.legend.ring}
        </li>
      )}
    </ul>
  );
}
