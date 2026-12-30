import type { ReactNode, Ref } from 'react';
import { Legend } from '../components/Legend.tsx';

/** The map's box, its legend and the line under them. It takes the same room before the map is there. */
export function MapFrame({ legend, rings = false, line, children }: {
  legend?: Ref<HTMLUListElement>;
  rings?: boolean;
  line?: ReactNode;
  children: ReactNode;
}) {
  return (
    <div className="map-frame">
      {children}
      <div className="map-foot">
        <Legend ref={legend} rings={rings} />
        <div className="map-line" role="note">
          {line}
        </div>
      </div>
    </div>
  );
}
