import type { Meta } from '../api-types.ts';
import { useText } from '../i18n/Fill.tsx';
import { format, languageName, newsName, showNews, type Ui } from '../i18n/text.ts';
import { languagesOf, type News } from '../url-state.ts';

const hasOwnNews = (ui: Ui, meta: Meta) => languagesOf(meta).some((l) => l.id === ui);

/**
 * Always in view, except in the one-column layout: the news shown, the portal's own language and all languages, each one click away. A portal without
 * news in its language says so in that place, and offers Urdu, which most of its readers know.
 */
export function NewsLanguage({ meta, news, onPick }: { meta: Meta; news: News; onPick: (choice: News) => void }) {
  const { ui, t } = useText();
  const hasNews = hasOwnNews(ui, meta);
  return (
    <div className="news-language">
      {!hasNews && <span>{format(t.news.noneYet, { language: languageName(ui, ui) })}</span>}
      <div className="switch" role="group" aria-label={t.news.label}>
        {[...new Set<News>([hasNews ? ui : 'ur', news, 'all'])].map((choice) => (
          <button key={choice} type="button" aria-pressed={choice === news} onClick={() => onPick(choice)}>
            {newsName(ui, choice)}
          </button>
        ))}
      </div>
    </div>
  );
}

/** What the switch says about a portal without news in its language, for the one-column layout, which has no switch. */
export function NoNewsYet({ meta, news, onPick }: { meta: Meta; news: News; onPick: (choice: News) => void }) {
  const { ui, t } = useText();
  if (hasOwnNews(ui, meta)) return null;
  return (
    <p className="none-yet">
      {format(t.news.noneYet, { language: languageName(ui, ui) })}{' '}
      {news !== 'ur' && (
        <button
          type="button"
          className="link"
          onClick={(event) => {
            event.currentTarget.form?.querySelector('select')?.focus(); // the button is about to go
            onPick('ur');
          }}
        >
          {showNews(ui, 'ur')}
        </button>
      )}
    </p>
  );
}
