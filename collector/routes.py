"""Route discovery for the collector: poll routes, archive enumeration and archive units.

Every request goes through polite.Host (robots.txt via Protego, spacing, redirects). The date of a
candidate is a publication date from the listing (news:publication_date, RSS pubDate, WP
date_gmt) or the URL path; sitemap lastmod only selects URLs and is never a publication date.
"""
import html as htmllib
import json
import re
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit

import discover as D
import extract as X
from polite import Blocked  # noqa: F401  (re-exported for callers)

POLL_LOOKBACK = timedelta(days=3)


class RouteFailed(Exception):
    """An index or API page could not be read; the caller must retry, not treat it as empty."""


class UnitFailed(Exception):
    """A unit (sitemap child or WP page) could not be read; the caller retries it with a limit."""


class Cand:
    __slots__ = ('url', 'ts', 'hint_source', 'hint_raw', 'lastmod', 'title', 'content', 'item_xml')

    def __init__(self, url, ts=None, hint_source=None, hint_raw=None, lastmod=None, title=None,
                 content=None, item_xml=None):
        self.url, self.ts, self.hint_source, self.hint_raw = url, ts, hint_source, hint_raw
        self.lastmod, self.title, self.content, self.item_xml = lastmod, title, content, item_xml


def _url(h, path):
    if path.startswith(f'http://{h.host}/'):  # a listed http address; the redirect to https would be refused
        return 'https://' + path[len('http://'):]
    return path if path.startswith('http') else f'https://{h.host}{path}'


def fetch_text(h, path, mode, accept='application/xml,text/xml,application/rss+xml,*/*;q=0.5', form=None):
    """Return body text, or None when the URL is off-host, disallowed, or not a 200 with a body."""
    h.mode = mode
    r = h.get(_url(h, path), accept=accept, kind=mode, form=form)
    if r is None or r.status != 200 or not r.body or r.err:
        return None
    return r.text


def fetch_json(h, url, mode):
    h.mode = mode
    r = h.get(url, accept='application/json', kind=mode)
    if r is None or r.status != 200 or not r.body or r.err:
        return None, None
    return json.loads(r.body.decode('utf-8', 'replace')), r


HTML_ACCEPT = 'text/html,application/xhtml+xml,*/*;q=0.5'
# Archive kinds that list every Article of a day. A listing or dated page shows only some, so nothing left to
# fetch there does not mean the day is complete. A search for one section and day shows all of them.
WHOLE_DAYS = {'children', 'nation_daily', 'wp_pages', 'form'}


# Month names as Pashto and Urdu sites print them, and their digits
MONTHS = {name: month for month, names in {
    'Jan': 'جنوري جنوری', 'Feb': 'فبروري فبروری فروری', 'Mar': 'مارچ', 'Apr': 'اپرېل اپریل', 'May': 'مې می مئی', 'Jun': 'جون',
    'Jul': 'جولای جولائی', 'Aug': 'اګست اگست', 'Sep': 'سېپتمبر سپتمبر ستمبر', 'Oct': 'اکتوبر', 'Nov': 'نومبر', 'Dec': 'ډيسمبر دسمبر',
}.items() for name in names.split()}
DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹', '0123456789')


def listing_day(text):
    """Midnight PKT of a date as listing pages print it (2026-12-28, 28/12/2026, Dec 28, 2026, 28 Dec, 2026
    or دسمبر ۲۸, ۲۰۲۶), else None."""
    text = ' '.join(MONTHS.get(word, word) for word in (text or '').translate(DIGITS).split())
    for size, fmt in ((10, '%Y-%m-%d'), (None, '%d/%m/%Y'), (None, '%b %d, %Y'), (None, '%d %b, %Y')):
        try:
            return datetime.strptime(text[:size], fmt).replace(tzinfo=X.PKT).astimezone(X.UTC)
        except ValueError:
            continue
    return None


