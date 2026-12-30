"""Follow the collector's text file into the articles table, and read its status."""
import hashlib
import json
import math
from array import array
from datetime import date, datetime, time, timedelta
from itertools import islice
from statistics import median
from zoneinfo import ZoneInfo

import numpy as np
import psycopg

from . import placement
from .text import clean_title

PAKISTAN = ZoneInfo("Asia/Karachi")
LOADER = "3"  # raise when code changes what a row holds, so the whole file is loaded again
BATCH = 2000
TAIL_BYTES = 512
COLUMNS = ("url", "source", "lang", "title", "published_at", "time_known", "day", "dateline", "discovery", "fetched_at",
           "text_sha1", "text_offset", "text_length")
# When the whole file is loaded again, as for a new Source, most rows stay as they are. Writing them anyway would leave
# lists and counts slow until the next vacuum.
UPSERT = (f"insert into articles ({', '.join(COLUMNS)}) values ({', '.join('%s' for _ in COLUMNS)}) "
          "on conflict (url) do update set " + ", ".join(f"{c} = excluded.{c}" for c in COLUMNS[1:]) +
          " where ({}) is distinct from ({})".format(*(", ".join(f"{t}.{c}" for c in COLUMNS[1:]) for t in ("articles", "excluded"))))


class StaleText(Exception):
    """The text file no longer holds this Article where the table says it does."""


def publication(r):
    """(published_at, time_known, day). `time_known` is false when only the day can be trusted."""
    published, fetched = (datetime.fromisoformat(r[k]) for k in ("published_at_utc", "fetched_at_utc"))
    if published > fetched:  # the Source's clock runs ahead: it can't be later than when we read it
        return fetched, False, fetched.astimezone(PAKISTAN).date().isoformat()
    local = published.astimezone(PAKISTAN)
    if r.get("published_source") == "url_path" or local.time() == time(0):  # a date with no time
        return datetime.combine(local.date(), time(0), PAKISTAN), False, r["day_pkt"]
    if r["source"] == "jang" and r.get("published_source") == "feed_pubdate":  # it writes the month where the minutes belong
        return published.replace(minute=0, second=0), False, r["day_pkt"]
    return published, True, r["day_pkt"]


def to_row(r, offset, length, sources):
    """Table row for one line of the text file, or None when the Article can't be used."""
    if r.get("gate") != "ok" or r["source"] not in sources or not r.get("day_pkt") or not r.get("published_at_utc"):
        return None
    if "/photos-section/" in r["url"]:  # APP photo pages: the "headline" is the whole caption
        return None
    published, time_known, day = publication(r)
    title = clean_title(r.get("title"))
    if not title or title.lower() == "(no title)":  # as WordPress says: then the text opens with the headline, or has none
        title = clean_title(r["body_text"].strip().split("\n")[0])
    title = title.replace("\0", "")  # the database has no such letter
    return (r["url"], r["source"], r["lang"], title, published, time_known, day,
            r.get("dateline"), r["discovery"], r["fetched_at_utc"], r["body_sha1"], offset, length)


def tail(f, position, sources):
    """Fingerprint of the bytes just before `position` and of the Sources we load.

    It changes when the file is rebuilt or cut short, and when a Source is added: its earlier lines were passed over.
    """
    start = max(0, position - TAIL_BYTES)
    f.seek(start)
    return hashlib.sha1(LOADER.encode() + ",".join(sorted(sources)).encode() + f.read(position - start)).hexdigest()


# What the database says to a row it can't hold, such as one with an address of thousands of letters
REFUSED = (psycopg.DataError, psycopg.IntegrityError, psycopg.errors.ProgramLimitExceeded, UnicodeError)


def load(conn, rows):
    """Store the rows. One that the database refuses is left out, so that it can't stop the others for good. Returns how
    many were left out."""
    try:
        with conn.transaction(), conn.cursor() as cur:
            cur.executemany(UPSERT, rows)
        return 0
    except REFUSED:
        refused = 0
    for row in rows:
        try:
            with conn.transaction():
                conn.execute(UPSERT, row)
        except REFUSED as e:
            print(f"not loaded ({type(e).__name__}): {row[0][:200]!r}", flush=True)
            refused += 1
    return refused


