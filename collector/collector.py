#!/usr/bin/env python3
"""The collector: it only fetches news and keeps it. No models.

One thread per Source. Each thread owns its host's limiter (state in the Source's SQLite DB) and:
  * polls the Source's feed / sitemap / API routes every POLL_MINUTES (poll spacing: max(2 s, Crawl-delay));
  * back-fills the Source's archive routes newest first, BACKFILL_DAYS deep (archive spacing:
    max(5 s, Crawl-delay)); polls always take priority over back-fill between requests.
Pages are stored gzipped (raw/), with one metadata row per fetched Article (meta/articles.jsonl). After a day
pack_pages.py moves them into one database per Source (pages/).
Text is extracted by a separate worker (extract_worker.py). Coverage: coverage/coverage_hourly.jsonl,
coverage/polls.jsonl, coverage/heartbeat.jsonl. Summary: status.json.

Disk: a hard cap on collector data (DATA_CAP_GIB); back-fill stops at ARCHIVE_STOP_GIB; all fetching
pauses while the Mac's free space is below FREE_FLOOR_GIB (statvfs on the bind mount reports the Mac volume).
"""
import gzip
import hashlib
import json
import os
import signal
import sqlite3
import sys
import threading
import time
import traceback
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import common as C  # noqa: E402
import extract as X  # noqa: E402
import routes as R  # noqa: E402
import archive_plan as AP
from polite import Host, Blocked, REFUSALS, decode_bytes, UA  # noqa: E402
from sources import SOURCES  # noqa: E402

ACCEPT = 'text/html,application/xhtml+xml;q=0.9,*/*;q=0.5'
MAX_ATTEMPTS = 3
POLL_MAX_NEW = 200  # new Articles fetched per poll per Source (newest first)
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
STOP = threading.Event()
STATS_LOCK = threading.Lock()
PAUSE_LOCK = threading.Lock()
HOURLY = defaultdict(lambda: defaultdict(int))
LIFETIME = defaultdict(lambda: defaultdict(int))
PAUSE = {'reason': None, 'hour_seconds': 0.0, 'last_note': 0.0}
USAGE = None
LOG = os.path.join(C.LOGS, 'collector.log')
REQ_LOG = os.path.join(C.LOGS, 'requests.jsonl')
POLL_LOG = os.path.join(C.COVERAGE, 'polls.jsonl')
HOUR_LOG = os.path.join(C.COVERAGE, 'coverage_hourly.jsonl')
HEARTBEAT_LOG = os.path.join(C.COVERAGE, 'heartbeat.jsonl')


def log(msg):
    line = C.log_line(LOG, msg)
    sys.stdout.write(line)
    sys.stdout.flush()


def bump(key, name, n=1):
    with STATS_LOCK:
        HOURLY[key][name] += n
        LIFETIME[key][name] += n


def append_jsonl(path, obj, to_disk=False):
    line = (json.dumps(obj, ensure_ascii=False) + '\n').encode('utf-8', 'replace')
    C.add_lines(path, line, to_disk)
    USAGE.add(len(line))


def write_raw(key, sha, data):
    rel = os.path.join('raw', key, sha + '.html.gz')
    full = os.path.join(C.DATA, rel)
    if not os.path.exists(full):
        os.makedirs(os.path.dirname(full), exist_ok=True)
        gz = gzip.compress(data, compresslevel=6)
        tmp = full + '.tmp'
        with open(tmp, 'wb') as f:
            f.write(gz)
            f.flush()
            os.fsync(f.fileno())  # a page cut short by a power cut would never be written again
        os.replace(tmp, full)
        USAGE.add(len(gz))
    return rel


def leave_wal(path):
    """Take a database out of WAL mode, which maps a file into memory: on a folder shared with the Mac, opening
    one can end the whole process with a bus error."""
    if not os.path.exists(path):
        return
    with open(path, 'rb') as f:
        in_wal = f.read(20)[18:19] == b'\x02'
    if in_wal:
        conn = sqlite3.connect(path, timeout=60)
        conn.execute('pragma locking_mode=exclusive')  # keeps this last visit from mapping the file as well
        conn.execute('pragma journal_mode=persist')
        conn.close()