def listing_cands(h, text, item_re, ts=None):
    """Article links on a listing page, this host only. `item_re` names the link `url` and, when the page
    prints one beside each link, its date `day`; without that, `ts` (the date of a dated page) is used.
    The listing date orders the back-fill, and dates an Article whose own page gives no date."""
    out = {}
    for m in re.finditer(item_re, text, re.S):
        url = X.link(f'https://{h.host}/', D.unesc(m.group('url')))
        if not url or urlsplit(url).netloc != h.host:
            continue
        day = m.groupdict().get('day')
        when = listing_day(day) if day else ts
        out.setdefault(url, Cand(url, when, 'listing_day' if when else None,
                                 when.astimezone(X.PKT).date().isoformat() if when else None))
    return list(out.values())


def entry_cand(e):
    """Candidate from a sitemap urlset entry. Publication hint first, then the URL path, then lastmod."""
    pub = X.parse_dt(e['pub']) if e.get('pub') else None
    if pub:
        return Cand(e['loc'], pub, 'sitemap_news_publication_date', e['pub'], e.get('lastmod'))
    ud, raw = X.url_path_date(e['loc'])
    if ud:
        return Cand(e['loc'], ud, 'url_path', raw, e.get('lastmod'))
    lm = X.parse_dt(e['lastmod']) if e.get('lastmod') else None
    return Cand(e['loc'], lm, None, None, e.get('lastmod'))


def _recent(c, now):
    """Poll filter: a candidate needs a date, and the date must fall in the poll lookback."""
    return c.ts is not None and c.ts >= now - POLL_LOOKBACK


def _dedupe_locs(children):
    """The Nation's index repeats some daily sitemaps; keep the first entry per URL."""
    seen, out = set(), []
    for ch in children:
        if ch['loc'] not in seen:
            seen.add(ch['loc'])
            out.append(ch)
    return out


def _sort_children(children, number_re, order):
    """Children newest first. order: number_asc (Tribune posts-1 and Pakistan Today articles-1 are newest),
    number_desc (92 Urdu post-56 is newest), lastmod_desc (index lastmod, then number)."""
    def num(ch):
        m = re.search(number_re, ch['loc'])
        return int(m.group(1) or 1) if m and m.groups() else None  # Yoast's first file has no number

    def lm(ch):
        d = X.parse_dt(ch['lastmod']) if ch.get('lastmod') else None
        return d.timestamp() if d else 0.0

    kids = [ch for ch in children if num(ch) is not None]
    if order == 'number_asc':
        return sorted(kids, key=num)
    if order == 'number_desc':
        return sorted(kids, key=num, reverse=True)
    return sorted(kids, key=lambda ch: (lm(ch), num(ch)), reverse=True)


# ---- poll routes -------------------------------------------------------------------------------
def poll_route(h, route, now, notes):
    kind = route[0]
    if kind == 'rss':
        return _poll_rss(h, route[1], route[2], notes)
    if kind == 'listing':
        text = fetch_text(h, route[1], 'poll', HTML_ACCEPT)
        out = listing_cands(h, text, route[2]) if text else []
        notes.append(f'listing {route[1]} links={len(out)}')
        if not out:  # a listing is never empty: the page or its markup has changed
            raise RouteFailed(f'listing {route[1]}: no links')
        return out
    if kind == 'sitemap_news':
        text = fetch_text(h, route[1], 'poll')
        ents = D.urlset_entries(text) if text else []
        notes.append(f'sitemap_news {route[1]} urls={len(ents)}')
        return [c for c in map(entry_cand, ents) if _recent(c, now)]
    if kind == 'sitemap_urlset':
        text = fetch_text(h, route[1], 'poll')
        ents = D.urlset_entries(text) if text else []
        only = route[2].get('only')
        out = [entry_cand(e) for e in ents if not only or only in e['loc']]
        notes.append(f'urlset {route[1]} urls={len(ents)} kept={len(out)}')
        return [c for c in out if _recent(c, now)]
    if kind == 'index_children':
        index, number_re, k, order = route[1], route[2], route[3], route[4]
        text = fetch_text(h, index, 'poll')
        kids = _sort_children(D.index_children(text) if text else [], number_re, order)[:k]
        out = []
        for ch in kids:
            t = fetch_text(h, ch['loc'], 'poll')
            ents = D.urlset_entries(t) if t else []
            out += [c for c in map(entry_cand, ents) if _recent(c, now)]
            notes.append(f'child {ch["loc"]} urls={len(ents)}')
        return out
    if kind == 'nation_daily_latest':
        text = fetch_text(h, route[1], 'poll')
        today = now.astimezone(X.PKT).date()
        days = {today, today - timedelta(days=1)}
        out = []
        for ch in (D.index_children(text) if text else []):
            m = D.NATION_CHILD_RE.search(ch['loc'])
            if not m or datetime.strptime(m.group(1), '%Y-%m-%d').date() not in days:
                continue
            t = fetch_text(h, ch['loc'], 'poll')
            ents = D.urlset_entries(t) if t else []
            out += [c for c in map(entry_cand, ents) if _recent(c, now)]
            notes.append(f'daily {m.group(1)} urls={len(ents)}')
        return out
    if kind == 'wp_latest':
        url = f'https://{h.host}/wp-json/wp/v2/posts?per_page={route[1]}&_fields=id,link,date_gmt'
        items, _ = fetch_json(h, url, 'poll')
        out = wp_items(items or [])
        notes.append(f'wp latest items={len(out)}')
        return out
    raise ValueError(f'unknown poll route {kind}')


