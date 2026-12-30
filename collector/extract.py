#!/usr/bin/env python3
"""Stdlib article extraction and the publication-date priority chain.

Date priority (never sitemap lastmod):
  jsonld > meta article:published_time > listing date (api | feed_pubdate |
  sitemap_news_publication_date) > url_path > listing_day (the day a listing page prints, no time)
  > page_day (a day without a time in the page's script) > first_seen.

Body text: v0 rules for every Source, except Bol (urdu.bolnews.com, Elementor pages). On Bol, the article
body is the paragraphs inside the post_content widget; the v0 fallback (all <p>) also picked up the
"N hours ago" teaser widget, so Bol uses only post_content paragraphs (body_method p_post_content).
"""
import html as htmllib
import json
import re
from collections import Counter
from datetime import datetime, time, timedelta, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

PKT = timezone(timedelta(hours=5))
UTC = timezone.utc
ARTICLE_TYPES = {'newsarticle', 'article', 'reportagenewsarticle', 'blogposting', 'liveblogposting'}
SKIP_TAGS = {'script', 'style', 'nav', 'aside', 'footer', 'header', 'form', 'noscript',
             'figure', 'figcaption', 'svg', 'iframe', 'button', 'select', 'template'}
VOID_TAGS = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta',
             'param', 'source', 'track', 'wbr'}
POST_CLASS_TOKENS = {'post_content', 'elementor-widget-theme-post-content'}
# Sources whose body is only the <p> inside an element with one of these classes
BODY_CLASSES = {'bol': POST_CLASS_TOKENS, 'independent_urdu': {'field-name-body'}, 'express_urdu': {'story-text'},
                'dawn': {'story__content'}}
TITLE_DASH = r'\s+[-–—|]\s+'
TRACKING_RE = re.compile(r'^(utm_[a-z]+|fbclid|gclid|igshid|mc_cid|mc_eid)$', re.I)
SCRIPT_OPEN = re.compile(r'<script', re.I)
SCRIPT_CLOSE = re.compile(r'</script>', re.I)
JSONLD_TYPE = re.compile(r'.type=["\']application/ld\+json["\']', re.S | re.I)
UR_DATELINE = re.compile(r"^\s*([؀-ۿ][؀-ۿ\s‌()]{1,25}?)\s*[:：۔\-–]")
URL_DATE_ISO = re.compile(r'/((?:19|20)\d{2})([/-])(\d{1,2})\2(\d{1,2})/')  # /2026/12/28/ or /2026-12-28/
URL_DATE_DMY = re.compile(r'/(\d{1,2})-([A-Za-z]{3})-((?:19|20)\d{2})/')
MONTHS = {m: i for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun',
                                       'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], 1)}


def normalize_url(url):
    p = urlsplit(url.strip())
    path = p.path or '/'
    if len(path) > 1:
        path = path.rstrip('/')
    q = sorted((k, v) for k, v in parse_qsl(p.query, keep_blank_values=True)
               if not TRACKING_RE.match(k))
    return urlunsplit(('https', p.netloc.lower(), path, urlencode(q), ''))


def link(base, href):
    """The address a link leads to, or None when it isn't one, such as http://["""
    try:
        url = urljoin(base, href.strip())
        urlsplit(url)
        return url
    except ValueError:
        return None


def same_site(a, b):
    def host(u):
        n = urlsplit(u).netloc.lower()
        return n[4:] if n.startswith('www.') else n
    return host(a) == host(b)


def parse_dt(s, naive_tz=PKT):
    if not s:
        return None
    s = str(s).strip()
    try:
        dt = datetime.fromisoformat(s.replace('Z', '+00:00'))
    except ValueError:
        try:
            dt = parsedate_to_datetime(s)
        except (TypeError, ValueError, IndexError):
            return None
    if not 2000 <= dt.year <= datetime.now(UTC).year + 1:  # 0001-01-01 or 9999-12-31 stands for no date
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=naive_tz)
    return dt.astimezone(UTC)