class SourceDB:
    """Per-Source state: key/value (host limiter, poll and archive progress), seen URLs, archive units."""

    def __init__(self, key):
        self.path = os.path.join(C.STATE, f'{key}.db')
        leave_wal(self.path)
        self.conn = sqlite3.connect(self.path, timeout=60, check_same_thread=True)
        self.conn.execute('pragma journal_mode=persist')  # readers and the writer wait for each other: keep reads short
        self.conn.executescript(
            'create table if not exists kv(k text primary key, v text);'
            'create table if not exists seen(url text primary key, status text, attempts integer default 0,'
            ' canonical text, last_try real);'
            'create index if not exists seen_canon on seen(canonical);'
            "create table if not exists units(seq integer primary key autoincrement, u text not null,"
            " status text not null default 'pending');")
        if 'cand' not in {c[1] for c in self.conn.execute('pragma table_info(seen)')}:
            self.conn.execute('alter table seen add column cand text')  # what a list said of a page that waits for another try
        AP.ensure(self.conn, key)
        self.key = key

    def get(self, k, default=None):
        row = self.conn.execute('select v from kv where k=?', (k,)).fetchone()
        return row[0] if row else default

    def set(self, k, v):
        self.conn.execute('insert or replace into kv(k, v) values(?, ?)', (k, str(v)))
        self.conn.commit()

    def pause(self, until, reason):
        """Send nothing before `until`. A pause that already runs longer stays; another thread may have set it."""
        with self.conn:
            self.conn.execute('begin immediate')
            if until > float(self.get('blocked_until', 0) or 0):
                self.conn.executemany('insert or replace into kv(k, v) values(?, ?)',
                                      (('blocked_until', str(until)), ('blocked_reason', reason)))

    def incr(self, k, n=1):
        self.set(k, int(self.get(k, 0) or 0) + n)

    def note_min(self, k, v):
        cur = self.get(k)
        if cur is None or v < cur:
            self.set(k, v)

    def note_max(self, k, v):
        cur = self.get(k)
        if cur is None or v > cur:
            self.set(k, v)

    def status(self, url):
        row = self.conn.execute('select status from seen where url=?', (url,)).fetchone()
        return row[0] if row else None

    def attempts(self, url):
        row = self.conn.execute('select attempts from seen where url=?', (url,)).fetchone()
        return row[0] if row else 0

    def mark(self, url, status, canonical=None, cand=None):
        attempts = self.attempts(url) + (1 if status == 'retry' else 0)
        self.conn.execute('insert or replace into seen(url, status, attempts, canonical, last_try, cand)'
                          ' values(?, ?, ?, ?, ?, ?)', (url, status, attempts, canonical, time.time(), cand))
        self.conn.commit()

    def dated(self, url, c):
        """The candidate, or the one of an earlier try when only that has a date of publication: the page may have left the
        list that gave it. The `ts` of a candidate without a hint_source is only when the page last changed."""
        row = None if c.hint_source else self.conn.execute('select cand from seen where url=?', (url,)).fetchone()
        before = to_cand(row[0]) if row and row[0] else c
        return before if before.hint_source or not c.ts else c

    def left_behind(self):
        """The page that has waited longest for another try, more than an hour, and is on no list of the archive. Once the
        Source's own lists drop it, nothing else would ask for it again."""
        return [url for url, in self.conn.execute(
            "select url from seen where status = 'retry' and last_try < ? and not exists (select 1 from plan "
            "where status = 'pending' and url in (seen.url, seen.url || '/')) order by last_try limit 1", (time.time() - 3600,))]

    def canonical_stored(self, canon):
        return self.conn.execute("select 1 from seen where canonical=? and status='stored' limit 1",
                                 (canon,)).fetchone() is not None

    def add_units(self, units):
        """Add those that aren't there yet: when an archive route grows, its old part isn't read again."""
        self.conn.executemany('insert into units(u) select ?1 where not exists (select 1 from units where u = ?1)',
                              [(json.dumps(u, default=str),) for u in units])
        self.conn.commit()

    def next_unit(self):
        """The next part of the archive to list, of the days wanted most. Which ones those are can change on the way."""
        units = [(seq, json.loads(u)) for seq, u in
                 self.conn.execute("select seq, u from units where status='pending' order by seq")]
        return min(units, key=lambda unit: AP.phase_of(unit[1]['day'], self.key) if unit[1].get('day') else 0, default=None)

    def mark_unit(self, seq, status):
        self.conn.execute('update units set status=? where seq=?', (status, seq))
        self.conn.commit()


def sleep_stop(seconds):
    end = time.time() + seconds
    while not STOP.is_set() and time.time() < end:
        time.sleep(min(1.0, max(0.05, end - time.time())))


