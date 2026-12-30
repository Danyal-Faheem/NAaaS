import { fetchNewIn } from '../api.ts';
import { useText } from '../i18n/Fill.tsx';
import { plural } from '../i18n/text.ts';
import { yoursHref } from '../place/address.ts';
import { useSeen } from '../place/kept.ts';
import type { ViewState } from '../url-state.ts';
import { useLoad } from '../useData.ts';

/**
 * From the map page to "Your places", with the number of Articles since the reader last saw them there. This page is no such
 * visit: what is new stays new until it has been seen.
 */
export function YoursLink({ state, places, wait }: {
  state: ViewState;
  places: string[];
  /** The news of the page comes first. */
  wait: boolean;
}) {
  const { t } = useText();
  const seen = useSeen();
  const ask = !wait && seen !== null;
  const { data } = useLoad(ask ? `new ${seen} ${places}` : null, (signal) => fetchNewIn(places, seen!, signal));
  const count = ask && data ? data : 0;
  return (
    <a className={`to-yours${count ? ' has-new' : ''}`} href={yoursHref(state)}>
      {t.place.yours.title}
      {count > 0 && <span className="new-ones"> · {plural(t.ways.newOnes, count)}</span>}
    </a>
  );
}
