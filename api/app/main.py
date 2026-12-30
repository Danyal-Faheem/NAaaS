import asyncio
import base64
import binascii
import os
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import contextmanager_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from . import export
from .change import change
from .counts import counts, timeline
from .filters import LISTED, NEWEST_FIRST, SPECIALS, Filters, first_seen, headline_query, newer
from .places import MOST_PLACES, new_in
from .reference import Reference
from .standout import standout
from .subjects import OFFERED_IN, SUBJECTS

CONNECTIONS = 8
DOWNLOADS = 2  # of them at a time for whole files, so that a few of those leave the others to the page


@asynccontextmanager
async def lifespan(app):
    # nginx gives up after 30 s, so no question goes on for longer.
    # A request that stops halfway must not keep its transaction: everything that changes a table waits for it.
    # Each question gets its own plan. One plan for all words, which PostgreSQL may choose after ten searches, takes a minute
    # for a common word.
    settings = {"row_factory": dict_row, "options": "-c default_transaction_read_only=on -c statement_timeout=25s "
                                                    "-c idle_in_transaction_session_timeout=60s "
                                                    "-c plan_cache_mode=force_custom_plan"}
    with ConnectionPool(os.environ["DATABASE_URL"], min_size=1, max_size=CONNECTIONS, kwargs=settings,
                        check=ConnectionPool.check_connection) as pool:
        pool.wait()
        app.state.pool, app.state.turns, app.state.downloads = pool, asyncio.Semaphore(CONNECTIONS), asyncio.Semaphore(DOWNLOADS)
        yield


app = FastAPI(title="NAaaS", lifespan=lifespan, docs_url=None, openapi_url="/api/openapi.json", redoc_url=None)
MISSED_HOURS = 3  # a day counts as a gap when the collector was off for at least this long
Portal = Literal["en", "ur", "sd", "ps", "pnb", "bal"]  # the portal's languages, not those of the news
SHORTENED = 0.75  # of an older version's length: a newer one with less only says again what the longer one said
MOST_WAITING = 200  # unprocessed Articles a mark can remember


@app.exception_handler(psycopg.OperationalError)
@app.exception_handler(psycopg.errors.UndefinedTable)
@app.exception_handler(psycopg.errors.UndefinedColumn)
@app.exception_handler(psycopg.errors.UndefinedFunction)
def not_ready(request, error):
    return JSONResponse({"detail": "The database is not ready. Try again shortly."}, 503)


async def connection(request: Request):
    """A request waits here for its turn, which takes no thread. There are 40: if requests waited in them for a connection, a
    crowd would fill them all, and those that have a connection could not go on."""
    async with request.app.state.turns, contextmanager_in_threadpool(request.app.state.pool.connection()) as conn:
        yield conn


def reference(conn=Depends(connection)):
    return Reference(conn)


def checked(filters: Annotated[Filters, Depends()], conn=Depends(connection), ref=Depends(reference)):
    filters.check(ref)
    return replace(filters, q=headline_query(conn, filters.q)) if filters.q else filters


def runs(days):
    """Days in order, as runs of consecutive days."""
    out = []
    for day in days:
        if out and day - out[-1]["to"] == timedelta(days=1):
            out[-1]["to"] = day
        else:
            out.append({"from": day, "to": day})
    return out


def gaps(conn, since):
    """Runs of days on which the collector was off for part or all of the day."""
    return runs(row["day"] for row in conn.execute(
        "select day from collection_days where possible - hours >= %s and day >= %s order by day", (MISSED_HOURS, since)))


@app.get("/api/meta")
def get_meta(conn=Depends(connection), ref=Depends(reference)):
    params = {"runs": Jsonb(ref.meta["runs"]), "since": ref.meta["shown_since"], "shown": ref.placed + ref.surest}
    row = conn.execute("""
        select min(day) filter (where processed) as first_day, max(day) filter (where processed) as last_day,
               count(*) filter (where run_id = %(runs)s ->> lang) as processed,
               count(*) filter (where run_id is distinct from %(runs)s ->> lang and lang = any(%(shown)s)) as waiting
        from articles where day >= %(since)s""", params).fetchone()
    failed = conn.execute("""
        select count(*) as all, count(*) filter (where a.lang = any(%(shown)s)) as shown
        from failures f join articles a on a.id = f.article_id
        where f.run_id = %(runs)s ->> a.lang and a.day >= %(since)s""", params).fetchone()
    sources = conn.execute("""
        select id, name, lang, last_collected_at, state, note, first_day from sources order by name""").fetchall()
    missing = {}
    for m in conn.execute("select source, day from missing_days where day >= %s order by day", (ref.meta["shown_since"],)):
        missing.setdefault(m["source"], []).append(m["day"])
    for source in sources:
        source["missing"] = runs(missing.get(source["id"], []))
    return {"first_day": row["first_day"], "last_day": row["last_day"],
            "boundary_version": ref.meta["boundary_version"],
            "languages": [{"id": lang, "placed": lang in ref.placed or lang in ref.surest or lang in ref.translated,
                           "surest": lang in ref.surest, "looser": ref.looser.get(lang, []), "tested": lang in ref.tested, "searched": lang in ref.searched, "translated": ref.translated.get(lang)}
                          for lang in sorted(ref.languages)],
            "event_types": [{"id": k, "name": v} for k, v in ref.event_types.items()],
            "specials": [{"id": k, "name": v} for k, v in SPECIALS.items()],
            "subjects": [{"id": k, "languages": [lang for lang in OFFERED_IN if lang in v]} for k, v in SUBJECTS.items()],
            "sources": sources,
            "articles": {"processed": row["processed"], "waiting": row["waiting"] - failed["shown"], "failed": failed["all"]},
            "gaps": gaps(conn, ref.meta["shown_since"]),
            "areas": [{**{k: v for k, v in a.items() if k != "shown"}, **ref.shown(a)} for a in ref.areas.values()],
            "retired": ref.retired, "not_shown": ref.not_shown, "pending": ref.meta.get("pending", [])}