def url_path_date(url):
    """Day-level date from /YYYY/MM/DD/, /YYYY-MM-DD/ or /DD-Mon-YYYY/ in the URL path. Returns (utc noon PKT, raw)."""
    m = URL_DATE_ISO.search(url)
    if m:
        try:
            d = datetime(int(m.group(1)), int(m.group(3)), int(m.group(4)), 12, tzinfo=PKT)
            return d.astimezone(UTC), m.group(0).strip('/')
        except ValueError:
            return None, None
    m = URL_DATE_DMY.search(url)
    if m:
        mon = MONTHS.get(m.group(2).lower())
        if mon:
            try:
                d = datetime(int(m.group(3)), mon, int(m.group(1)), 12, tzinfo=PKT)
                return d.astimezone(UTC), m.group(0).strip('/')
            except ValueError:
                pass
    return None, None


def clean_text(s):
    s = re.sub(r'<[^<>]+>', ' ', s or '')
    return ' '.join(htmllib.unescape(s).split())


def jsonld_blocks(html_text):
    """The contents of the page's JSON-LD scripts. In steps, since one pattern for the whole would read the
    rest of the page again for every script tag that is never closed."""
    out, pos = [], 0
    while m := SCRIPT_OPEN.search(html_text, pos):
        end = html_text.find('>', m.end())
        if end < 0:
            break
        pos = end + 1
        if JSONLD_TYPE.search(html_text, m.end(), end):
            close = SCRIPT_CLOSE.search(html_text, pos)
            if not close:
                break
            out.append(html_text[pos:close.start()])
            pos = close.end()
    return out


def jsonld_article(html_text):
    for block in jsonld_blocks(html_text):
        try:
            data = json.loads(block.strip(), strict=False)
            if '\\ud' in block.lower():  # some sites cut an emoji in half, and no file can hold a half
                data = json.loads(json.dumps(data, ensure_ascii=False).encode('utf-8', 'ignore'))
        except ValueError:
            continue
        stack = [data]
        while stack:
            x = stack.pop()
            if isinstance(x, list):
                stack.extend(x)
            elif isinstance(x, dict):
                t = x.get('@type')
                types = {str(v).lower() for v in (t if isinstance(t, list) else [t]) if v}
                if types & ARTICLE_TYPES:
                    return x
                if '@graph' in x:
                    stack.append(x['@graph'])
    return None


class PageParser(HTMLParser):
    def __init__(self, source=None):
        super().__init__(convert_charrefs=True)
        self.body_classes = BODY_CLASSES.get(source, POST_CLASS_TOKENS)
        self.meta = {}
        self.canonical = None
        self.title = None
        self.h1 = None
        self.paragraphs = []       # (text, inside article or main)
        self.post_paragraphs = []  # text of <p> inside the Source's body element (BODY_CLASSES)
        self._stack = []           # (tag, is a body element) for open non-void elements
        self._open = Counter()     # how many of each tag are in _stack, so that no tag needs a search of it
        self._open_posts = 0       # how many body elements are in _stack
        self._in_title = False
        self._in_h1 = None         # the open heading tag: h1, or h2 on some sites
        self._h1buf = []
        self._skip = 0
        self._cont = 0
        self._in_p = False
        self._pbuf = []
        self._p_in_cont = False
        self._p_in_post = False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or '') for k, v in attrs}
        if tag not in VOID_TAGS:
            is_post = bool(self.body_classes & set(a.get('class', '').split()))
            self._stack.append((tag, is_post))
            self._open[tag] += 1
            self._open_posts += is_post
        if tag == 'meta':
            key = (a.get('property') or a.get('name') or a.get('itemprop') or '').strip().lower()
            if key and 'content' in a:
                self.meta.setdefault(key, a['content'])
        elif tag == 'link':
            if 'canonical' in a.get('rel', '').lower() and a.get('href') and not self.canonical:
                self.canonical = a['href']
        elif tag == 'title':
            self._in_title = True
        elif self.h1 is None and (tag == 'h1' or tag == 'h2' and 'zm-post-title' in a.get('class', '').split()):
            self._in_h1 = tag
            self._h1buf = []
        elif tag in ('article', 'main'):
            self._cont += 1
        elif tag in SKIP_TAGS:
            self._skip += 1
        elif tag == 'p' and self._skip == 0:
            self._in_p = True
            self._pbuf = []
            self._p_in_cont = self._cont > 0
            self._p_in_post = self._open_posts > 0

    def handle_endtag(self, tag):
        closed = None
        while self._open[tag] and closed != tag:  # it closes everything opened inside it as well
            closed, is_post = self._stack.pop()
            self._open[closed] -= 1
            self._open_posts -= is_post
        if tag == 'title':
            self._in_title = False
        elif tag == self._in_h1:
            self.h1 = ' '.join(''.join(self._h1buf).split()) or None
            self._in_h1 = None
        elif tag in ('article', 'main'):
            self._cont = max(0, self._cont - 1)
        elif tag in SKIP_TAGS:
            self._skip = max(0, self._skip - 1)
        elif tag == 'p' and self._in_p:
            text = ' '.join(''.join(self._pbuf).split())
            if text:
                self.paragraphs.append((text, self._p_in_cont))
                if self._p_in_post:
                    self.post_paragraphs.append(text)
            self._in_p = False

    def handle_data(self, data):
        if self._in_title:
            self.title = (self.title or '') + data
        if self._in_h1:
            self._h1buf.append(data)
        if self._in_p and self._skip == 0:
            self._pbuf.append(data)


