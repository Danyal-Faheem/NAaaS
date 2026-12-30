import { useEffect, useId, useRef, type ReactNode } from 'react';
import { useText } from '../i18n/Fill.tsx';

/**
 * A modal <dialog>. The browser closes it on Escape and for any button in its form, and gives the focus back to what
 * had it. `onClose` is told afterwards.
 */
export function Popup({ title, actions, wide = false, onClose, children }: {
  title: ReactNode;
  /** Buttons beside Close; each closes the popup too. */
  actions?: ReactNode;
  wide?: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  const { t } = useText();
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const id = useId();
  useEffect(() => {
    dialog.current!.showModal();
    heading.current!.focus(); // or the first link or button would have it, however far down
  }, []);
  return (
    <dialog
      ref={dialog}
      className={`popup${wide ? ' is-wide' : ''}`}
      aria-labelledby={id}
      onClose={onClose}
      // Only a click beside the form, on the backdrop, has the dialog itself as its target.
      onClick={(event) => event.target === event.currentTarget && event.currentTarget.close()}
    >
      <form method="dialog">
        <div className="popup-body">
          <h2 id={id} ref={heading} tabIndex={-1}>
            {title}
          </h2>
          {children}
        </div>
        <div className="popup-actions">
          {actions}
          <button className="button">{t.close}</button>
        </div>
      </form>
    </dialog>
  );
}
