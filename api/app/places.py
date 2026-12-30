"""What is new in the places that a reader keeps, since a mark or in the last two days."""
from datetime import date, timedelta

from .filters import Filters, first_seen, free, newer

MOST_PLACES = 8
DAYS = 14  # at most, however old the mark
EVENTS = 3  # for each place

REPORTS = """
select a.shown_id, a.event_type as event, a.source, a.time_known, count(*) as articles, max(a.published_at) as last_at
from articles a where {where} group by 1, 2, 3, 4"""
# In a language that the reader knows, if there is one; then the wording that most Sources carry, then the newest.
HEADLINES = f"""
with wanted as (select * from unnest(%(numbers)s::int[], %(shown)s::text[], %(events)s::text[]) as w (number, shown_id, event_type)),
found as (
  select w.number, a.id, a.lang, a.day, a.published_at, a.source, coalesce(a.entry, -a.id) as entry
  from articles a join wanted w using (shown_id, event_type) where {{where}} and {free('a')}
), chosen as (
  select distinct on (number) number, id from (
    select f.*, max(nth) over (partition by number, entry) as carried from (
      select *, dense_rank() over (partition by number, entry order by source) as nth from found) f) counted  -- Sources, not versions
  order by number, array_position(%(languages)s::text[], lang), carried desc, day desc, published_at desc, id desc
)
select number, id, title, lang, url, source, published_at, time_known, day from chosen join articles using (id)"""


def new_in(conn, reference, places, mark, lang, ui, make_mark):
    conn.commit()  # one snapshot for the reports, the headlines and the mark
    conn.execute("set transaction isolation level repeatable read")
    since = date.fromisoformat(reference.meta["shown_since"])
    row = conn.execute("""
        select (select a.day from articles a where a.processed and a.day between %s and (now() at time zone 'Asia/Karachi')::date
                order by a.day desc limit 1) as day, (select max(id) from articles) as id""", (since,)).fetchone()
    last = row["day"] or since
    if mark and mark["n_last"] > (row["id"] or 0):
        mark = None  # of a table that has been built again since
    inside = {place: set(reference.inside(place)) for place in places}
    # From the day before the mark's, as in the list of new Articles.
    from_ = max(max(min(mark["n_day"], last) if mark else last, last - timedelta(days=DAYS - 2)) - timedelta(days=1), since)
    filters, here = Filters(from_=from_, to=last, lang=lang), " and {0}.shown_id = any(%(inside)s) and {0}.event_type is not null"
    where, params = filters.where(reference)
    where += here.format("a")
    params |= {"placed": reference.placed, "inside": sorted(set().union(*inside.values())), "languages": list(dict.fromkeys([ui, "ur", "en"]))}
    if mark:
        # Not only from that day on: the list on the map's page knows the older versions of all its days.
        where += newer("a") + first_seen("a", Filters(to=last, lang=lang).where(reference, "v")[0] + here.format("v"))
        params |= mark
    found = {place: {} for place in places}
    for r in conn.execute(REPORTS.format(where=where), params):
        for place in places:
            if r["shown_id"] in inside[place]:
                event = found[place].setdefault(r["event"], {"event": r["event"], "sources": set(), "articles": 0, "last": (r["last_at"], False)})
                event["sources"].add(r["source"])
                event["articles"] += r["articles"]
                event["last"] = max(event["last"], (r["last_at"], r["time_known"]))
    answer, wanted, rows = [], [], []
    for place in places:
        # "Other" says the least, so it comes last.
        events = sorted(found[place].values(), key=lambda e: (e["event"] != "other", len(e["sources"]), e["last"]), reverse=True)[:EVENTS]
        for e in events:
            e["sources"] = len(e["sources"])
            e["last_at"], e["time_known"] = e.pop("last")
            e["headline"] = None
            if e["event"] != "crime":  # in a small district, news of a crime is often about a family
                wanted.extend((len(rows), shown, e["event"]) for shown in inside[place])
            rows.append(e)
        answer.append({"area": place, "events": events})
    if wanted:
        numbers, shown, events = map(list, zip(*wanted))
        titles = conn.execute(HEADLINES.format(where=where), params | {"numbers": numbers, "shown": shown, "events": events}).fetchall()
        read = set()  # what is new in a district is new in its division and its province too, but only the first of them says it
        for h in sorted(titles, key=lambda h: h["number"]):
            if h["title"] not in read:
                read.add(h["title"])
                rows[h.pop("number")]["headline"] = h
    return {"mark": make_mark(conn, since, last, reference.placed + reference.surest), "since_known": mark is not None,
            "from": from_, "to": last, "places": answer}