def choose_body(page, jsonld_body, source=None):
    if source == 'bol':
        # Elementor pages: teaser widgets sit outside post_content. Never fall back to all <p> for Bol.
        return 'p_post_content', '\n'.join(page.post_paragraphs)
    if source in BODY_CLASSES:
        return 'p_body_class', '\n'.join(page.post_paragraphs)
    cont = '\n'.join(t for t, inside in page.paragraphs if inside)
    allp = '\n'.join(t for t, _ in page.paragraphs)
    cands = []
    if jsonld_body:
        cands.append(('jsonld_articleBody', clean_text(jsonld_body)))
    cands.append(('p_in_article', cont))
    cands.append(('p_all', allp))
    for name, text in cands:
        if len(text) >= 300:
            return name, text
    return max(cands, key=lambda c: len(c[1]))


EN_DATELINE_EXT = re.compile(r"^\s*([A-Z][A-Z .'\-]{1,30}?)\s*(?:,\s*[A-Za-z]{3,9}\.?\s+\d{1,2}\s*)?(?:\([A-Za-z]{2,6}\)\s*)?[:：]")


def dateline(body):
    """Extended: also CITY, Mon DD (AGENCY): wire datelines (APP style)."""
    head = (body or '')[:60]
    m = EN_DATELINE_EXT.match(head) or UR_DATELINE.match(head)
    return m.group(1).strip() if m else None


def arabic_ratio(text):
    letters = arabic = 0
    for ch in text or '':
        if ch.isalpha():
            letters += 1
            o = ord(ch)
            if 0x0600 <= o <= 0x06FF or 0x0750 <= o <= 0x077F or 0xFB50 <= o <= 0xFDFF or 0xFE70 <= o <= 0xFEFF:
                arabic += 1
    return round(arabic / letters, 3) if letters else None


def ai_optout(page):
    rb = (page.meta.get('robots', '') + ' ' + page.meta.get('googlebot', '')).lower()
    if 'noai' in rb or 'noimageai' in rb:
        return True
    return page.meta.get('tdm-reservation', '').strip() == '1'


def letters(text):
    return re.sub(r'[\W_]+', '', htmllib.unescape(text or ''))


def best_title(art, page):
    """The headline as the page itself writes it where that has the same letters: what sites write for search engines
    often lacks the punctuation ("Trump s strikes" in most of Express Tribune's)."""
    title, heading = whole_title(art, page), ' '.join(htmllib.unescape(page.h1 or '').split())
    return heading if heading and letters(heading) == letters(title) else title


