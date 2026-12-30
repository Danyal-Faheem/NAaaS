"""The chosen days beside as many right before them, counted in the Sources that were collected on every day of both."""
from dataclasses import replace
from datetime import timedelta

from .counts import REPORTS
from .standout import too_much_waits

MOST_DAYS = 31
# Of all Sources, before the filters: of 59 on 30 December 2026 only 18 were English, the news of the English pages.
FEWEST_SOURCES = 20
PERIODS = {"by": "day >= %(start)s as present, shown_id, event_type, ", "group": "group by 1, 2, 3"}

DAYS = """
select (now() at time zone 'Asia/Karachi')::date as today,
       (select a.day from articles a where a.processed and a.day between %s and (now() at time zone 'Asia/Karachi')::date
        order by a.day desc limit 1) as last"""
SOURCES = """
select id, lang from sources s where lang = any(%(languages)s) and first_day <= %(first)s
  and not exists (select 1 from missing_days m where m.source = s.id and m.day between %(first)s and %(end)s)"""
WAITS = """
select count(*) as articles, count(*) filter (where not processed) as waiting from articles
where source = any(%(compared)s) and day between %(first)s and %(end)s and lang = any(%(languages)s)
group by day >= %(start)s"""


def none(reason):
    return {"change": None, "reason": reason}


def change(conn, filters, reference):
    if not filters.from_:
        return none("all_days")
    if filters.lang in reference.translated:  # only some days' headlines are translated
        return none("translated")
    since = reference.meta["shown_since"]
    days = conn.execute(DAYS, (since,)).fetchone()
    if not days["last"]:
        return none("no_news")
    to = min(filters.to or days["last"], days["last"])
    length = (to - filters.from_).days + 1
    if length < 1:
        return none("no_news")
    if length > MOST_DAYS:
        return none("too_long")
    end = min(to, days["today"] - timedelta(days=1))  # today isn't over
    start = end - timedelta(days=length - 1)
    first = start - timedelta(days=length)
    if str(first) < since:
        return none("before_the_site")
    languages = reference.placed + reference.surest
    params = {"first": first, "start": start, "end": end, "languages": languages}
    held = conn.execute(SOURCES, params).fetchall()
    if len(held) < FEWEST_SOURCES:
        return none("too_few_sources")
    compared = [s["id"] for s in held if (not filters.lang or s["lang"] == filters.lang)
                and (not filters.source or s["id"] in filters.source) and s["id"] not in filters.not_source]
    if not compared:
        return none("no_source_chosen")
    params |= {"compared": compared, "languages": [filters.lang] if filters.lang else languages}
    if any(too_much_waits(period) for period in conn.execute(WAITS, params)):
        return none("waiting")

    where, own_params = replace(filters, from_=first, to=end).where(reference)
    events, areas = {}, {}
    sql = REPORTS.format(where=f"a.source = any(%(compared)s) and {where}", **PERIODS)
    for r in conn.execute(sql, own_params | params):
        if not r["event_type"]:  # Articles that report none
            continue
        # An area counts everything inside it, like its page. A special value is no area.
        inside = reference.chain(r["shown_id"]) if r["shown_id"] in reference.areas else ()
        for totals, key in ((events, r["event_type"]), *((areas, area) for area in inside)):
            pair = totals.setdefault(key, {"id": key, "now": 0, "before": 0})
            pair["now" if r["present"] else "before"] += r["reports"]
    return {"reason": None, "change": {
        "now": {"from": start, "to": end}, "before": {"from": first, "to": start - timedelta(days=1)}, "sources": len(compared),
        "by_event": [events[e] for e in reference.event_types if e in events], "areas": [areas[a] for a in sorted(areas)]}}