def wait_gate(kind):
    """True when fetching may proceed. False when back-fill has reached its stop. Pauses on floor or cap."""
    while not STOP.is_set():
        ok, reason = C.guard(USAGE, kind)
        if ok or reason == 'archive_stop':
            with PAUSE_LOCK:
                PAUSE['reason'] = None
            return ok
        with PAUSE_LOCK:
            if PAUSE['reason'] != reason:
                log(f'PAUSE reason={reason} free_gib={C.gib(C.free_bytes())} used_gib={C.gib(USAGE.total())}')
            PAUSE['reason'] = reason
        sleep_stop(60)
        with PAUSE_LOCK:
            PAUSE['hour_seconds'] += 60
    with PAUSE_LOCK:
        PAUSE['reason'] = None
    return False


def poll_due(db):
    return time.time() >= float(db.get('next_poll', 0) or 0)


def mark_failed(db, key, c):
    """Leave the page for another try, or give it up after MAX_ATTEMPTS. Returns the outcome."""
    if (status := db.status(key)) not in (None, 'retry'):
        return status  # stored, and something else went wrong after that
    if db.attempts(key) + 1 >= MAX_ATTEMPTS:
        db.mark(key, 'error_final')
        return 'error_final'
    db.mark(key, 'retry', cand=AP.cand_json(db.dated(key, c)))
    return 'retry'


def fail(sk, db, key, c, base, reason):
    outcome = mark_failed(db, key, c)
    bump(sk, 'errors')
    bump(sk, f'err_{reason}')
    append_jsonl(C.META, dict(base, outcome=outcome))


def store_page(spec, db, c, key, resp, mode, window_start):
    sk = spec['key']
    ct_full = resp.headers.get('content-type', '') or ''
    base = {
        'source': sk, 'lang': spec['lang'], 'use': spec['use'], 'discovery': mode,
        'url_requested': key, 'url_final': resp.final, 'fetched_at_utc': C.utcnow_iso(),
        'http_status': resp.status, 'error': resp.err, 'content_type': ct_full.split(';')[0].strip() or None,
        'bytes_raw': len(resp.body), 'listing_hint': c.hint_source, 'listing_raw': c.hint_raw,
        'lastmod': c.lastmod,
    }
    if resp.err or resp.status is None:
        bump(sk, 'err_network')
        return fail(sk, db, key, c, base, 'network')
    bump(sk, f'http_{resp.status}')
    if resp.status != 200:
        if resp.status >= 500 or resp.status in REFUSALS:  # a refusal may be meant for us and not the page
            return fail(sk, db, key, c, base, f'http_{resp.status}')
        outcome = 'gone' if resp.status in (404, 410) else f'http_{resp.status}'
        db.mark(key, outcome)
        if resp.status >= 400:
            bump(sk, 'errors')
        append_jsonl(C.META, dict(base, outcome=outcome))
        return False
    ct = ct_full.lower()
    if 'html' not in ct and 'xml' not in ct:
        db.mark(key, 'non_html')
        append_jsonl(C.META, dict(base, outcome='non_html'))
        return False
    html = decode_bytes(resp.body, ct_full)
    page = X.PageParser()
    page.feed(html)
    page.close()
    noai = X.ai_optout(page)
    art = X.jsonld_article(html)
    canonical = None
    cu = page.canonical and X.link(resp.final, page.canonical)
    if cu and X.same_site(cu, resp.final):
        canonical = X.normalize_url(cu)
    canon_key = canonical or key
    hint = {'hint_source': c.hint_source, 'hint_utc': c.ts, 'hint_raw': c.hint_raw}
    pub_raw, pub_src, pub_dt = X.pick_published(c.url, art, page, hint, html)
    pub_iso = pub_dt.strftime('%Y-%m-%dT%H:%M:%SZ') if pub_dt else None
    if mode == 'archive' and pub_dt and pub_dt < window_start:
        db.mark(key, 'out_of_window')
        bump(sk, 'out_of_window')
        append_jsonl(C.META, dict(base, outcome='out_of_window', published_at_utc=pub_iso,
                                  published_source=pub_src or 'none'))
        return False
    if canonical and canonical != key and db.canonical_stored(canonical):
        db.mark(key, 'duplicate_canonical', canonical=canonical)
        bump(sk, 'duplicate_canonical')
        append_jsonl(C.META, dict(base, outcome='duplicate_canonical', canonical_url=canonical))
        return False
    section = page.meta.get('article:section') or ((art or {}).get('articleSection'))
    if isinstance(section, list):
        section = section[0] if section else None
    raw_sha = hashlib.sha1(resp.body).hexdigest()
    rel = write_raw(sk, raw_sha, resp.body)
    append_jsonl(C.META, dict(
        base, outcome='stored', canonical_url=canonical, published_at_utc=pub_iso,
        published_raw=pub_raw, published_source=pub_src or 'none',
        day_pkt=pub_dt.astimezone(X.PKT).date().isoformat() if pub_dt else None,
        title=X.best_title(art, page), section=section or None, noai_meta=bool(noai),
        sha1_raw=raw_sha, raw_path=rel), to_disk=True)  # before the page is marked, or nobody would ask for it again
    db.mark(key, 'stored', canonical=canon_key)
    AP.bump_day(db.conn, pub_dt.astimezone(X.PKT).date().isoformat() if pub_dt else None)
    bump(sk, 'stored')
    if pub_iso:
        db.note_min('oldest_pub', pub_iso)
        db.note_max('newest_pub', pub_iso)
    if mode == 'archive':
        db.incr('archive_stored')
        bump(sk, 'archive_stored')
    return True


