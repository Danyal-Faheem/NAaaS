#!/usr/bin/env python3
"""Route discovery per Source. Every request goes through the polite Host client (robots, 2 s / Crawl-delay).

Each route returns candidate dicts: url, hint_raw, hint_source, hint_utc, lastmod.
Publication hints come only from the listing itself (news sitemap publication_date, RSS pubDate,
WP date_gmt, or a date in the URL path). Sitemap lastmod is recorded but never used as a publication date;
it is only used to choose which URLs to fetch.
"""
import html as htmllib
import json
import re
import sys
import os
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract import PKT, UTC, parse_dt, url_path_date  # noqa: E402

# No \s* beside the text: unesc strips it, and on a long run of spaces the pattern would take minutes
LOC_RE = re.compile(r'<loc>([^<]+)</loc>')
LASTMOD_RE = re.compile(r'<lastmod>([^<]+)</lastmod>')
PUB_RE = re.compile(r'<(?:news:)?publication_date>([^<]+)</')
NATION_CHILD_RE = re.compile(r'sitemap_(\d{4}-\d{2}-\d{2})\.xml')


def blocks(text, tag, attrs=False):
    """What stands between each <tag> and the next </tag>. With `attrs` the opening tag may carry attributes.
    Plain searches: a pattern would read the whole rest of the text again for every tag that is never closed."""
    out, pos = [], 0
    while True:
        pos = text.find(f'<{tag}' if attrs else f'<{tag}>', pos)
        if pos < 0:
            return out
        pos += len(tag) + 1
        if text[pos:pos + 1] != '>' and not text[pos:pos + 1].isspace():
            continue  # a longer name, such as <items>
        start = text.find('>', pos) + 1
        end = text.find(f'</{tag}>', start)
        if not start or end < 0:
            return out
        out.append(text[start:end])
        pos = end


def inner(text, tag):
    """The clean text of the first <tag> that is closed, or None."""
    start = text.find(f'<{tag}>')
    end = text.find(f'</{tag}>', start)
    return unesc(text[start + len(tag) + 2:end]) if 0 <= start < end else None


def unesc(s):
    s = s.strip()
    m = re.match(r'^<!\[CDATA\[(.*)\]\]>$', s, re.S)
    if m:
        s = m.group(1).strip()
    return htmllib.unescape(s)


def cand(url, hint_raw=None, hint_source=None, hint_utc=None, lastmod=None):
    return {'url': url, 'hint_raw': hint_raw, 'hint_source': hint_source,
            'hint_utc': hint_utc, 'lastmod': lastmod}


def urlset_entries(data):
    out = []
    for block in blocks(data or '', 'url'):
        m = LOC_RE.search(block)
        if not m:
            continue
        pub = PUB_RE.search(block)
        lm = LASTMOD_RE.search(block)
        out.append({'loc': unesc(m.group(1)),
                    'pub': unesc(pub.group(1)) if pub else None,
                    'lastmod': unesc(lm.group(1)) if lm else None})
    return out


def index_children(data):
    out = []
    for block in blocks(data or '', 'sitemap'):
        m = LOC_RE.search(block)
        lm = LASTMOD_RE.search(block)
        if m:
            out.append({'loc': unesc(m.group(1)), 'lastmod': unesc(lm.group(1)) if lm else None})
    return out


def get_text(h, path_or_url, notes):
    url = path_or_url if path_or_url.startswith('http') else f'https://{h.host}{path_or_url}'
    r = h.get(url, accept='application/xml,text/xml,application/rss+xml,*/*;q=0.5')
    if r is None:
        notes.append(f'NOT FETCHED (robots/off-host): {url}')
        return None
    if r.status != 200 or not r.body:
        notes.append(f'FAILED {url} status={r.status} err={r.err} bytes={len(r.body)}')
        return None
    if r.err:
        notes.append(f'PARTIAL {url}: {r.err}')
    return r.text


def news_sitemap(h, path, window_start, notes):
    """Google News style sitemap: publication_date present on each URL."""
    text = get_text(h, path, notes)
    ents = urlset_entries(text)
    out = []
    for e in ents:
        dt = parse_dt(e['pub'])
        if dt and dt >= window_start:
            out.append(cand(e['loc'], e['pub'], 'sitemap_news_publication_date', dt, e['lastmod']))
    notes.append(f'news sitemap {path}: urls={len(ents)} with_pub={sum(1 for e in ents if e["pub"])} in_window={len(out)}')
    return out


