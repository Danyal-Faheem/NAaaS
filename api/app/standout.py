"""What stands out: the places where many more Sources than usual report one Event type. It counts attention, not harm."""
import re
from datetime import date, timedelta
from fractions import Fraction

from .filters import free
from .reference import TEHSIL

DAYS = 2  # in the window shown, and in each of those before it that say what is usual
BEFORE = 7
FEWEST = 3  # usable windows, or nothing can be called usual
WAITING = Fraction(5, 100)  # of a window's Articles, at most this part may still wait for a result
MORE = 4  # Sources than usual
TIMES = 2  # as many as usual
LEFT_OUT = ("crime", "other")  # in a small district, news of a crime is often about a family
# In at least one of 25 English or Urdu headlines (15 to 29 December 2026), so two that share them can be about anything.
COMMON = set("after and for killed over pakistan افراد اور بحق جاری جاں فیصلہ لیے میں پاکستان پنجاب کرنے کیلئے".split())

WINDOWS = """
select (%(to)s::date - a.day) / %(days)s as back, count(distinct a.source) filter (where a.processed) as sources,
       count(*) as articles, count(*) filter (where not a.processed) as waiting
from articles a where a.day between %(first)s and %(to)s and a.lang = any(%(shown)s) group by 1"""
REPORTS = f"""
select (%(to)s::date - a.day) / %(days)s as back, a.source, a.shown_id, a.event_type, count(*) as articles,
       count(*) filter (where not ({free('a')})) as kept_back
from articles a
where a.day between %(first)s and %(to)s and a.event_type <> all(%(left_out)s) and a.shown_id is not null
group by 1, 2, 3, 4"""
# In a language that the reader knows, if there is one; then the wording that most Sources carry.
HEADLINES = f"""
with wanted as (select * from unnest(%(places)s::text[], %(events)s::text[], %(numbers)s::int[]) as w (shown_id, event_type, number)),
found as (
  select w.number, a.id, a.lang, a.day, a.published_at, a.source, coalesce(a.entry, -a.id) as entry
  from articles a join wanted w using (shown_id, event_type)
  where a.day between %(from)s and %(to)s and {free('a')}
), chosen as (
  select distinct on (number) number, id from (
    select f.*, max(nth) over (partition by number, entry) as carried from (
      select *, dense_rank() over (partition by number, entry order by source) as nth from found) f) counted  -- Sources, not versions
  order by number, array_position(%(languages)s::text[], lang), carried desc, day desc, published_at desc, id desc
)
select number, id, title, lang, url, source, published_at, time_known, day from chosen join articles using (id)"""

# How many Articles of a row also name a place of another row with the same Event type. Step by step, or PostgreSQL compares every
# Article with every place first, which takes 0.3 s.
SHARED = """
with place as materialized (select * from unnest(%(numbers)s::int[], %(events)s::text[], %(places)s::text[]) as p (number, event_type, id)),
report as materialized (
  select p.number, a.event_type, a.id from articles a join place p on p.id = a.shown_id and p.event_type = a.event_type
  where a.day between %(from)s and %(to)s
), named as materialized (
  select r.number, r.event_type, r.id, m.place_id from report r join mentions m on m.article_id = r.id
)
select n.number, p.number as other, count(distinct n.id) as articles
from named n join place p on p.id = n.place_id and p.event_type = n.event_type and p.number <> n.number group by 1, 2"""


def cell_of(reference, shown):
    """The area that a report counts for here: the district for a tehsil, and Islamabad as a whole, whose lower levels only
    repeat it. None for a special value."""
    area = reference.areas.get(shown)
    if area and area["level"] == TEHSIL:
        area = reference.areas[area["parent"]]
    while area and area["parent"] and reference.children[area["parent"]] == [area["id"]] \
            and reference.areas[area["parent"]]["name"].startswith(area["name"]):
        area = reference.areas[area["parent"]]
    return area and area["id"]