def store_feed_item(spec, db, c, key, mode):
    sk = spec['key']
    raw = (c.item_xml or '').encode('utf-8')
    if not raw:
        db.mark(key, 'error_final')
        return False
    sha = hashlib.sha1(raw).hexdigest()
    rel = write_raw(sk, sha, raw)
    pub_iso = c.ts.strftime('%Y-%m-%dT%H:%M:%SZ') if c.ts else None
    append_jsonl(C.META, {
        'source': sk, 'lang': spec['lang'], 'use': spec['use'], 'discovery': 'feed', 'feed_item': True,
        'url_requested': key, 'url_final': key, 'canonical_url': key, 'fetched_at_utc': C.utcnow_iso(),
        'http_status': 200, 'content_type': 'application/rss+xml', 'bytes_raw': len(raw),
        'sha1_raw': sha, 'raw_path': rel, 'title': c.title, 'published_at_utc': pub_iso,
        'published_source': c.hint_source if pub_iso else 'none',
        'day_pkt': c.ts.astimezone(X.PKT).date().isoformat() if c.ts else None,
        'section': None, 'noai_meta': False, 'outcome': 'stored'}, to_disk=True)
    db.mark(key, 'stored', canonical=key)
    bump(sk, 'stored')
    bump(sk, 'http_200')
    return True


def process(spec, h, db, c, mode, window_start):
    sk = spec['key']
    key = X.normalize_url(c.url)
    if db.status(key) not in (None, 'retry'):
        return False
    if spec['feed_only']:
        return store_feed_item(spec, db, c, key, mode)
    c = db.dated(key, c)
    # fetch the URL as listed (keeps a trailing slash if the listing has one), forced to https
    fetch_url = c.url if urlsplit(c.url).scheme == 'https' else key
    if not h.can_fetch(fetch_url):
        db.mark(key, 'robots_disallowed')
        bump(sk, 'robots_disallowed')
        return False
    bump(sk, 'attempts')
    try:
        resp = h.get(fetch_url, accept=ACCEPT, mode=mode, kind=mode)
    except Blocked as b:
        if b.cause == 'page':
            mark_failed(db, key, c)
        elif b.cause == 'challenge':
            db.mark(key, 'challenge')  # recorded, and never asked for again
        raise
    if resp is None and h.led_to:
        db.mark(key, 'redirect_not_followed')
        bump(sk, 'redirect_not_followed')
        append_jsonl(C.META, {'source': sk, 'discovery': mode, 'url_requested': key, 'fetched_at_utc': C.utcnow_iso(),
                              'outcome': 'redirect_not_followed', 'redirect_to': h.led_to})
        return False
    if resp is None:
        db.mark(key, 'robots_disallowed')
        bump(sk, 'robots_disallowed')
        return False
    return store_page(spec, db, c, key, resp, mode, window_start)


def route_name(route):
    return f'{route[0]} {route[1]}'


def route_error(db, spec, route, reason):
    """Count it, and keep the latest error of each route for status.json."""
    bump(spec['key'], 'route_errors')
    known = {route_name(r) for r in spec['poll']}
    errors = {k: v for k, v in json.loads(db.get('route_errors') or '{}').items() if k in known}
    errors[route_name(route)] = {'ts_utc': C.utcnow_iso(), 'reason': reason[:200]}
    db.set('route_errors', json.dumps(errors))


def fresh_robots(spec, h, db):
    """Load robots.txt, or fetch it again once it is a day old."""
    if h.robots_fresh():
        return
    n = h.load_robots(os.path.join(C.ROBOTS, f'{spec["host"]}.txt'))
    db.set('robots_bytes', n)
    log(f'{spec["key"]} ROBOTS loaded crawl_delay={h.crawl_delay} '
        f'poll_gap_s={h.delay_for("poll")} archive_gap_s={h.delay_for("archive")}')


