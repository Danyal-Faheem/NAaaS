import type { ReactNode } from 'react';
import { useText } from '../i18n/Fill.tsx';
import { LANGUAGES, UIS, type Ui } from '../i18n/text.ts';

export function Header({ home, onSwitch, onAbout, news, search, filters }: {
  /** The map's address, on a page whose heading is something else. */
  home?: string;
  onSwitch: (ui: Ui) => void;
  onAbout?: () => void;
  news?: ReactNode;
  search?: ReactNode;
  /** Opens them in the one-column layout, beside the search. */
  filters?: ReactNode;
}) {
  const { ui, t } = useText();
  /** A place's page begins with its name, and has its figures above the list. */
  const start = home ? 'place-name' : 'list-title';
  return (
    <header className="masthead">
        <a
          className="skip"
          href={`#${start}`}
          onClick={(event) => {
            event.preventDefault(); // the address is the view's
            document.getElementById(start)?.focus();
          }}
        >
          {home ? t.ways.content : t.skip}
        </a>
        <div className="brand-line">
          {home ? (
            <a className="brand" href={home}>
              NAaaS
            </a>
          ) : (
            <h1 tabIndex={-1}>NAaaS</h1>
          )}
          <p className="tagline">{t.pageTitle.slice('NAaaS: '.length)}</p>
        </div>
        {news}
        {onAbout && (
          <button
            type="button"
            className="button about-button"
            aria-haspopup="dialog"
            onClick={(event) => {
              event.currentTarget.focus(); // Safari doesn't on a click, and the popup gives the focus back
              onAbout();
            }}
          >
            {t.about.open}
          </button>
        )}
        <label className="portal-language">
          <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
            <path d="M8 1.5a6.5 6.5 0 1 0 0 13 6.5 6.5 0 1 0 0-13M1.5 8h13M8 1.5c-4 4-4 9 0 13 4-4 4-9 0-13" />
          </svg>
          <span className="visually-hidden">{t.portalLanguage}</span>
          <select value={ui} onChange={(event) => onSwitch(event.target.value as Ui)}>
            {UIS.map((option) => (
              <option key={option} value={option} lang={option} dir={LANGUAGES[option].dir}>
                {LANGUAGES[option].name}
              </option>
            ))}
          </select>
        </label>
        {search}
        {filters}
    </header>
  );
}