def wp_api(h, window_start, notes):
    """WordPress REST posts filtered by date; date_gmt is the listing date (source 'api')."""
    after = (window_start - timedelta(days=1)).strftime('%Y-%m-%dT%H:%M:%S')
    out, page, total_pages, seen = [], 1, None, 0
    while True:
        url = (f'https://{h.host}/wp-json/wp/v2/posts?per_page=100&page={page}'
               f'&_fields=id,link,date_gmt&after={after}')
        r = h.get(url, accept='application/json')
        if r is None:
            notes.append('WP API: request not allowed by robots')
            break
        if r.status != 200 or r.err:
            notes.append(f'WP API page {page} status={r.status} err={r.err}')
            break
        if total_pages is None:
            total_pages = int(r.headers.get('x-wp-totalpages', '1') or 1)
            notes.append(f'WP API total posts={r.headers.get("x-wp-total")} pages={total_pages}')
        items = json.loads(r.body.decode('utf-8', 'replace'))
        if not items:
            break
        for it in items:
            seen += 1
            dt = parse_dt(it.get('date_gmt'), naive_tz=UTC)
            if dt and dt >= window_start and it.get('link'):
                out.append(cand(it['link'], it['date_gmt'], 'api', dt))
        page += 1
        if page > total_pages:
            break
    notes.append(f'WP API: listed={seen} in_window={len(out)}')
    return out


def index_urlset(h, index_path, child_substr, window_start, notes, stop_when_out=True):
    """Sitemap index -> child urlsets whose URLs carry dates in their paths (newest child first)."""
    kids = [c['loc'] for c in index_children(get_text(h, index_path, notes))
            if child_substr in c['loc']]
    out, seen_hits = [], False
    for loc in kids:
        ents = urlset_entries(get_text(h, loc, notes))
        hits = []
        for e in ents:
            ud, raw = url_path_date(e['loc'])
            if ud and ud >= window_start:
                hits.append(cand(e['loc'], raw, 'url_path', ud, e['lastmod']))
        out.extend(hits)
        notes.append(f'child {loc}: urls={len(ents)} in_window={len(hits)}')
        if hits:
            seen_hits = True
        elif seen_hits and stop_when_out:
            notes.append('stopped at first child with no in-window URLs (children are newest-first)')
            break
    return out


def nation_daily(h, index_path, window_start, notes):
    """Nation publishes one sitemap per day (sitemap_YYYY-MM-DD.xml); URL paths carry DD-Mon-YYYY."""
    start_day = window_start.astimezone(PKT).date()
    kids = []
    for c in index_children(get_text(h, index_path, notes)):
        m = NATION_CHILD_RE.search(c['loc'])
        if m and datetime.strptime(m.group(1), '%Y-%m-%d').date() >= start_day:
            kids.append(c['loc'])
    kids = list(dict.fromkeys(kids))
    out = []
    for loc in kids:
        ents = urlset_entries(get_text(h, loc, notes))
        for e in ents:
            ud, raw = url_path_date(e['loc'])
            if ud and ud >= window_start:
                out.append(cand(e['loc'], raw, 'url_path', ud, e['lastmod']))
    notes.append(f'daily sitemaps in window={len(kids)} candidates={len(out)}')
    return out


def rss(h, path, window_start, notes, exclude_substr=None):
    text = get_text(h, path, notes) or ''
    out, n = [], 0
    for block in blocks(text, 'item', attrs=True):
        n += 1
        link = inner(block, 'link')
        if link is None:
            continue
        if exclude_substr and exclude_substr in link:
            continue
        raw = inner(block, 'pubDate')
        dt = parse_dt(raw)
        if dt and dt >= window_start:
            out.append(cand(link, raw, 'feed_pubdate', dt))
    notes.append(f'rss {path}: items={n} candidates={len(out)} (exclude={exclude_substr})')
    return out


def lastmod_children(h, index_path, child_substr, url_substr, window_start, notes):
    """Drupal-style sitemap pages with lastmod only. lastmod selects URLs to fetch; pub date comes from the article."""
    kids = [c['loc'] for c in index_children(get_text(h, index_path, notes))
            if child_substr in c['loc']]
    out, total = [], 0
    for loc in kids:
        ents = urlset_entries(get_text(h, loc, notes))
        total += len(ents)
        for e in ents:
            if url_substr and url_substr not in e['loc']:
                continue
            lm = parse_dt(e['lastmod']) if e['lastmod'] else None
            if lm and lm >= window_start:
                out.append(cand(e['loc'], None, None, None, e['lastmod']))
    notes.append(f'lastmod children {len(kids)}: urls={total} selected={len(out)} (url filter={url_substr})')
    return out


def discover(h, route, window_start, notes):
    kind = route[0]
    if kind == 'news':
        return news_sitemap(h, route[1], window_start, notes)
    if kind == 'wp':
        return wp_api(h, window_start, notes)
    if kind == 'index_urlset':
        return index_urlset(h, route[1], route[2], window_start, notes)
    if kind == 'nation_daily':
        return nation_daily(h, route[1], window_start, notes)
    if kind == 'rss':
        return rss(h, route[1], window_start, notes, exclude_substr=route[2])
    if kind == 'lastmod':
        return lastmod_children(h, route[1], route[2], route[3], window_start, notes)
    raise ValueError(f'unknown route {kind}')
