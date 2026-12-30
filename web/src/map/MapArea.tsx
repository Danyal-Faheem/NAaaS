import { useState } from 'react';
import { ApiError } from '../api.ts';
import { useText } from '../i18n/Fill.tsx';
import { Problem } from '../page.tsx';
import { loadShapes } from '../shapes.ts';
import { useLoad } from '../useData.ts';
import { MapFrame } from './MapFrame.tsx';
import type { Props } from './MapView.tsx';

/**
 * The map, whose library and shapes are most of what a first visit loads. Nothing else on the page waits for them,
 * and on a slow line they would hold up the first list if they came at the same time.
 */
export function MapArea({ wait, onAgain, ...props }: Omit<Props, 'shapes'> & {
  /** Holds back the first load only: a map that is there stays, with the reader's view, whatever the page loads again. */
  wait: boolean;
  /** "Try again" is about to go, so the focus needs another place. */
  onAgain: () => void;
}) {
  const { t } = useText();
  const [started, setStarted] = useState(!wait);
  if (!wait && !started) setStarted(true);
  const { data, error, retry } = useLoad(started ? 'map' : null, async (signal) => {
    const [{ MapView }, shapes] = await Promise.all([import('./MapView.tsx'), loadShapes(signal)]);
    return { MapView, shapes };
  });
  if (data && !error) return <data.MapView {...props} shapes={data.shapes} />;
  const again = () => {
    if (!(error instanceof ApiError)) return location.reload(); // its script failed, perhaps since a new version replaced it
    onAgain();
    retry();
  };
  return (
    <MapFrame line={<span style={{ visibility: 'hidden' }}>{t.map.showing[1]}</span>}>
      <div className="map" aria-busy={!error}>
        {error && <Problem error={error} onRetry={again} />}
      </div>
    </MapFrame>
  );
}
