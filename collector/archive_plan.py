"""The order in which older news is fetched.

Back-fill order: days from ARCHIVE_FIRST_SINCE on, when that is set (the days the map shows), then the
ARCHIVE_FIRST_MONTHS for the Sources in ARCHIVE_FIRST_MONTHS_FOR, then month by month, the newest first.

Planning: each archive unit (sitemap child, WP page or Nation daily) is expanded once into the `plan`
table with its listing day (PKT). Within a day the candidates are shuffled with a fixed seed, so the
sample does not follow the listing order. Rank r is the r-th candidate of its day.

Processing order is (phase, rank, day): within a phase every day gets its rank-0 candidate before any day gets
rank 1, so a stop at any point spreads the budget across its days. A candidate is skipped when its publication day
(PKT, read from the stored article) already holds QUOTA stored articles from any discovery mode.
Existing stored articles are counted through `daycount`, which is initialised from the metadata log.

Listing days are the best date available before fetching: the URL path or WordPress date where present,
otherwise the sitemap lastmod (Tribune, Bol). The publication day is only known after fetching, so
coverage is measured on the stored publication day.

A search form is the exception: its Articles are fetched as they are listed, before the next search is sent.
"""
import json
import os
import random
from collections import Counter

import common as C
import extract as X

SEED = 20261215
QUOTA = int(os.environ.get('ARCHIVE_DAY_QUOTA', '57'))
MAX_ATTEMPTS = 3
FIRST_SINCE = os.environ.get('ARCHIVE_FIRST_SINCE', '')  # days from here on are fetched before the rest
DAYS_SINCE = os.environ.get('ARCHIVE_DAYS_SINCE') or FIRST_SINCE  # the status says how complete each day is from here on
FIRST_MONTHS = tuple(m for m in os.environ.get('ARCHIVE_FIRST_MONTHS', '').split(',') if m)  # and so are these, as YYYY-MM,
FIRST_MONTHS_FOR = tuple(s for s in os.environ.get('ARCHIVE_FIRST_MONTHS_FOR', '').split(',') if s)  # for these Sources, or for all

SCHEMA = (
    'create table if not exists plan(url text primary key, day text not null, phase integer not null default 1,'
    " rank integer not null default 0, cand text not null, status text not null default 'pending',"
    ' attempts integer not null default 0);'
    'create index if not exists plan_next on plan(status, phase, rank, day);'
    'create index if not exists plan_day on plan(day);'
    'create table if not exists daycount(day text primary key, n integer not null default 0);'
)


def ensure(conn, key=None):
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute('pragma table_info(plan)')}
    if 'attempts' not in cols:
        conn.execute('alter table plan add column attempts integer not null default 0')
        conn.commit()
    moved = [(phase_of(day, key), day, phase) for day, phase in  # a plan made with other settings
             conn.execute("select distinct day, phase from plan where status='pending'") if phase != phase_of(day, key)]
    conn.executemany("update plan set phase=? where day=? and phase=? and status='pending'", moved)
    conn.commit()


def phase_of(day, key=None):
    """When a day's pages are fetched: the lowest phase first."""
    if FIRST_SINCE and day >= FIRST_SINCE:
        return -2
    if day[:7] in FIRST_MONTHS and (not FIRST_MONTHS_FOR or key in FIRST_MONTHS_FOR):
        return -1
    return (2100 - int(day[:4])) * 12 - int(day[5:7])  # lower for a later month


def day_of(ts):
    return ts.astimezone(X.PKT).date().isoformat()


def cand_json(c):
    return json.dumps({'url': c.url, 'ts': c.ts and c.ts.isoformat(), 'hint_source': c.hint_source,
                       'hint_raw': c.hint_raw, 'lastmod': c.lastmod, 'title': c.title})