def run_poll(spec, h, db):
    sk = spec['key']
    t0 = time.time()
    db.set('next_poll', t0 + C.POLL_SECONDS)
    now = datetime.now(timezone.utc)
    notes, outcomes, cands = [], [], {}
    h.mode = 'poll'
    bump(sk, 'polls')
    for route in spec['poll']:
        noted = len(notes)
        try:
            got = R.poll_route(h, route, now, notes)
            outcomes.append(f'{route[0]}:{len(got)}')
            if not got:  # a feed, sitemap or listing with nothing recent is stale or broken
                route_error(db, spec, route, f'nothing recent; {" ".join(notes[noted:][-1:])} ({h.last})')
        except Blocked:
            raise
        except Exception as exc:  # one broken route must not stop the other routes
            outcomes.append(f'{route[0]}:error:{type(exc).__name__}')
            route_error(db, spec, route, f'{type(exc).__name__}: {exc} ({h.last})')
            continue
        for c in got:
            try:
                k = X.normalize_url(c.url)
            except ValueError:  # not an address; the rest of the list is fine
                continue
            if k not in cands or (c.ts and not cands[k].ts):  # the first route that gives a date wins
                cands[k] = c
    new = [(k, c) for k, c in cands.items() if db.status(k) in (None, 'retry')]
    new.sort(key=lambda kc: kc[1].ts or EPOCH, reverse=True)
    bump(sk, 'poll_listed', len(cands))
    bump(sk, 'poll_new', len(new))
    cap = spec.get('poll_max_new', POLL_MAX_NEW)
    if len(new) > cap:
        log(f'{sk} POLL cap: {len(new)} new, fetching the newest {cap}; the next poll takes the rest if still listed')
        new = new[:cap]
    if not spec['feed_only']:
        new += [(k, R.Cand(k, None, None, None)) for k in db.left_behind() if k not in cands]
    if cands:
        bump(sk, 'polls_ok')
    append_jsonl(POLL_LOG, {'ts_utc': C.utcnow_iso(), 'source': sk, 'routes': outcomes,
                            'listed': len(cands), 'new': len(new), 'notes': notes[:8]})
    log(f'{sk} POLL listed={len(cands)} new={len(new)} routes={outcomes}')
    for k, c in new:
        if STOP.is_set():
            break
        if not wait_gate('poll'):
            break
        fresh_robots(spec, h, db)  # a long poll can outlast it
        try:
            process(spec, h, db, c, 'poll', None)
        except Blocked:
            raise
        except Exception as exc:
            mark_failed(db, k, c)
            bump(sk, 'poll_exceptions')
            log(f'{sk} POLL item failed with {type(exc).__name__}: {str(exc)[:120]}')
    log(f'{sk} POLL done in {int(time.time() - t0)} s')


def to_cand(cand_json):
    d = json.loads(cand_json)
    return R.Cand(d['url'], ts=X.parse_dt(d['ts']), hint_source=d['hint_source'], hint_raw=d['hint_raw'],
                  lastmod=d['lastmod'], title=d['title'])


def plan_step(spec, h, db, window_start):
    """Expand one archive unit into the plan. Runs once per Source; polls continue between steps."""
    sk = spec['key']
    if db.get('units_reset') != '1':
        AP.reset_units(db.conn)
        db.set('units_reset', '1')
    nxt = db.next_unit()
    if nxt is None:
        n, days = AP.finalize(db.conn, sk)
        counted = AP.init_daycount(db.conn, sk)
        failed = db.conn.execute("select count(*) from units where status='failed'").fetchone()[0]
        db.set('plan_built', '1')
        log(f'{sk} PLAN built candidates={n} days={days} quota={AP.QUOTA} stored_counted={counted} '
            f'failed_units={failed} phases={AP.summary(db.conn)}')
        return True
    if not wait_gate('archive'):
        return False
    seq, unit = nxt
    if float(db.get(f'unit_next:{seq}', 0) or 0) > time.time():
        return False  # this unit is backing off after a failed read; polls continue
    notes = []
    try:
        cands = R.expand_unit(h, unit, window_start, notes)
    except Blocked:
        raise
    except Exception as exc:
        tries = int(db.get(f'unit_try:{seq}', 0) or 0) + 1
        db.set(f'unit_try:{seq}', tries)
        if tries >= 3:
            db.mark_unit(seq, 'failed')
            log(f'{sk} PLAN unit seq={seq} FAILED after {tries} tries: {type(exc).__name__} {str(exc)[:100]}')
        else:
            wait_s = 60 * 5 ** (tries - 1)
            db.set(f'unit_next:{seq}', time.time() + wait_s)
            log(f'{sk} PLAN unit seq={seq} read failed ({type(exc).__name__}); retry in {wait_s} s')
        return True
    AP.add_candidates(db.conn, cands, sk)
    db.mark_unit(seq, 'done')
    log(f'{sk} PLAN unit seq={seq} candidates={len(cands)} notes={notes[:1]}')
    return True


