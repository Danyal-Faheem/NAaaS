import { NO_EVENT } from '../choice.ts';
import { eventColour, OTHER } from '../events.ts';
import { SYMBOLS } from '../event-symbols.ts';

/** Always shown with the Event type's name, or beside a control that says it, so it is hidden from screen readers. */
export function EventSymbol({ id, size = 18 }: { id: string; size?: number }) {
  if (id === NO_EVENT) return <span className="symbol is-none" aria-hidden="true" style={{ width: size, height: size }} />;
  return (
    <span className="symbol" aria-hidden="true" style={{ width: size, height: size, background: eventColour(id) }}>
      <svg viewBox="0 0 256 256" width={Math.round(size * 0.68)} height={Math.round(size * 0.68)}>
        <path d={SYMBOLS[id] ?? SYMBOLS[OTHER]} />
      </svg>
    </span>
  );
}