@app.get("/api/counts")
def get_counts(filters=Depends(checked), conn=Depends(connection), ref=Depends(reference)):
    return counts(conn, filters, ref)


@app.get("/api/timeline")
def get_timeline(filters=Depends(checked), conn=Depends(connection), ref=Depends(reference)):
    return {"days": timeline(conn, filters, ref)}


@app.get("/api/change")
def get_change(filters=Depends(checked), conn=Depends(connection), ref=Depends(reference)):
    return change(conn, filters, ref)


@app.get("/api/standout")
def get_standout(conn=Depends(connection), ref=Depends(reference), to: date | None = None, area: str | None = None,
                 ui: Portal = "en"):
    if area is not None and area not in ref.areas:
        raise HTTPException(422, f"Unknown area: {area}")
    return standout(conn, ref, to, area, ui)


async def download_turn(request: Request):
    async with request.app.state.downloads:
        yield


def csv_file(turn=Depends(download_turn), filters=Depends(checked), conn=Depends(connection), ref=Depends(reference)):  # its turn first
    file = export.articles(conn, filters, ref)
    try:
        yield file
    finally:
        file.close()  # a cancelled download leaves it open, and it must not outlive its turn on the connection


@app.get("/api/articles.csv")
def get_articles_csv(file=Depends(csv_file), filters=Depends(checked), ref=Depends(reference)):  # the file's turn comes first
    name = export.file_name(filters, ref)
    return StreamingResponse(file, media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


def encode_cursor(row, last):
    """Where a page ends, and the last Article there was when its list was opened."""
    return base64.urlsafe_b64encode(f"{row['day']}|{row['published_at'].isoformat()}|{row['id']}|{last}".encode()).decode()


def decode_cursor(cursor):
    try:
        day, published, article_id, *last = base64.urlsafe_b64decode(cursor).decode().split("|")
        return {"c_day": date.fromisoformat(day), "c_published": datetime.fromisoformat(published), "c_id": int(article_id),
                "c_last": int(*last) if last else 2**63 - 1}  # a page opened before 30 December 2026 has a cursor without it
    except (binascii.Error, ValueError, TypeError):
        raise HTTPException(422, "Unknown cursor") from None


def make_mark(conn, since, newest_day, placed):
    """What a list of Articles could not have held: those added later, and those still waiting to be processed.
    Processing an Article again keeps its id, so it never looks new."""
    last = conn.execute("select coalesce(max(id), 0) as id from articles").fetchone()["id"]
    waiting = conn.execute("""
        select id from articles where not processed and lang = any(%s) and day >= greatest(%s::date - 1, %s::date)
                                  and discovery <> 'archive' order by id desc limit %s""",
                           (placed, newest_day, since, MOST_WAITING)).fetchall()
    ids = ",".join(str(row["id"]) for row in waiting)
    return base64.urlsafe_b64encode(f"{newest_day}|{last}|{ids}".encode()).decode()


def read_mark(mark):
    try:
        day, last, waiting = base64.urlsafe_b64decode(mark).decode().split("|")
        ids = [int(last), *(int(x) for x in waiting.split(",") if x)]
        if not all(0 <= x < 2**63 for x in ids):
            raise ValueError
        return {"n_day": date.fromisoformat(day), "n_last": ids[0], "n_waiting": ids[1:]}
    except (binascii.Error, ValueError):
        raise HTTPException(422, "Unknown mark") from None


# In an entry, only the newest Article that passes the filters is an item of the list; the others go under it: the newest of each other
# Source in `also`, and the older versions of a Source's report in `earlier` of its newest.
NEWEST = f""" and (a.entry is null or not exists (
    select 1 from {LISTED.format("b")}
    and b.entry = a.entry and (b.day, b.published_at, b.id) > (a.day, a.published_at, a.id) and {{others}}))"""


def on_pages(a):
    """SQL condition: the Article was there when the list was opened that is read on from a cursor. A later one is on none of its
    pages, wherever it belongs: it would hide an older version that is still to come, or be followed by one it has shown."""
    return f" and {a}.id <= %(c_last)s"


def reprint(now, a):
    """What a reader may be told about an older version `a` of the report `now`. changed: the newer one has another headline or text,
    and isn't just a shorter one, as the printed paper makes of a long report. order_known: false when both are of one day and
    the hour of one isn't known."""
    order_known = a["day"] != now["day"] or a["time_known"] and now["time_known"]
    differs = (a["title"], a["text_sha1"]) != (now["title"], now["text_sha1"])
    return {"changed": order_known and differs and now["text_length"] >= SHORTENED * a["text_length"], "order_known": order_known}


@app.get("/api/articles")
def get_articles(filters=Depends(checked), conn=Depends(connection), ref=Depends(reference),
                 limit: Annotated[int, Query(ge=1, le=200)] = 50, cursor: str | None = None,
                 new_since: str | None = None):
    where, params = filters.where(ref)
    others, _ = filters.where(ref, "b")
    if new_since:
        listed = filters.where(ref, "v")[0]
        where, others = where + newer("a") + first_seen("a", listed), others + newer("b") + first_seen("b", listed)
        params |= read_mark(new_since)
    conn.commit()  # one snapshot for the totals, the Articles and the mark
    conn.execute("set transaction isolation level repeatable read")
    params["placed"] = ref.placed
    base = f"from {LISTED.format('a')} and {where}"
    columns = ("a.id, a.entry, a.title, a.lang, a.url, a.source, a.published_at, a.time_known, a.day, a.text_sha1, a.text_length, "
               "case when a.shown_id is not null then a.event_type end as event, a.shown_id")
    totals = conn.execute(f"select count(*) as total, count(*) - count(a.entry) + count(distinct a.entry) as entries {base}", params).fetchone()
    after, under_it = "", ""
    if cursor:
        others, under_it = others + on_pages("b"), on_pages("a")
        after = under_it + " and (a.day, a.published_at, a.id) < (%(c_day)s, %(c_published)s, %(c_id)s)"
        params |= decode_cursor(cursor)
    # First which Articles, from the index alone, then their headlines: a rare filter may pass over a whole year of others.
    rows = conn.execute(f"with page as materialized (select a.id {base}{NEWEST.format(others=others)}{after} {filters.order(ref)} limit %(limit)s) "
                        f"select {columns} from page join articles a using (id) {NEWEST_FIRST}", params | {"limit": limit + 1}).fetchall()
    more, rows = len(rows) > limit, rows[:limit]
    following = None
    if more:
        last = params["c_last"] if cursor else conn.execute("select max(id) as id from articles").fetchone()["id"]
        following = encode_cursor(rows[-1], last)
    under = {r["entry"]: [] for r in rows if r["entry"]}
    for r in conn.execute(f"select {columns} {base}{under_it} and a.entry = any(%(entries)s) and a.id <> all(%(items)s) {NEWEST_FIRST}",
                          params | {"entries": list(under), "items": [r["id"] for r in rows]}):
        under[r["entry"]].append(r)
    listed = [*rows, *(r for others in under.values() for r in others)]
    translated = {t["article_id"]: t["title"] for t in conn.execute(
        "select article_id, title from translations where lang = %s and article_id = any(%s)",
        (filters.lang, [r["id"] for r in listed]))} if filters.lang in ref.translated else {}
    for r in listed:
        area = ref.areas.get(shown := r.pop("shown_id"))
        r["place"] = shown and {"id": shown, "name": area["name"] if area else SPECIALS[shown],
                                "names": area["names"] if area else {}}
        r["translated"] = {"lang": filters.lang, "title": translated[r["id"]]} if r["id"] in translated else None
    for r in rows:
        newest = {}  # by Source
        for a in (r, *under.get(r["entry"], [])):  # newest first
            a["earlier"] = []
            if newest.setdefault(a["source"], a) is not a:
                del a["earlier"]
                now = newest[a["source"]]
                now["earlier"].append(a | reprint(now, a))
        r["also"] = list(newest.values())[1:]
        for a in (v for one in newest.values() for v in (one, *one["earlier"])):
            del a["entry"], a["text_sha1"], a["text_length"]  # how we group is our business: the number says nothing to a reader
    mark = None
    if not cursor and not new_since:
        since = ref.meta["shown_since"]
        by_result = filters.area or filters.within or filters.counted_only or filters.q or filters.subject  # then the list holds no Article before its result
        mark = make_mark(conn, since, rows[0]["day"] if rows else since, ref.placed + (ref.surest if by_result else []))
    return {**totals, "items": rows, "next": following, "mark": mark}


@app.get("/api/new")
def get_new(place: Annotated[list[str], Query(min_length=1, max_length=MOST_PLACES)], conn=Depends(connection), ref=Depends(reference),
            since: str | None = None, lang: str | None = None, ui: Portal = "en"):
    for name, values, known in (("place", place, ref.areas), ("lang", [lang] if lang else [], ref.languages)):
        for value in values:
            if value not in known:
                raise HTTPException(422, f"Unknown {name}: {value}")
    return new_in(conn, ref, list(dict.fromkeys(place)), read_mark(since) if since else None, lang, ui, make_mark)
