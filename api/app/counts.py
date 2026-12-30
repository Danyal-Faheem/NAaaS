"""Source-report counting. A Source-report is one Source, shown area, Event type and day; totals are plain sums."""
from dataclasses import replace
from datetime import timedelta

from .filters import LISTED, OUTSIDE

REPORTS = """
with report as (
  select a.source, a.shown_id, a.event_type, a.day, count(*) as articles
  from articles a
  where a.shown_id is not null and {where}
  group by a.source, a.shown_id, a.event_type, a.day
)
select {by}count(event_type) as reports, coalesce(sum(articles), 0)::int as articles,
       coalesce(sum(articles) filter (where event_type is null), 0)::int as no_event
from report {group}"""
GROUPED = {"by": """grouping(shown_id) = 0 as by_area, grouping(event_type) = 0 as by_event, grouping(source) = 0 as by_source,
       shown_id, event_type, source, """,
           "group": "group by grouping sets ((), (shown_id), (shown_id, event_type), (event_type), (source))"}
DAILY = {"by": "day, ", "group": "group by day"}
TOTAL = {"by": "", "group": ""}

TALLY = ("reports", "articles", "no_event")


def add(total, row):
    for key in TALLY:
        total[key] += row[key]


def add_events(total, events):
    for event, reports in events.items():
        total[event] = total.get(event, 0) + reports


def zero():
    return dict.fromkeys(TALLY, 0)


def roll_up(own, own_events, reference):
    """Totals of every Admin area, from the counts placed at each shown area. Special values are returned apart."""
    areas, specials = {}, []
    for shown, row in own.items():
        if shown not in reference.areas:
            specials.append({"id": shown, **row})
            continue
        for area in reference.chain(shown):
            total = areas.setdefault(area, {"id": area, **zero(), "not_specified": 0, "by_event": {}})
            add(total, row)
            add_events(total["by_event"], own_events.get(shown, {}))
        if reference.children.get(shown):
            areas[shown]["not_specified"] += row["reports"]
    for total in areas.values():
        events = total["by_event"]
        total["by_event"] = [{"id": e, "reports": events[e]} for e in reference.event_types if e in events]
    return areas, specials


def not_placed(conn, filters, reference):
    """How many Articles pass the filters but are only listed: we don't place their language, or only the surest of its
    Articles and this isn't one, or not yet."""
    where, params = filters.where(reference)
    return conn.execute(f"select count(*) as n from {LISTED.format('a')} and a.shown_id is null and {where}",
                        params | {"placed": reference.placed}).fetchone()["n"]


def counts(conn, filters, reference):
    where, params = filters.where(reference)
    total, own, own_events, by_event, by_source = zero(), {}, {}, [], []
    for r in conn.execute(REPORTS.format(where=where, **GROUPED), params):
        tally = {key: r[key] for key in TALLY}
        if r["by_area"] and r["by_event"]:  # first: a row for one Event type must never pass for the area's total
            if r["event_type"]:
                own_events.setdefault(r["shown_id"], {})[r["event_type"]] = r["reports"]
        elif r["by_area"]:
            own[r["shown_id"]] = tally
        elif r["by_event"]:
            if r["event_type"]:
                by_event.append({"id": r["event_type"], **tally})
        elif r["by_source"]:
            by_source.append({"id": r["source"], **tally})
        elif r["articles"]:
            total = tally
    areas, specials = roll_up(own, own_events, reference)
    if filters.area and filters.area not in reference.areas:  # a special value has no parts
        parts, not_specified = [], total
    else:
        empty = {**zero(), "not_specified": 0, "by_event": []}
        parts = [areas.get(c, {"id": c, **empty}) for c in reference.children.get(filters.area, [])]
        not_specified = own.get(filters.area, zero())
    if filters.area:  # the counts inside one area say nothing about the others, or about the areas around it
        inside = set(reference.inside(filters.area)) - {filters.area}
        areas, specials = {k: v for k, v in areas.items() if k in inside}, []
    left_out = []  # what the total leaves out, counted exactly as choosing it would
    if filters.exclude_outside_pakistan and not filters.area:
        where, params = replace(filters, area=OUTSIDE).where(reference)
        left_out = [{"id": OUTSIDE, **conn.execute(REPORTS.format(where=where, **TOTAL), params).fetchone()}]
    order = list(reference.event_types)
    return {"area": filters.area, "total": total, "not_placed": not_placed(conn, filters, reference), "parts": parts,
            "not_specified": not_specified, "specials": sorted(specials, key=lambda x: x["id"]), "left_out": left_out,
            "areas": sorted(areas.values(), key=lambda x: x["id"]),
            "by_event": sorted(by_event, key=lambda x: order.index(x["id"])),
            "by_source": sorted(by_source, key=lambda x: (-x["reports"], x["id"]))}


def timeline(conn, filters, reference):
    """The same counts for each day we have results for, days without any included. They add up to the total."""
    span = conn.execute("select min(day) as first, max(day) as last from articles where processed and day >= %s",
                        (reference.meta["shown_since"],)).fetchone()
    if not span["first"]:
        return []
    first, last = max(span["first"], filters.from_ or span["first"]), min(span["last"], filters.to or span["last"])
    where, params = filters.where(reference)
    found = {r["day"]: r for r in conn.execute(REPORTS.format(where=where, **DAILY), params)}
    days = (first + timedelta(days=n) for n in range((last - first).days + 1))
    return [found.get(day) or {"day": day, **zero()} for day in days]