def too_much_waits(window):
    """So many Articles wait for a result that the window looks quieter than it was."""
    return window["waiting"] > WAITING * window["articles"]


def usable(windows):
    """Those before the present one that say what is usual, by how many windows back they are."""
    return [back for back, w in windows.items()
            if back and w["sources"] and w["sources"] * 2 >= windows[0]["sources"] and not too_much_waits(w)]


def stand_out(reference, windows, reports):
    """The rows, from the Sources of each window and the reports of each Source, place, Event type and window. An area counts
    everything inside it, like its page. It earns a row by the reports that no smaller area inside it has told already."""
    before = usable(windows)
    if len(before) < FEWEST:
        return []
    now = windows[0]["sources"]

    def tally(reports):
        present, sources = [r for r in reports if r["back"] == 0], {}
        for r in reports:
            sources.setdefault(r["back"], set()).add(r["source"])
        # The mean share of the Sources that report it, for as many Sources as there are now. Exact, for the two limits.
        usual = sum(Fraction(len(sources.get(b, ())), windows[b]["sources"]) for b in before) / len(before) * now
        articles, kept_back = (sum(r[key] for r in present) for key in ("articles", "kept_back"))
        return {"sources": len(sources.get(0, ())), "articles": articles, "usual": usual, "kept_back": kept_back,
                "places": {r["shown_id"] for r in present}}

    inside = {}  # by area and Event type: the area that each report counts for, and the report
    for r in reports:
        area = cell_of(reference, r["shown_id"])
        if area and r["event_type"] not in LEFT_OUT:
            for larger in reference.chain(area):
                inside.setdefault((larger, r["event_type"]), []).append((area, r))
    told, rows = set(), []
    for (area, event), found in sorted(inside.items(), key=lambda item: -reference.areas[item[0][0]]["level"]):  # the smallest first
        left = [(cell, r) for cell, r in found if (cell, event) not in told]
        if len({r["source"] for _, r in left if r["back"] == 0}) < MORE:
            continue  # most end here, before the slow exact shares
        every, rest = tally([r for _, r in found]), tally([r for _, r in left])
        # Its own numbers have to stand out as well, since they are the ones in the row.
        if not all(t["sources"] - t["usual"] >= MORE and t["sources"] >= TIMES * t["usual"] for t in (rest, every)):
            continue
        # A row that is kept back has told its reports too, or a larger area would say what this one mustn't.
        told.update((cell, event) for cell, _ in left)
        if all(t["kept_back"] * 2 < t["articles"] for t in (rest, every)):
            rows.append({"area": area, "event": event, **{key: every[key] for key in ("sources", "articles", "usual")}, "places": rest["places"]})
    return sorted(rows, key=lambda row: (row["usual"] - row["sources"], -row["sources"], row["area"], row["event"]))


def words_of(title):
    return {word for word in re.findall(r"\w+", title.lower()) if len(word) > 2 or word.isdigit()} - COMMON


def alike(one, other):
    """Two headlines in the same language where half of the shorter one's words are in the other one."""
    a, b = words_of(one["title"]), words_of(other["title"])
    return one["lang"] == other["lang"] and bool(a & b) and 2 * len(a & b) >= min(len(a), len(b))


def same_news(conn, reference, rows, params):
    """{(area, other area, Event type)}, each pair both ways round: rows of one Event type where at least half of the Articles of each
    also name the other's area. An Article on "20 killed in Harnai and Kech" is placed in only one of them."""
    events = [row["event"] for row in rows]
    pairs = [(n, row) for n, row in enumerate(rows) if events.count(row["event"]) > 1]
    if not pairs:
        return set()
    tehsils = {}  # an Article can name one that the map doesn't show
    for tehsil, district in reference.not_shown.items():
        tehsils.setdefault(district, []).append(tehsil)
    numbers, events, places = map(list, zip(*((n, row["event"], place) for n, row in pairs for area in reference.inside(row["area"])
                                              for place in (area, *tehsils.get(area, ())))))
    found = conn.execute(SHARED, params | {"numbers": numbers, "events": events, "places": places}).fetchall()
    half = {(f["number"], f["other"]) for f in found if 2 * f["articles"] >= rows[f["number"]]["articles"]}
    return {(rows[n]["area"], rows[other]["area"], rows[n]["event"]) for n, other in half if (other, n) in half}