def item_body(block):
    """The full text a feed item carries, or its description, still as HTML."""
    body = D.inner(block, 'content:encoded')
    return D.inner(block, 'description') if body is None else body


def _poll_rss(h, path, opts, notes):
    text = fetch_text(h, path, 'poll')
    if not text:
        notes.append(f'rss {path}: no body')
        return []
    only = opts.get('only')
    out = []
    items = D.blocks(text, 'item', attrs=True)
    for block in items:
        link = D.inner(block, 'link')
        if link is None:
            continue
        if only and only not in link:
            continue
        raw = D.inner(block, 'pubDate')
        ts = X.parse_dt(raw) if raw else None
        out.append(Cand(link, ts, 'feed_pubdate' if ts else None, raw,
                        title=D.inner(block, 'title'), content=item_body(block), item_xml=block))
    notes.append(f'rss {path}: items={len(items)} kept={len(out)}')
    return out


def wp_items(items):
    out = []
    for it in items:
        link = it.get('link')
        if not link:
            continue
        ts = X.parse_dt(it.get('date_gmt'), naive_tz=X.UTC) if it.get('date_gmt') else None
        out.append(Cand(link, ts, 'api' if ts else None, it.get('date_gmt')))
    return out


# ---- archive ----------------------------------------------------------------------------------
def days_back(last, first):
    """The days from `last` back to `first`, as YYYY-MM-DD."""
    return [(last - timedelta(days=n)).isoformat() for n in range((last - first).days + 1)]


