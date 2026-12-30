import { useEffect, useState } from 'react';
import { useText } from '../i18n/Fill.tsx';
import { inPage } from '../place/address.ts';

/** A finger gets the phone's own menu. Elsewhere the address is copied, and where neither works the page goes there, so that the browser shows it. */
async function send(href: string): Promise<'copied' | null> {
  const { href: url } = new URL(href, location.href);
  if (matchMedia('(pointer: coarse)').matches && 'share' in navigator) {
    try {
      await navigator.share({ title: document.title, url });
      return null;
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') return null; // the reader closed the menu
    }
  }
  try {
    await navigator.clipboard.writeText(url);
    return 'copied';
  } catch {
    location.assign(url);
    return null;
  }
}

/** A link to what is on the screen. Any other press than a plain one treats it as the link that it is. */
export function Share({ href }: { href: string }) {
  const { t } = useText();
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 2500);
    return () => clearTimeout(timer);
  }, [copied]);
  return (
    <span className="share">
      <a href={href} onClick={inPage(() => void send(href).then((done) => setCopied(done === 'copied')))}>
        <span>{copied ? t.share.copied : t.share.link}</span>
        <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
          <path d={copied ? 'M4 10.5 8 14.5 16 5.5' : 'M10 12.5V3M6.5 6 10 2.5 13.5 6M5 9H4v8h12V9h-1'} fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinejoin="round" />
        </svg>
      </a>
      <span className="visually-hidden" role="status">
        {copied && t.share.copied}
      </span>
    </span>
  );
}