def replaced(f, position):
    """(the offsets of the lines from `position` on that a later one replaces, because it has the same address; the end of
    what was read). Only numbers are kept: a year has 700,000 lines."""
    addresses, offsets = array("q"), array("q")
    f.seek(position)
    for line in f:
        if not line.endswith(b"\n"):
            break
        try:
            addresses.append(hash(json.loads(line)["url"]))
            offsets.append(position)
        except (ValueError, KeyError, TypeError):
            pass
        position += len(line)
    addresses, offsets = np.array(addresses), np.array(offsets)
    order = np.argsort(addresses, kind="stable")  # each address's lines in the order of the file
    again = np.flatnonzero(addresses[order[:-1]] == addresses[order[1:]])
    return set(offsets[order[again]].tolist()), position


AHEAD = {}  # path: (offsets of replaced lines, end of what was read, fingerprint there), while much of a file is left to load


def look_ahead(f, path, position):
    """The lines to pass over in a file of which more than one step is left to load. Otherwise loading it again would bring
    back each old version of a text on the way to the last, and each would ask for a new result."""
    if path not in AHEAD or position >= AHEAD[path][1]:
        lines, end = replaced(f, position)
        AHEAD[path] = lines, end, tail(f, end, ())
    return AHEAD[path][0]


def ingest(conn, path, sources):
    """Load new complete lines. Returns (rows loaded, rows skipped)."""
    with conn.transaction():
        if not conn.execute("select pg_try_advisory_xact_lock(4801)").fetchone()[0]:
            return 0, 0  # another worker is loading
        got = conn.execute("select position, tail from feed where path = %s", (path,)).fetchone()
        rows, unusable, skipped = {}, set(), 0
        with open(path, "rb") as f:
            position = got[0] if got else 0
            _, end, fingerprint = AHEAD.get(path, (None, 0, None))
            if got and (tail(f, position, sources) != got[1] or fingerprint and tail(f, end, ()) != fingerprint):
                position = 0  # load everything again, updating rows in place
                AHEAD.pop(path, None)
                conn.execute("delete from failures")
            f.seek(position)
            lines = [line for line in islice(f, BATCH) if line.endswith(b"\n")]  # the last may still be being written
            if len(lines) == BATCH and f.read(1):
                old = look_ahead(f, path, position)
            else:
                old = ()  # the last step sees for itself what it holds twice
                AHEAD.pop(path, None)
            for line in lines:
                if position in old:
                    skipped += 1
                    position += len(line)
                    continue
                url = row = None
                try:
                    r = json.loads(line)
                    url = r["url"]
                    row = to_row(r, position, len(line), sources)
                except (ValueError, KeyError, TypeError):
                    pass
                if row:
                    rows[url] = row
                    unusable.discard(url)
                else:
                    skipped += 1
                    rows.pop(url, None)
                    unusable.add(url)
                position += len(line)
            fingerprint = tail(f, position, sources)
        unusable.discard(None)
        if unusable:
            # What they matched is compared again, because an entry can be named after an Article that goes.
            conn.execute("""with gone as (select id from articles where url = any(%s))
                            update articles set compared = null where id in (
                                select b from similar_pairs where a in (select id from gone) union all
                                select a from similar_pairs where b in (select id from gone))""", (list(unusable),))
            conn.execute("delete from articles where url = any(%s)", (list(unusable),))
        refused = load(conn, list(rows.values()))
        conn.execute("insert into feed (path, position, tail) values (%s, %s, %s) "
                     "on conflict (path) do update set position = excluded.position, tail = excluded.tail",
                     (path, position, fingerprint))
        placement.settle(conn)
    return len(rows) - refused, skipped + refused


def loaded(conn, f, sources):
    """Whether the open text file is the one that was loaded, so that the table says where its texts are."""
    got = conn.execute("select position, tail from feed where path = %s", (f.name,)).fetchone()
    return bool(got) and tail(f, got[0], sources) == got[1]


def read_body(f, offset, length, url, sha1):
    f.seek(offset)
    try:
        r = json.loads(f.read(length))
        if r["url"] == url and r["body_sha1"] == sha1:
            return r["body_text"]
    except (ValueError, KeyError, TypeError):
        pass
    raise StaleText(url)