def add_candidates(conn, cands, key=None):
    rows = []
    for c in cands:
        if c.ts is None:
            continue
        day = day_of(c.ts)
        rows.append((c.url, day, phase_of(day, key), cand_json(c)))
    conn.executemany('insert or ignore into plan(url, day, phase, cand) values(?, ?, ?, ?)', rows)
    conn.commit()
    return len(rows)


def reset_units(conn):
    """Re-expand every distinct unit once. Duplicate unit rows (the Nation index repeats some) stay done."""
    conn.execute("update units set status='done'")
    conn.execute("update units set status='pending' where seq in (select min(seq) from units group by u)")
    conn.commit()


def finalize(conn, key):
    """Assign phase and rank. Shuffle each day with a seed that depends on Source and day only."""
    by_day = {}
    for url, day in conn.execute('select url, day from plan'):
        by_day.setdefault(day, []).append(url)
    updates = []
    for day, urls in by_day.items():
        urls.sort()
        random.Random(f'{SEED}:{key}:{day}').shuffle(urls)
        phase = phase_of(day, key)
        updates.extend((phase, r, u) for r, u in enumerate(urls))
    conn.executemany('update plan set phase=?, rank=? where url=?', updates)
    conn.commit()
    return len(updates), len(by_day)


def init_daycount(conn, key, meta_path=None):
    """Count stored articles per PKT day for this Source from the metadata log (all discovery modes)."""
    counts = Counter()
    seen_urls = set()
    with open(meta_path or C.META, encoding='utf-8') as f:
        for line in f:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get('source') == key and r.get('outcome') == 'stored' and r.get('day_pkt'):
                u = r.get('url_requested')
                if u:
                    if u in seen_urls:
                        continue  # a restart can log the same article twice; count articles, not rows
                    seen_urls.add(u)
                counts[r['day_pkt']] += 1
    conn.execute('delete from daycount')
    conn.executemany('insert into daycount(day, n) values(?, ?)', list(counts.items()))
    conn.commit()
    return sum(counts.values())


def bump_day(conn, day):
    if not day:
        return
    conn.execute('insert into daycount(day, n) values(?, 1) on conflict(day) do update set n = n + 1', (day,))
    conn.commit()


def day_count(conn, day):
    row = conn.execute('select n from daycount where day=?', (day,)).fetchone()
    return row[0] if row else 0


def next_row(conn):
    return conn.execute("select url, day, cand from plan where status='pending'"
                        ' order by phase, rank, day limit 1').fetchone()


def mark(conn, url, status):
    conn.execute('update plan set status=? where url=?', (status, url))
    conn.commit()


def requeue(conn, url):
    """After a retryable failure: move the row behind the rest of its phase, or give up after MAX_ATTEMPTS."""
    row = conn.execute('select attempts from plan where url=?', (url,)).fetchone()
    attempts = (row[0] if row else 0) + 1
    if attempts >= MAX_ATTEMPTS:
        conn.execute("update plan set status='failed', attempts=? where url=?", (attempts, url))
    else:
        conn.execute('update plan set rank = rank + 100000, attempts=? where url=?', (attempts, url))
    conn.commit()
    return attempts


# There is nothing more to fetch for a page in one of these states
SETTLED = ('stored', 'duplicate_canonical', 'robots_disallowed', 'redirect_not_followed', 'gone', 'out_of_window', 'non_html')


def days_left(conn, first_day, before):
    """{day: [listed, left]} for the planned days from `first_day` up to, not including, `before`. `left` is
    every row that isn't settled. A page we gave up on counts too: its day is not complete."""
    out = {}
    for day, url in conn.execute('select day, url from plan where day >= ? and day < ?', (first_day, before)):
        n = out.setdefault(day, [0, 0])
        n[0] += 1
        seen = conn.execute('select status from seen where url=?', (X.normalize_url(url),)).fetchone()
        if not seen or seen[0] not in SETTLED:
            n[1] += 1
    return out


def summary(conn):
    return dict(((phase, status), n) for phase, status, n in
                conn.execute('select phase, status, count(*) from plan group by phase, status'))