def quota_step(spec, h, db, window_start):
    """Fetch the next planned candidate whose publication day still needs articles."""
    sk = spec['key']
    while True:
        row = AP.next_row(db.conn)
        if row is None:
            if db.get('plan_built') != '1':
                return True  # the next search may list more
            db.set('archive_done', '1')
            log(f'{sk} ARCHIVE plan exhausted: {AP.summary(db.conn)}')
            return False
        url, day, cand = row
        if AP.day_count(db.conn, day) >= AP.QUOTA:
            AP.mark(db.conn, url, 'quota_full')
            continue
        if db.status(X.normalize_url(url)) not in (None, 'retry'):
            AP.mark(db.conn, url, 'seen')
            continue
        break
    key = X.normalize_url(url)
    if X.normalize_url(db.get('refused') or '') == key:
        return False  # it alone is left: asking twice in a row would count as the Source refusing us
    if not wait_gate('archive'):
        return False
    c = to_cand(cand)
    try:
        process(spec, h, db, c, 'archive', window_start)
    except Blocked as b:
        if b.cause == 'challenge':
            AP.mark(db.conn, url, 'challenge')  # skipped; the Source is blocked by the caller
        elif b.cause == 'page':
            AP.requeue(db.conn, url)  # behind the others, so that it can't hold them up
        raise
    except Exception as exc:
        mark_failed(db, key, c)
        bump(sk, 'archive_exceptions')
        log(f'{sk} ARCHIVE row failed with {type(exc).__name__}: {str(exc)[:120]}')
    if db.status(key) == 'retry':
        attempts = AP.requeue(db.conn, url)  # back of its phase; given up after MAX_ATTEMPTS
        if attempts >= AP.MAX_ATTEMPTS:
            log(f'{sk} ARCHIVE row failed after {attempts} attempts')
        return True
    AP.mark(db.conn, url, 'done')
    return True


def articles_first(spec, db):
    """Whether to fetch an Article before the next search. A search form can cover a year, so the Articles it lists are
    fetched as it goes, and the days wanted most are complete first. A page that was just refused waits for a search
    in between: asking for it twice in a row would count as the Source refusing us."""
    row = AP.next_row(db.conn) if spec['archive'][0] == 'form' else None
    return row is not None and X.normalize_url(row[0]) != X.normalize_url(db.get('refused') or '')


def run_archive(spec, h, db):
    """One step of back-fill. Returns False when no request was made (caller sleeps)."""
    sk = spec['key']
    ws = db.get('window_start')
    window_start = (datetime.strptime(ws, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc) if ws
                    else datetime.now(timezone.utc) - timedelta(days=C.BACKFILL_DAYS))
    h.mode = 'archive'
    if db.get('units_built') != '1':
        if float(db.get('index_next', 0) or 0) > time.time():
            return False  # the index failed recently; polls continue
        window_start = datetime.now(timezone.utc) - timedelta(days=C.BACKFILL_DAYS)
        notes = []
        try:
            units = R.enumerate_archive(h, spec['archive'], window_start, notes)
        except Blocked:
            raise
        except Exception as exc:
            tries = int(db.get('index_try', 0) or 0) + 1
            wait_s = min(6 * 3600, 60 * 5 ** (tries - 1))
            db.set('index_try', tries)
            db.set('index_next', time.time() + wait_s)
            log(f'{sk} ARCHIVE index failed ({type(exc).__name__}); retry in {wait_s} s')
            return True
        db.set('index_try', 0)
        db.add_units(units)
        db.set('units_built', '1')
        db.set('units_total', len(units))
        db.set('window_start', window_start.strftime('%Y-%m-%dT%H:%M:%SZ'))
        log(f'{sk} ARCHIVE enumerated units={len(units)} window_start={window_start.date()} notes={notes[:4]}')
        return True
    if db.get('plan_built') != '1' and not articles_first(spec, db):
        return plan_step(spec, h, db, window_start)
    if int(db.get('archive_stored', 0) or 0) >= C.ARCHIVE_MAX:
        db.set('archive_done', '1')
        log(f'{sk} ARCHIVE stop: {C.ARCHIVE_MAX} articles back-filled')
        return False
    return quota_step(spec, h, db, window_start)


