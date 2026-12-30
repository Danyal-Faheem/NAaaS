import { Component, useEffect, type ReactNode } from 'react';
import { UiContext, useText } from '../i18n/Fill.tsx';
import { setPageLanguage } from '../i18n/text.ts';
import { here } from '../languages.ts';

function Message() {
  const { ui, t } = useText();
  useEffect(() => {
    document.title = t.pageTitle;
    setPageLanguage(ui);
  }, [ui, t]);
  return (
    <main className="waiting">
      <div className="problem" role="alert">
        <p>{t.broken.text}</p>
        <div className="problem-actions">
          <button type="button" className="button" onClick={() => location.reload()}>
            {t.broken.again}
          </button>
        </div>
      </div>
    </main>
  );
}

/** In place of a page that can't be shown, so it takes its language from the address itself. */
export const Broken = () => (
  <UiContext value={here().ui}>
    <Message />
  </UiContext>
);

/** Without it, an error while drawing would leave an empty page. */
export class Boundary extends Component<{ children: ReactNode }, { broken: boolean }> {
  override state = { broken: false };

  static getDerivedStateFromError() {
    return { broken: true };
  }

  override render() {
    return this.state.broken ? <Broken /> : this.props.children;
  }
}
