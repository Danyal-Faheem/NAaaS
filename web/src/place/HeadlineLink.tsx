import type { Article } from '../api-types.ts';
import { webAddress } from '../format.ts';
import { headlineLang, styleOf } from '../i18n/text.ts';

/** The publisher's own headline, set by its own letters, that leads to the Article. */
export function HeadlineLink({ article: { lang, title, url } }: { article: Pick<Article, 'title' | 'lang' | 'url'> }) {
  const href = webAddress(url);
  const text = <bdi {...styleOf(headlineLang(lang, title))}>{title}</bdi>;
  return href ? (
    <a href={href} target="_blank" rel="noopener noreferrer" className="stand-out-headline">
      {text}
    </a>
  ) : (
    text
  );
}