def nested(reference, rows, same=()):
    """One row for areas inside one another with the same Event type, which often have the same news, placed more or less exactly:
    that of the largest area, with the others in `inside`. Then one for areas side by side with the `same` news: that with the most
    Sources. A headline inside goes when one above it says the same in other words."""
    by_place, top = {(row["area"], row["event"]): row for row in rows}, []
    for row in rows:
        around = [by_place[place] for area in reference.chain(row["area"]) if (place := (area, row["event"])) in by_place]
        if around[-1] is row:
            top.append(row)
        around[-1].setdefault("inside", []).extend([row] if around[-1] is not row else [])
    above = []
    for row in sorted(top, key=lambda r: -r["sources"]):
        over = next((r for r in above if r["event"] == row["event"] and (r["area"], row["area"], row["event"]) in same), None)
        if over:
            over["inside"] += [row, *row.pop("inside")]
        else:
            above.append(row)
    top = [row for row in top if "inside" in row]  # in their order still
    for row in top:
        row["inside"].sort(key=lambda r: (-r["sources"], r["area"]))
        read = [row["headline"]]
        for smaller in row["inside"]:
            if any(alike(smaller["headline"], other) for other in read):
                smaller["headline"] = None
            else:
                read.append(smaller["headline"])
    return top


def standout(conn, reference, to, area, ui):
    conn.commit()  # one snapshot for all of it
    conn.execute("set transaction isolation level repeatable read")
    since = reference.meta["shown_since"]
    last = conn.execute("select a.day from articles a where a.processed and a.day between %s and (now() at time zone 'Asia/Karachi')::date"
                        " order by a.day desc limit 1", (since,)).fetchone()
    if not last:
        return {"from": None, "to": None, "sources": 0, "windows": 0, "too_few_days": True, "unread": False, "rows": []}
    to = max(min(to or last["day"], last["day"]), date.fromisoformat(since))
    begin = date.fromisoformat(since)
    start = max(to - timedelta(days=DAYS - 1), begin)
    params = {"from": start, "to": to, "first": max(start - timedelta(days=DAYS * BEFORE), begin), "days": DAYS, "left_out": list(LEFT_OUT),
              "shown": reference.placed + reference.surest, "languages": list(dict.fromkeys([ui, "ur", "en"]))}
    windows = {0: {"sources": 0, "articles": 0, "waiting": 0}} | {w["back"]: w for w in conn.execute(WINDOWS, params)}
    # Only the days on the site count, so a window that starts earlier isn't whole.
    windows = {back: w for back, w in windows.items() if not back or str(start - timedelta(days=DAYS * back)) >= since}
    rows = stand_out(reference, windows, conn.execute(REPORTS, params))
    if area:
        rows = [row for row in rows if area in reference.chain(row["area"])]
    wanted = [(place, row["event"], number) for number, row in enumerate(rows) for place in row.pop("places")]
    headlines = {}
    if wanted:
        places, events, numbers = map(list, zip(*wanted))
        headlines = {h.pop("number"): h for h in conn.execute(HEADLINES, params | {"places": places, "events": events, "numbers": numbers})}
    for number, row in enumerate(rows):
        row["usual"] = round(float(row["usual"]), 2)
        row["headline"] = headlines[number]  # there is one, since more than half of the Articles that earned the row aren't kept back
    days = len(usable(windows))
    return {"from": start, "to": to, "sources": windows[0]["sources"], "windows": days,
            "too_few_days": days < FEWEST, "unread": too_much_waits(windows[0]), "rows": nested(reference, rows, same_news(conn, reference, rows, params))}
