import { useEffect, useRef, useState } from 'react';
import { useText } from '../i18n/Fill.tsx';
import { reducedMotion, stacked } from '../page.tsx';

/** Shows that a list goes on below the edge: a fade and, on a phone until the reader scrolls, an arrow that leads to the list. */
export function ScrollCue() {
  const { t } = useText();
  const cue = useRef<HTMLDivElement>(null);
  const [at, setAt] = useState<'top' | 'middle' | 'end'>('end');
  useEffect(() => {
    const pane = cue.current?.parentElement;
    if (!pane) return;
    const look = () => {
      const scroller = stacked() ? document.documentElement : pane;
      const left = scroller.scrollHeight - scroller.clientHeight - scroller.scrollTop;
      setAt(left < 24 ? 'end' : scroller.scrollTop < 24 ? 'top' : 'middle');
    };
    const observer = new ResizeObserver(look); // the list has grown, or the window has
    for (const box of [pane, ...pane.children]) observer.observe(box);
    look();
    pane.addEventListener('scroll', look, { passive: true });
    addEventListener('scroll', look, { passive: true });
    addEventListener('resize', look);
    return () => {
      observer.disconnect();
      pane.removeEventListener('scroll', look);
      removeEventListener('scroll', look);
      removeEventListener('resize', look);
    };
  });
  return (
    <div ref={cue} className={`scroll-cue at-${at}`}>
      {at === 'top' && (
        // The keyboard has the link at the head of the page for this.
        <button
          type="button"
          tabIndex={-1}
          aria-label={t.skip}
          title={t.skip}
          onClick={() => cue.current?.parentElement?.scrollIntoView({ behavior: reducedMotion() ? 'auto' : 'smooth' })}
        >
          <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
            <path d="M3 6l5 5 5-5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
          </svg>
        </button>
      )}
    </div>
  );
}