def enumerate_archive(h, route, window_start, notes):
    """Return archive units, newest first: dicts with kind and either url or page."""
    kind = route[0]
    if kind == 'listing':  # (kind, item_re, [paths])
        units = [{'kind': 'listing', 'url': p, 're': route[1], 'day': None} for p in route[2]]
        notes.append(f'listing pages={len(units)}')
        return units
    if kind == 'dated':  # (kind, first day, item_re, [paths with {day}])
        since, item_re, paths = route[1], route[2], route[3]
        first = max(date.fromisoformat(since), window_start.astimezone(X.PKT).date())
        units = [{'kind': 'listing', 'url': p.format(day=d), 're': item_re, 'day': d}
                 for d in days_back(datetime.now(X.PKT).date(), first) for p in paths]
        notes.append(f'dated pages since {first} units={len(units)}')
        return units
    if kind == 'form':  # (kind, first day, last day, item_re, path, [fields with {day}])
        first, last, item_re, path, forms = route[1:]
        units = [{'kind': 'listing', 'url': path, 'form': f.format(day=d), 're': item_re, 'day': d}
                 for d in days_back(date.fromisoformat(last), date.fromisoformat(first)) for f in forms]
        notes.append(f'searches {first} to {last} units={len(units)}')
        return units
    if kind == 'children':
        index, number_re, order = route[1], route[2], route[3]
        text = fetch_text(h, index, 'archive')
        if not text:
            raise RouteFailed(f'archive index {index}: no body')
        kids = _sort_children(_dedupe_locs(D.index_children(text)), number_re, order)
        if len(route) > 4:
            kids = kids[:route[4]]
        units, skipped = [], 0
        for ch in kids:
            lm = X.parse_dt(ch['lastmod']) if ch.get('lastmod') else None
            if lm and lm < window_start:
                skipped += 1
                continue
            units.append({'kind': 'urlset', 'url': ch['loc'], 'ts': lm})
        notes.append(f'archive children of {index}: total={len(kids)} units={len(units)} '
                     f'skipped_by_index_lastmod={skipped}')
        return units
    if kind == 'nation_daily':
        text = fetch_text(h, route[1], 'archive')
        if text is None:
            raise RouteFailed(f'nation index {route[1]}: no body')
        start_day = window_start.astimezone(X.PKT).date()
        units = []
        for ch in _dedupe_locs(D.index_children(text) if text else []):
            m = D.NATION_CHILD_RE.search(ch['loc'])
            if not m:
                continue
            day = datetime.strptime(m.group(1), '%Y-%m-%d').date()
            if day >= start_day:
                units.append({'kind': 'urlset', 'url': ch['loc'],
                              'ts': datetime(day.year, day.month, day.day, 12, tzinfo=X.PKT).astimezone(X.UTC)})
        units.sort(key=lambda u: u['ts'], reverse=True)
        notes.append(f'nation daily units in window={len(units)}')
        return units
    if kind == 'wp_pages':
        per_page = route[1]
        after = window_start.strftime('%Y-%m-%dT%H:%M:%S')
        url = (f'https://{h.host}/wp-json/wp/v2/posts?per_page={per_page}&page=1'
               f'&_fields=id,link,date_gmt&after={after}')
        h.mode = 'archive'
        r = h.get(url, accept='application/json', kind='archive')
        if r is None or r.status != 200 or r.err:
            raise RouteFailed(f'wp archive page 1 status={getattr(r, "status", None)}')
        total = int(r.headers.get('x-wp-totalpages', '0') or 0)
        notes.append(f'wp archive since {after} total_pages={total} total_items={r.headers.get("x-wp-total")}')
        return [{'kind': 'wp', 'page': p, 'per_page': per_page, 'after': after} for p in range(1, total + 1)]
    raise ValueError(f'unknown archive route {kind}')


def expand_unit(h, unit, window_start, notes):
    """Candidates for one archive unit (a child sitemap or a WP page)."""
    h.mode = 'archive'
    if unit['kind'] == 'urlset':
        t = fetch_text(h, unit['url'], 'archive')
        if t is None:
            raise UnitFailed(unit['url'])
        ents = D.urlset_entries(t)
        out = []
        for e in ents:
            c = entry_cand(e)
            if c.ts is not None and c.ts >= window_start:
                out.append(c)
        notes.append(f'unit {unit["url"]} urls={len(ents)} in_window={len(out)}')
        return out
    if unit['kind'] == 'listing':
        name = '?'.join(filter(None, (unit['url'], unit.get('form'))))
        t = fetch_text(h, unit['url'], 'archive', HTML_ACCEPT, unit.get('form'))
        if t is None:
            raise UnitFailed(name)
        found = listing_cands(h, t, unit['re'], listing_day(unit.get('day')))
        if not found:  # neither a section page nor its page for one day is ever empty: the markup has changed
            raise UnitFailed(f'{name}: no links')
        out = [c for c in found if c.ts is not None and c.ts >= window_start]
        notes.append(f'unit {name} links={len(found)} in_window={len(out)}')
        return out
    if unit['kind'] == 'wp':
        url = (f'https://{h.host}/wp-json/wp/v2/posts?per_page={unit["per_page"]}&page={unit["page"]}'
               f'&_fields=id,link,date_gmt&after={unit["after"]}')
        items, _ = fetch_json(h, url, 'archive')
        if items is None:
            raise UnitFailed(url)
        out = [c for c in wp_items(items or []) if c.ts is not None and c.ts >= window_start]
        notes.append(f'wp page {unit["page"]} items={len(items or [])} in_window={len(out)}')
        return out
    raise ValueError(unit['kind'])