def hold(sk, db):
    """Send this Source nothing until its hold is lifted. It stays marked as refusing us."""
    log(f'{sk} HELD: no requests until it is taken out of HOLD_SOURCES')
    while not STOP.is_set():
        db.set('blocked_until', time.time() + 3600)
        sleep_stop(600)
    db.conn.close()


def pause_group(spec, until, blocked, gap_floor):
    """After a 429, pause the other Sources that seem to share this one's limit. Each reads it before a request.
    Sources on the same host are one site: whatever stops one stops the others, and they slow down together."""
    for other in SOURCES:
        same_host = other['host'] == spec['host']
        shares = blocked.cause == 'limit' and spec.get('shared_limit') and other.get('shared_limit') == spec['shared_limit']
        if other['key'] == spec['key'] or not (same_host or shares):
            continue
        try:
            db = SourceDB(other['key'])
            try:
                if same_host:
                    db.pause(until, f'{blocked.reason}, at {spec["key"]} on the same host')
                    db.set('gap_floor', max(float(db.get('gap_floor', 0) or 0), float(gap_floor or 0)))
                else:
                    db.pause(until, f'HTTP 429 (rate limited) at {spec["key"]}, which seems to share its limit')
            finally:
                db.conn.close()
        except sqlite3.Error as exc:
            log(f'{spec["key"]} could not pause {other["key"]}: {str(exc)[:120]}')


def source_loop(spec):
    sk = spec['key']
    db = SourceDB(sk)
    if sk in C.HOLD:
        return hold(sk, db)

    def reqlog(d):
        d['source'] = sk
        append_jsonl(REQ_LOG, d)

    h = Host(spec['host'], db, reqlog, spec.get('min_gap', 0.0))
    log(f'{sk} THREAD start host={spec["host"]} feed_only={spec["feed_only"]} '
        f'archive={spec["archive"] is not None}')
    while not STOP.is_set():
        try:
            until = float(db.get('blocked_until', 0) or 0)
            if time.time() < until:
                sleep_stop(min(60, until - time.time()))
                continue
            fresh_robots(spec, h, db)
            if poll_due(db):
                run_poll(spec, h, db)
                continue
            if spec['archive'] and db.get('archive_done') != '1':
                if not run_archive(spec, h, db):
                    sleep_stop(30)
                continue
            wait = float(db.get('next_poll', 0) or 0) - time.time()
            sleep_stop(max(1.0, min(60.0, wait)))
        except Blocked as b:
            if b.cause == 'line':  # no pause is noted, or the site would say that the Source refuses us
                if h.mode == 'poll':
                    db.set('next_poll', 0)  # it was cut off
                bump(sk, 'line_down')
                log(f'{sk} LINE DOWN ({h.last[:80]}); trying again in {b.seconds} s')
                sleep_stop(b.seconds)
                continue
            until = time.time() + b.seconds
            db.pause(until, b.reason)
            pause_group(spec, until, b, db.get('gap_floor', 0))
            bump(sk, 'blocked')
            log(f'{sk} BLOCKED reason={b.reason} retry_after_s={b.seconds}')
        except Exception:
            bump(sk, 'thread_exceptions')
            log(f'{sk} EXCEPTION {traceback.format_exc()[-900:]}')
            sleep_stop(60)
    db.conn.close()


def flush_hour(hour_start_epoch):
    """Write one coverage row per Source for the hour that started at hour_start_epoch."""
    hour_utc = datetime.fromtimestamp(hour_start_epoch, timezone.utc)
    with STATS_LOCK:
        snap = {k: dict(v) for k, v in HOURLY.items()}
        HOURLY.clear()
    with PAUSE_LOCK:
        paused = round(PAUSE['hour_seconds'], 1)
        PAUSE['hour_seconds'] = 0.0
    for spec in SOURCES:
        counters = snap.get(spec['key'], {})
        append_jsonl(HOUR_LOG, {
            'hour_utc': hour_utc.strftime('%Y-%m-%dT%H:00Z'),
            'hour_pkt': hour_utc.astimezone(X.PKT).strftime('%Y-%m-%d %H:00 PKT'),
            'source': spec['key'], 'counters': counters, 'paused_seconds_global': paused})


def archive_state(conn, kv):
    """'whole' when the back-fill has read every list that can hold a day on the map, 'failed' when one of them never
    opened, else 'reading'."""
    if kv.get('units_built') != '1':
        return 'reading'
    left = {status for status, u in conn.execute("select status, u from units where status in ('pending', 'failed')")
            if json.loads(u).get('day', '9999') >= AP.DAYS_SINCE}
    return 'reading' if 'pending' in left else 'failed' if left else 'whole'