def whole_title(art, page):
    """Headline, og:title, h1 or <title>, as one line. A headline cut off with an ellipsis (Nai Baat's
    JSON-LD) gives way to a whole one, best of all one with the same beginning: some og:titles are in English."""
    found = [' '.join(str(v).split()).lstrip('\u2022 ') for v in
             ((art or {}).get('headline'), page.meta.get('og:title'), page.h1, page.title)
             if v and str(v).strip()]
    if not found:
        return None
    if found[0].endswith(('...', '\u2026')):
        head = found[0].rstrip('.\u2026 ')
        whole = [t for t in found[1:] if not t.endswith(('...', '\u2026')) and len(t) > len(head)
                 and not t.startswith((head + '\u2026', head + '...'))]
        return next((t for t in whole if t.startswith(head)), whole[0] if whole else found[0])
    line = [' '.join(htmllib.unescape(v or '').split()) for v in (found[0], page.meta.get('og:site_name'), page.h1, page.title)]
    return without_site_name(*line)


def without_site_name(title, site, h1, page_title):
    """Many sites write "Headline - Site name" or "Site name - Headline" for search engines, some cut to a length,
    and the whole headline alone as the page's heading. What the heading leaves out must be the shorter part: on some
    pages the heading is the site's name."""
    if site:
        for part in (r'^' + re.escape(site) + TITLE_DASH, TITLE_DASH + re.escape(site) + r'$'):
            title = re.sub(part, '', title) or title
    if h1.startswith(title) and h1 in page_title:  # some sites have the date in their heading
        return h1
    if len(h1) > len(title) / 2 and (re.match(TITLE_DASH, title[len(h1):]) if title.startswith(h1)
                                     else title.endswith(h1) and re.search(TITLE_DASH + '$', title[:-len(h1)])):
        return h1
    return title


def gives_the_time(listed, dt):
    """True when the page gives only the day (read as midnight in Pakistan) and the listing a time on that day, in Pakistan
    or, where the site keeps its clock on UTC, there."""
    day = dt.astimezone(PKT)
    return listed is not None and day.time() == time(0) and day.date() in (listed.astimezone(PKT).date(), listed.date())


# Until about the end of October 2026 this site gave the time in Pakistan and called it UTC. Read so, the day agrees with
# the one in the address of all 3,320 Articles from January to October; as UTC a third are a day late.
PAKISTAN_TIME_UNTIL = {'urdu.92newshd.tv': datetime(2026, 11, 1, tzinfo=UTC)}


def right_clock(url, dt):
    return dt - PKT.utcoffset(None) if dt < PAKISTAN_TIME_UNTIL.get(urlsplit(url).netloc, dt) else dt


# Jang gives an Article's day only in a script, for its statistics
PAGE_DAY = re.compile(r"'publish_date'\s*:\s*'(\d{1,2}-[A-Z][a-z]{2}-\d{4})'")


def pick_published(url, art, page, hint, html=''):
    """Return (raw, source, utc datetime) following the priority chain."""
    timed = hint.get('hint_source') in ('api', 'feed_pubdate', 'sitemap_news_publication_date')
    listed = hint.get('hint_utc') if timed else None
    for raw, source in (((art or {}).get('datePublished'), 'jsonld'),
                        (page.meta.get('article:published_time'), 'meta_article_published_time')):
        dt = parse_dt(str(raw)) if raw else None
        if dt:
            dt = right_clock(url, dt)
            return (hint['hint_raw'], hint['hint_source'], listed) if gives_the_time(listed, dt) else (str(raw), source, dt)
    if listed:
        return hint['hint_raw'], hint['hint_source'], listed
    ud, raw = url_path_date(url)
    if ud:
        return raw, 'url_path', ud
    if hint.get('hint_source') == 'listing_day' and hint.get('hint_utc'):
        return hint['hint_raw'], 'listing_day', hint['hint_utc']  # midnight in Pakistan: a day without a time
    if stated := PAGE_DAY.search(html):
        try:
            return stated[1], 'page_day', datetime.strptime(stated[1], '%d-%b-%Y').replace(tzinfo=PKT).astimezone(UTC)
        except ValueError:
            pass  # 31-Feb-2026
    return None, None, None