PAUSED = ("paused", "Paused, because our disk is nearly full")
STOPPED_AFTER = 20 * 60  # the collector rewrites its status every 5 minutes
REFUSING = ("blocked", "It refuses automated requests, so we don't fetch from it")
REASONS = (("challenge or block page", REFUSING),  # first, because it goes on to name the page and the answer it got
           ("HTTP 429", ("limited", "It asked us to slow down, so we wait before trying again")),
           ("robots.txt unreachable", ("unreachable", "We couldn't reach it; we try again within the hour")),
           ("robots.txt", ("blocked", "We couldn't check its robots.txt rules, so we don't fetch from it")),
           ("HTTP 503", ("unreachable", "It said it was busy; we try again when it told us to")),
           ("consecutive errors", ("unreachable", "It kept returning errors; we try again within the hour")))


def source_states(status, sources, now):
    """{source: (state, note)} from the collector's status file. `quiet` is decided from the database."""
    try:
        age = now - datetime.fromisoformat(status["updated_utc"]).timestamp()
    except (KeyError, TypeError, ValueError):
        age = STOPPED_AFTER + 1
    if age > STOPPED_AFTER:
        return {key: ("stopped", "Our collector is not running") for key in sources}
    out = {}
    for key in sources:
        kv = ((status.get("sources") or {}).get(key) or {}).get("db", {}).get("kv")
        if kv is None:
            continue  # its state could not be read this time: keep the last one
        out[key] = PAUSED if status.get("pause_reason") else ("ok", None)
        if float(kv.get("blocked_until") or 0) > now:
            reason = kv.get("blocked_reason") or ""
            out[key] = next((state for text, state in REASONS if text in reason), REFUSING)
    return out


class Hours:
    """What the collector's hourly log says, by day in Pakistan time. The log has a line for every Source and hour, too many
    after a year to read again each minute, so follow() reads only what is new. A set of hours is a number with a bit for each."""

    def __init__(self, lines=()):
        self.ran = {}  # day: hours in which the collector ran
        self.sources = {}  # Source: {day: [hours logged, hours with a good reading of its list, new Articles on it]}
        self.position, self.tail = 0, None
        for line in lines:
            self.add(line)

    def add(self, line):
        try:
            r = json.loads(line)
            day, hour = r["hour_pkt"].split()[:2]
            day, hour = date.fromisoformat(day), 1 << int(hour[:2])
            self.ran[day] = self.ran.get(day, 0) | hour
            counters = r["counters"]
            of_day = self.sources.setdefault(r["source"], {}).setdefault(day, [0, 0, 0])
            of_day[0] |= hour
            if counters.get("polls_ok") and counters.get("poll_listed"):
                of_day[1] |= hour
            of_day[2] += counters.get("poll_new", 0)
        except (ValueError, KeyError, TypeError, AttributeError):
            pass

    def follow(self, path):
        with open(path, "rb") as f:
            if tail(f, self.position, ()) != self.tail:  # another file, or this one was rebuilt
                self.__init__()
            f.seek(self.position)
            for line in f:
                if not line.endswith(b"\n"):
                    break  # still being written
                self.add(line)
                self.position += len(line)
            self.tail = tail(f, self.position, ())


def first_hour(hours):
    return (hours & -hours).bit_length() - 1


def collection_days(log, now):
    """[(day, hours the collector ran, hours it could have run)] in Pakistan time, from its hourly log."""
    if not log.ran:
        return []
    local, day, out = now.astimezone(PAKISTAN), min(log.ran), []
    first = day
    while day <= local.date():
        possible = (local.hour if day == local.date() else 24) - (first_hour(log.ran[day]) if day == first else 0)
        out.append((day, min(log.ran.get(day, 0).bit_count(), possible), possible))
        day += timedelta(days=1)
    return out


MISSED_HOURS = 3  # hours without a good reading of a Source's list before its day is in doubt
FILLED = 0.6  # share of a Source's usual Articles that settles the doubt


