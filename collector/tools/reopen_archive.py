#!/usr/bin/env python3
"""Reopen finished back-fills after the daily quota is raised, and pick up days and pages missed since.

For each Source: planned URLs that were skipped because their day was full, or given up after errors, go back
to pending with their tries reset, and the archive index and all its pages are read again so new listings join
the plan. Fetched URLs stay done, and pages that showed a challenge stay closed. Nothing is fetched here; the
collector does that at its usual rate.

Run only while the collector is stopped:
  docker compose -f docker-compose.live.yml run --rm collector python tools/reopen_archive.py tribune the_nation
"""
import datetime
import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import extract as X  # noqa: E402

DATA = os.environ.get('COLLECTOR_DATA', '/data')
STATE = os.path.join(DATA, 'state')


def reopen(conn):
    """Return (reopened, pending) for one Source database."""
    failed = "status in ('retry', 'error_final', 'exception')"
    with conn:
        lost = {u for (u,) in conn.execute(f'select url from seen where {failed}')}
        # a page that failed for the last time is 'done' in the plan: only `seen` tells it from a fetched one
        again = [(u,) for u, status in conn.execute("select url, status from plan where status not in ('pending', 'challenge')")
                 if status in ('quota_full', 'failed', 'exception') or X.normalize_url(u) in lost]
        conn.executemany("update plan set status='pending', attempts=0 where url=?", again)
        conn.execute(f'delete from seen where {failed}')
        conn.execute('delete from units')
        conn.execute("delete from kv where k in ('archive_done', 'units_built', 'units_reset', 'plan_built')"
                     " or k like 'unit_try:%' or k like 'unit_next:%'")
    return len(again), conn.execute("select count(*) from plan where status='pending'").fetchone()[0]


def running():
    """True when the collector logged a heartbeat in the last 6 minutes (it does so every 5)."""
    path = os.path.join(DATA, 'coverage', 'heartbeat.jsonl')
    if not os.path.exists(path):
        return False
    with open(path, 'rb') as f:
        f.seek(max(0, os.path.getsize(path) - 4096))
        last = json.loads(f.read().splitlines()[-1])['ts_utc']
    age = datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(last)
    return age < datetime.timedelta(minutes=6)


def main(keys):
    if running():
        sys.exit('The collector is running, or stopped less than 6 minutes ago. Stop it and try again.')
    for key in keys:
        path = os.path.join(STATE, f'{key}.db')
        if not os.path.exists(path):
            sys.exit(f'no state for {key}: {path}')
        conn = sqlite3.connect(path, timeout=5)
        n, pending = reopen(conn)
        conn.close()
        print(f'{key}: reopened {n}, pending {pending}')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
