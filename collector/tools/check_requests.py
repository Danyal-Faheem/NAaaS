#!/usr/bin/env python3
"""Check the collector's request log (logs/requests.jsonl) against the politeness rules.

For every host, each request must start at least `gap` seconds after the previous request to that
host (any kind: poll, archive, robots, redirect hop). gap = 2 s for poll and robots, 5 s for archive, or
the longest of these when it is more: the Crawl-delay in the host's cached robots.txt, the Source's own
min_gap, and the gap set by the 429s it has answered so far. Prints counts only, never article text.

Usage: check_requests.py [data_dir] [since]
`since` (such as 2026-12-29T10:00, UTC) leaves out earlier requests. Give it the time the present gaps came
into use: 429s from before it count as the rules then had it, without the Source's min_gap.
"""
import json
import os
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from polite import MIN_ARCHIVE_DELAY, MIN_POLL_DELAY, PRODUCT, Protego, next_floor  # noqa: E402
from sources import SOURCES  # noqa: E402

MIN_GAP = {s['host']: s.get('min_gap', 0.0) for s in SOURCES}


def crawl_delays(data_dir):
    """{host: Crawl-delay for us} from every cached robots.txt."""
    out = {}
    for name in os.listdir(f'{data_dir}/robots'):
        if name.endswith('.txt'):
            with open(f'{data_dir}/robots/{name}', encoding='utf-8', errors='replace') as f:
                out[name[:-len('.txt')]] = Protego.parse(f.read()).crawl_delay(PRODUCT) or 0.0
    return out


def check(data_dir, since=0.0):
    """Return (rows, {host: {kind: smallest gap}}, Counter of (host, kind) asked for too soon)."""
    rows = []
    with open(f'{data_dir}/logs/requests.jsonl', encoding='utf-8') as f:
        for line in f:
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    rows.sort(key=lambda r: r['ts'])
    by_host = defaultdict(list)
    for r in rows:
        by_host[r['host']].append(r)
    delays = crawl_delays(data_dir)
    min_gap, violations = {}, Counter()
    for host, seq in by_host.items():
        own, floor, mins = MIN_GAP.get(host, 0.0), 0.0, {}
        for prev, cur in zip(seq, seq[1:]):
            if prev['status'] == 429:
                floor = next_floor(floor, own if prev['ts'] >= since else 0.0)
            if cur['ts'] < since:
                continue
            kind, gap = cur['kind'], cur['ts'] - prev['ts']
            need = max(MIN_ARCHIVE_DELAY if kind == 'archive' else MIN_POLL_DELAY, delays.get(host, 0.0), own, floor)
            mins[kind] = min(mins.get(kind, 1e9), gap)
            if gap + 0.02 < need:  # 20 ms tolerance for clock reads
                violations[(host, kind)] += 1
        min_gap[host] = {k: round(v, 2) for k, v in mins.items()}
    return [r for r in rows if r['ts'] >= since], min_gap, violations


def main(data_dir, since=0.0):
    rows, min_gap, violations = check(data_dir, since)
    count = Counter(r['host'] for r in rows)
    print(f'requests={len(rows)} hosts={len(count)}')
    for host in sorted(count):
        print(f'  {host:30s} n={count[host]:6d} min_gap_by_kind={min_gap[host]}')
    print(f'spacing violations={sum(violations.values())} {dict(violations) if violations else ""}')
    statuses = Counter(r.get('status') for r in rows)
    print('status counts:', dict(sorted(statuses.items(), key=lambda kv: str(kv[0]))))


if __name__ == '__main__':
    start = datetime.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else None
    if start and not start.tzinfo:
        start = start.replace(tzinfo=timezone.utc)
    main(sys.argv[1] if len(sys.argv) > 1 else '/data', start.timestamp() if start else 0.0)