def doubtful_days(log, now):
    """{source: {day: True when Articles may have been missed}}, for whole days in Pakistan time, from the hourly log.

    Only a known cause puts a day in doubt: we couldn't read the Source's list for 3 hours or more (our collector was off,
    or the Source refused us), or the list showed nothing new all day. A low count alone never does. A Source that was
    left out for a whole day while the others were read starts again from its next hour: it wasn't collected yet. (One on
    hold is still logged, so its days stay in doubt.)
    """
    today, out = now.astimezone(PAKISTAN).date(), {}
    running = {day for days in log.sources.values() for day in days}
    for source, days in log.sources.items():
        absent = max((day for day in running if min(days) < day < today and day not in days), default=date.min)
        if max(days) < absent:
            continue  # tried once and not logged since
        day = min(d for d in days if d > absent)
        possible = 24 - first_hour(days[day][0])
        while day < today:
            _, read, new = days.get(day, (0, 0, 0))
            out.setdefault(source, {})[day] = possible - read.bit_count() >= MISSED_HOURS or not new
            day, possible = day + timedelta(days=1), 24
    return out


def read_archives(status, sources, refusing=()):
    """What the Sources' own archives say about each day, from the collector's status: ({source: {day: (listed, left)}},
    the Sources whose archive can't be read right now, for which the last answer still holds). A list that is still being
    built will be whole soon, unless the Source refuses us: then its days are judged without it."""
    archives, unread = {}, set()
    for source in sources:
        db = ((status.get("sources") or {}).get(source) or {}).get("db") or {}
        state = db.get("archive_state", "reading" if "archive_days" in db else None)
        if db.get("kv") is None or (state == "reading" and source not in refusing):
            unread.add(source)
        elif state == "whole":  # not when a list of it never opened
            archives[source] = {date.fromisoformat(day): counts for day, counts in db["archive_days"].items()}
    return archives, unread


def full_day(source, days, held):
    """The fewest Articles that count as a full day of a Source, judged by its days that aren't in doubt."""
    good = [held.get((source, day), 0) for day, doubt in days.items() if not doubt]
    return FILLED * median(good) if good else math.inf


def read_whole(archive, day):
    """Whether an archive listed everything of a day and we have fetched it. The archive was read on its last day or
    later, so it is whole for the days before that, and a day it leaves out had no Articles."""
    return bool(archive) and min(archive) <= day < max(archive) and not archive.get(day, (0, 0))[1]


def missing_days(doubtful, held, archives):
    """[(source, day)] for the days in doubt that nothing has filled since.

    held: {(source, day): Articles we have}. archives: {source: {day: (listed, left)}}, what the Source's own archive
    listed for each day and how much of that we still have to fetch.
    """
    out = []
    for source, days in doubtful.items():
        enough = full_day(source, days, held)
        for day, doubt in days.items():
            n = held.get((source, day), 0)
            if doubt and not read_whole(archives.get(source), day) and (n < enough or not n):
                out.append((source, day))
    return out


GAP = 3  # so many poor days in a row are a gap in what we hold. Some newspapers have two every weekend
WEEK = 7  # days whose mean says how much we hold: with a few Articles a day, three poor days in a row are no gap


def first_days(doubtful, held, archives):
    """{source: the day from which we hold it properly}: the first day we followed it, or an earlier one if its lists or its
    archive still gave us the days from there on. Going back, we stop at the first gap. A good day beyond it says little while an
    archive is being fetched, and neither does the oldest Article: a feed can go back for weeks with one item a day.

    held should begin some weeks before the first day that matters, or a Source that was only silent then seems to join later."""
    out, oldest = {}, min((day for _, day in held), default=date.max)
    for source, days in doubtful.items():
        followed, enough, archive = min(days), max(1, full_day(source, days, held)), archives.get(source)
        first, day, poor = followed, followed - timedelta(days=1), 0
        while day >= oldest and poor < GAP:
            n = held.get((source, day), 0)
            week = sum(held.get((source, day - timedelta(days=back)), 0) for back in range(WEEK)) / WEEK
            if max(n, week) >= enough or read_whole(archive, day):
                first, poor = day if n else first, 0
            elif not archive or day < max(archive):  # from its last entry on it may just have been silent
                poor += 1
            day -= timedelta(days=1)
        out[source] = first
    return out
