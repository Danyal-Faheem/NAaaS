"""Archive day-quota progress per Source. Run inside the container:
docker exec naaas-collector python -I /app/tools/archive_progress.py
Reads the state databases in read-only mode inside the container; prints counts only."""
import datetime as dt
import sqlite3

UCDP = [(dt.date(2026, 1, 1) + dt.timedelta(d)).isoformat() for d in range(304)]
SOURCES = ['tribune', 'app', 'pakistan_today', 'the_nation', 'bol', 'ninety_two_urdu']
print(f"{'source':17s} {'UCDP_stored':>11s} {'days>=1':>7s} {'days>=57':>8s} {'plan_pending_UCDP':>17s} {'archive_stored':>14s} {'gap_floor':>9s}")
for s in SOURCES:
    c = sqlite3.connect(f'file:/data/state/{s}.db?mode=ro', uri=True, timeout=30)
    have = dict(c.execute('select day, n from daycount').fetchall())
    kv = dict(c.execute('select k, v from kv').fetchall())
    pending = c.execute("select count(*) from plan where phase=0 and status='pending'").fetchone()[0]
    print(f"{s:17s} {sum(have.get(d, 0) for d in UCDP):11d} {sum(1 for d in UCDP if have.get(d, 0) >= 1):7d} "
          f"{sum(1 for d in UCDP if have.get(d, 0) >= 57):8d} {pending:17d} {kv.get('archive_stored', '0'):>14s} "
          f"{kv.get('gap_floor', '-'):>9s}")
    c.close()
