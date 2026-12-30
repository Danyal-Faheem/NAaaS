import { useRef } from 'react';
import { isAll } from '../choice.ts';
import { useText } from '../i18n/Fill.tsx';
import { formatCount, plural } from '../i18n/text.ts';
import { clearFilters, hasFilters, type ViewState } from '../url-state.ts';
import { FilterRail, type Props } from './FilterRail.tsx';

/** Opens and closes the filters in the one-column layout, with the number of lists that have a box unticked. Range and language don't count: the totals name them. */
export function FiltersButton({ state, open, onToggle }: { state: ViewState; open: boolean; onToggle: () => void }) {
  const { t } = useText();
  const chosen = [state.events, state.sources].filter((choice) => !isAll(choice)).length;
  return (
    <button type="button" className="button rail-toggle" aria-expanded={open} aria-controls="filters" onClick={onToggle}>
      {t.filters.title}
      {chosen > 0 && ` · ${formatCount(chosen)}`}
    </button>
  );
}

/** The filters: a column of their own, or in one column a panel that `FiltersButton` opens. */
export function Rail({ open, total, onClose, ...filters }: Props & {
  open: boolean;
  /** How many Articles they leave, once that is known. */
  total: number | null;
  /** The panel is about to close, and the focus in it needs another place. */
  onClose: () => void;
}) {
  const { t } = useText();
  const end = useRef<HTMLButtonElement>(null);
  return (
    <aside id="filters" className={`rail${open ? ' is-open' : ''}`}>
      <FilterRail {...filters} />
      <div className="rail-end">
        {hasFilters(filters.state) && (
          <button
            type="button"
            className="link"
            onClick={() => {
              filters.onChange(clearFilters(filters.state));
              end.current!.focus(); // this button is about to go
            }}
          >
            {t.clearFilters}
          </button>
        )}
        <button
          ref={end}
          type="button"
          onClick={() => {
            onClose();
            scrollTo(0, 0);
          }}
        >
          {total === null ? t.filters.showList : plural(t.filters.showArticles, total)}
        </button>
      </div>
    </aside>
  );
}
