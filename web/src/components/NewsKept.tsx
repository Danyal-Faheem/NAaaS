import { Fill, useText } from '../i18n/Fill.tsx';
import { languageName, showNews } from '../i18n/text.ts';
import type { useNews } from '../page.tsx';

/** Says that the news stayed in another language when the portal's changed. */
export function NewsKept({ news: { news, usual, pick, kept }, onPicked }: {
  news: ReturnType<typeof useNews>;
  /** The button is about to go, so the focus needs another place. */
  onPicked: () => void;
}) {
  const { ui, t } = useText();
  if (!kept) return null;
  return (
    <p className="news-note" role="status">
      <Fill text={t.news.kept} values={{ language: languageName(ui, news) }} />{' '}
      <button
        type="button"
        className="link"
        onClick={() => {
          pick(usual);
          onPicked();
        }}
      >
        {showNews(ui, usual)}
      </button>
    </p>
  );
}
