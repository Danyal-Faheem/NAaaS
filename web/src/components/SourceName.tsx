import { useSyncExternalStore } from 'react';
import { Name, useText } from '../i18n/Fill.tsx';
import { nameOf, type Nameable } from '../i18n/text.ts';

/** The Sources without a logo file. One failed request tells every place that names the Source, so none asks again. */
const without = new Set<string>();
const watchers = new Set<() => void>();

function watch(tell: () => void) {
  watchers.add(tell);
  return () => {
    watchers.delete(tell);
  };
}

function Logo({ id, name }: { id: string; name: string }) {
  const missing = useSyncExternalStore(
    watch,
    () => without.has(id),
    () => false,
  );
  return (
    <span className="logo" aria-hidden="true">
      {missing ? (
        [...name][0]
      ) : (
        <img
          src={`/logos/${encodeURIComponent(id)}.png`}
          alt=""
          width={16}
          height={16}
          loading="lazy"
          decoding="async"
          onError={() => {
            without.add(id);
            for (const tell of watchers) tell();
          }}
        />
      )}
    </span>
  );
}

/** A Source as it is named everywhere: its logo, or the first letter of its name in place of one, and the name. */
export function SourceName({ source }: { source: Nameable }) {
  const { ui } = useText();
  return (
    <span>
      <Logo id={source.id} name={nameOf(ui, source)} />
      <Name of={source} />
    </span>
  );
}