def read_summary(key, archive=False):
    path = os.path.join(C.STATE, f'{key}.db')
    if not os.path.exists(path):
        return {}
    conn = sqlite3.connect(f'file:{path}?mode=ro', uri=True, timeout=30)
    try:
        kv = dict(conn.execute('select k, v from kv').fetchall())
        units = conn.execute("select count(*), sum(status='pending') from units").fetchone()
        seen = conn.execute('select status, count(*) from seen group by status').fetchall()
        errors = [{'route': k, **v} for k, v in json.loads(kv.pop('route_errors', '{}')).items()]
        out = {'route_errors': errors, 'kv': kv, 'units_total': units[0], 'units_pending': units[1] or 0, 'seen_by_status': dict(seen)}
        if archive and AP.DAYS_SINCE:  # which days the back-fill has still to complete
            out['archive_days'] = AP.days_left(conn, AP.DAYS_SINCE, datetime.now(X.PKT).date().isoformat())
            out['archive_state'] = archive_state(conn, kv)
    finally:
        conn.close()
    return out


def write_status():
    sources = {}
    for spec in SOURCES:
        try:
            s = read_summary(spec['key'], bool(spec['archive']) and spec['archive'][0] in R.WHOLE_DAYS)
        except sqlite3.Error as exc:
            s = {'error': str(exc)[:120]}
        with STATS_LOCK:
            life = dict(LIFETIME.get(spec['key'], {}))
        sources[spec['key']] = {'lifetime': life, 'route_errors': s.pop('route_errors', []), 'db': s}
    status = {
        'updated_utc': C.utcnow_iso(),
        'disk': {'free_gib': C.gib(C.free_bytes()), 'used_gib': C.gib(USAGE.total()),
                 'cap_gib': C.gib(C.CAP), 'archive_stop_gib': C.gib(C.ARCHIVE_STOP),
                 'floor_gib': C.gib(C.FLOOR)},
        'pause_reason': C.guard(USAGE, 'poll')[1],  # as it is now: PAUSE changes only when a page is waiting
        'sources': sources,
    }
    tmp = C.STATUS + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(status, f, ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, C.STATUS)


def heartbeat():
    append_jsonl(HEARTBEAT_LOG, {
        'ts_utc': C.utcnow_iso(), 'pid': os.getpid(),
        'free_gib': C.gib(C.free_bytes()), 'used_gib': C.gib(USAGE.total()),
        'pause_reason': C.guard(USAGE, 'poll')[1],
        'threads_alive': sum(1 for t in threading.enumerate() if t.name in {s['key'] for s in SOURCES})})


def _signal(signum, _frame):
    log(f'SIGNAL {signum}: stopping')
    STOP.set()


def main():
    global USAGE
    C.ensure_dirs()
    USAGE = C.Usage()
    signal.signal(signal.SIGTERM, _signal)
    signal.signal(signal.SIGINT, _signal)
    baseline = C.walk_size(C.DATA)
    USAGE.set(baseline)
    log(f'START collector pid={os.getpid()} sources={len(SOURCES)} '
        f'poll_s={C.POLL_SECONDS} backfill_days={C.BACKFILL_DAYS} cap_gib={C.gib(C.CAP)} '
        f'archive_stop_gib={C.gib(C.ARCHIVE_STOP)} floor_gib={C.gib(C.FLOOR)} '
        f'baseline_used_gib={C.gib(baseline)} free_gib={C.gib(C.free_bytes())} ua="{UA}"')
    for spec in SOURCES:
        threading.Thread(target=source_loop, args=(spec,), name=spec['key'], daemon=True).start()
    last_hour = int(time.time() // 3600)
    last_status = last_hb = last_walk = 0.0
    while not STOP.is_set():
        now = time.time()
        hour = int(now // 3600)
        if hour != last_hour:
            flush_hour(last_hour * 3600)
            last_hour = hour
        if now - last_hb >= 300:
            heartbeat()
            last_hb = now
        if now - last_status >= 300:
            write_status()
            last_status = now
        if now - last_walk >= 1800:
            USAGE.set(C.walk_size(C.DATA))
            last_walk = now
            log(f'RECONCILE used_gib={C.gib(USAGE.total())} free_gib={C.gib(C.free_bytes())}')
        STOP.wait(10)
    flush_hour(last_hour * 3600)
    write_status()
    log('STOP collector')


if __name__ == '__main__':
    try:
        main()
    except Exception:
        log('FATAL collector: ' + traceback.format_exc()[-1500:])
        time.sleep(60)
        raise
