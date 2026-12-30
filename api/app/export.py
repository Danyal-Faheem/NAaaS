"""The Articles behind a view as a CSV file, one row each, for spreadsheets."""
import csv
import io
import re
import unicodedata
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .filters import LISTED, NO_EVENT, NOTHING, SPECIALS

PAKISTAN = ZoneInfo("Asia/Karachi")
LEVELS = ("province", "division", "district", "tehsil")
HEADER = ("date", "pakistan_time", "source", "language", "headline", "translated_headline", "link", "event_type", "place", "place_id",
          *LEVELS, "boundaries")
AT_ONCE = 1000


def plain(text):
    """A headline that starts like a formula, which a spreadsheet would run, is marked as text."""
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r", "\n")) else text


def slug(name):
    return re.sub("[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()).strip("-")


def file_name(filters, reference):
    """Says what is inside: the place, one Event type or Subject, the days and the language. Of a search it says only that there was
    one, since a name typed there would stay in a folder of downloads."""
    place = filters.area or filters.mentioned
    if place in reference.areas:
        area = reference.areas[place]
        name = slug(area["name"]) + (f"-{LEVELS[area['level'] - 1]}" if area["level"] > 1 else "")  # Lahore is three of them
    else:
        name = slug(SPECIALS[place]) if place else "pakistan"
    parts = ["naaas-articles", f"mentions-{name}" if filters.mentioned and not filters.area else name]
    if filters.within:  # only what the map shows of it
        parts.append("map-view")
    if filters.subject:
        parts.append(slug(filters.subject))
    one = len(filters.event) == 1 and filters.event[0] not in (NO_EVENT, NOTHING)
    if one:
        parts.append(slug(reference.event_types[filters.event[0]]))
    if filters.q or filters.event and not one or filters.not_event or filters.source or filters.not_source or filters.events_only:
        parts.append("filtered")
    since, today = date.fromisoformat(reference.meta["shown_since"]), datetime.now(PAKISTAN).date()
    first = max(filters.from_ or since, since)
    last = max(min(filters.to or today, today), first)
    return "-".join([*parts, str(first), "to", str(last), filters.lang or "all-languages"]) + ".csv"


def row(r, reference, boundaries):
    shown, parents = r["shown_id"], dict.fromkeys(LEVELS, "")
    for area in reference.chain(shown) if shown in reference.areas else ():
        parents[LEVELS[reference.areas[area]["level"] - 1]] = reference.areas[area]["name"]
    place = reference.areas[shown]["name"] if shown in reference.areas else SPECIALS.get(shown, "")
    event = reference.event_types.get(r["event_type"], "No event") if shown else ""
    time = r["published_at"].astimezone(PAKISTAN).strftime("%H:%M") if r["time_known"] else ""
    return (r["day"], time, reference.sources[r["source"]], r["lang"], plain(r["title"]), plain(r["translated"] or ""), r["url"],
            event, place, shown or "", *parents.values(), boundaries)


def articles(conn, filters, reference):
    """The file in pieces, so that a long one never has to fit in memory."""
    where, params = filters.where(reference)
    version = reference.meta["boundary_version"]
    boundaries = " ".join(version[key] for key in ("name", "valid_on") if version.get(key))
    if version.get("corrected"):
        boundaries += f", corrected {version['corrected']}"
    out = io.StringIO()
    out.write("\ufeff")  # without it Excel misreads Urdu
    writer = csv.writer(out)
    writer.writerow(HEADER)
    with conn.cursor(name="export") as cur:
        cur.execute(f"select a.day, a.published_at, a.time_known, a.source, a.lang, a.title, a.url, a.event_type, a.shown_id, "
                    f"(select t.title from translations t where t.article_id = a.id and t.lang = %(lang)s) as translated "
                    f"from {LISTED.format('a')} and {where} {filters.order(reference)}",
                    params | {"placed": reference.placed, "lang": filters.lang})
        while rows := cur.fetchmany(AT_ONCE):
            writer.writerows(row(r, reference, boundaries) for r in rows)
            yield out.getvalue()
            out.seek(0)
            out.truncate()
    yield out.getvalue()
