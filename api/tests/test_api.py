"""Counting rules, checked against a throwaway database (TEST_DATABASE_URL), never the real one."""
import asyncio
import base64
import csv
import inspect
import io
import json
import os
import threading
import time
from datetime import date, datetime
from types import SimpleNamespace

import anyio
import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from app import export
from app.filters import Filters

URL = os.environ["TEST_DATABASE_URL"]
os.environ["DATABASE_URL"] = URL
SCHEMA = os.environ["SCHEMA_SQL"]

AREAS = [("P", 1, "Punjab", None), ("D1", 2, "Lahore", "P"), ("X1", 3, "Lahore", "D1"), ("X2", 3, "Kasur", "D1"),
         ("D2", 2, "Multan", "P"), ("X3", 3, "Multan", "D2"), ("S", 1, "Sindh", None), ("T", 4, "A tehsil", "X1"),
         ("T2", 4, "Another tehsil", "X1"), ("ONLY", 4, "Kasur", "X2"), ("M1", 4, "Multan City", "X3"), ("M2", 4, "Shujabad", "X3")]
# source, day, shown area, Event type
ARTICLES = [
    ("geo", "2026-12-27", "X1", "crime"), ("geo", "2026-12-27", "X1", "crime"),  # one Source-report, two Articles
    ("dawn", "2026-12-27", "X1", "crime"), ("geo", "2026-12-28", "X1", "crime"),
    ("geo", "2026-12-27", "X2", "crime"), ("geo", "2026-12-27", "D1", "crime"), ("geo", "2026-12-27", "P", "health"),
    ("aaj", "2026-12-28", "X3", "health"), ("aaj", "2026-12-28", "UNPLACED", "crime"),
    ("aaj", "2026-12-28", "X3", None),  # reports no event: an Article, never a Source-report
    ("geo", "2026-12-28", "OUTSIDE_PAKISTAN", "crime"), ("dawn", "2026-12-27", "OUTSIDE_PAKISTAN", "health"),
    ("dawn", "2026-12-27", "OUTSIDE_PAKISTAN", "health"),
]


def add_result(cur, article, shown="X1", event="crime", main=None, run="r", held=None):
    """What the worker stores for an Article: made by this run from its present text and headline."""
    cur.execute("insert into extractions (article_id, run_id, text_sha1, title_md5, main_id, main_confidence, place_options,"
                " shown_id, event_type, event_confidence, event_options, held, words)"
                " select id, %s, text_sha1, md5(title), %s, 1, '[]', %s, %s, 1, '{}', %s, '1' from articles where id = %s",
                (run, main or shown, shown, event, held, article))


@pytest.fixture(scope="module")
def client():
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        cur.execute("drop schema public cascade; create schema public")
        cur.execute(open(SCHEMA).read())
        cur.execute("alter table articles alter column compared set default '1'")  # as the worker leaves them
        cur.executemany("insert into sources (id, name, lang) values (%s, %s, %s)",
                        [("geo", "Geo News", "en"), ("dawn", "Dawn", "en"), ("aaj", "Aaj", "ur")])
        cur.execute("update sources set first_day = '2026-12-20' where id = 'aaj'")
        cur.executemany("insert into event_types values (%s, %s, %s)", [("crime", "Crime", 0), ("health", "Health", 1)])
        cur.executemany("insert into areas (id, level, name_en, parent) values (%s, %s, %s, %s)", AREAS)
        cur.execute("insert into runs (id, config) values ('r', '{}')")
        cur.execute("insert into meta values ('boundary_version', '{}'), ('shown_since', '\"2026-12-15\"'),"
                    " ('runs', '{\"en\": \"r\", \"ur\": \"r\"}'), ('words', '{\"en\": \"1\", \"ur\": \"1\"}')")
        cur.executemany("insert into collection_days values (%s, %s, %s)", [
            ("2026-12-17", 24, 24), ("2026-12-18", 14, 24), ("2026-12-19", 0, 24), ("2026-12-20", 22, 24),
            ("2026-12-21", 20, 24)])
        cur.executemany("insert into missing_days values (%s, %s)", [("geo", d) for d in ("2026-12-14", "2026-12-18", "2026-12-19", "2026-12-21")])
        for i, (source, day, shown, event) in enumerate(ARTICLES):
            lang = "ur" if source == "aaj" else "en"
            cur.execute("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1,"
                        " text_offset, text_length) values (%s, %s, %s, %s, %s, %s, 'poll', now(), '', 0, 0) returning id",
                        (f"https://x.test/{i}", source, lang, f"T{i}", f"{day}T05:00:00Z", day))
            add_result(cur, cur.fetchone()[0], shown, event)
    from app.main import app
    with TestClient(app) as client:
        yield client


def get(client, path, **params):
    r = client.get(f"/api/{path}", params=params)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_api_cannot_change_anything(client):
    from app.main import app
    with app.state.pool.connection() as conn, pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        conn.execute("delete from articles")


LEFT_OUT = {"exclude_outside_pakistan": "true"}
TALLY = ("reports", "articles", "no_event")


def tally(row):
    return {key: row[key] for key in TALLY}


@pytest.mark.parametrize("params", [{}, {"event": "crime"}, {"source": ["geo", "dawn"]}, {"lang": "ur"},
                                    {"from": "2026-12-28"}, {"to": "2026-12-27"}])
def test_leaving_out_foreign_news_keeps_the_sum_rule(client, params):
    everything, home = get(client, "counts", **params), get(client, "counts", **params, **LEFT_OUT)
    [outside] = home["left_out"]
    assert everything["left_out"] == [] and outside["id"] == "OUTSIDE_PAKISTAN"
    assert outside["id"] not in [s["id"] for s in home["specials"]]
    for key in TALLY:
        assert sum(x[key] for x in home["parts"] + home["specials"]) + home["not_specified"][key] == home["total"][key]
        assert sum(x[key] for x in home["by_source"]) == home["total"][key]
        assert home["total"][key] + outside[key] == everything["total"][key]
    assert sum(x["reports"] for x in home["by_event"]) == home["total"]["reports"]
    assert home["parts"] == everything["parts"] and home["areas"] == everything["areas"]
    assert get(client, "articles", **params, **LEFT_OUT)["total"] == home["total"]["articles"]
    alone = get(client, "counts", **params, area="OUTSIDE_PAKISTAN")["total"]
    assert alone == tally(outside)


def test_foreign_news_is_listed_only_when_it_is_left_in_or_chosen(client):
    def listed(**params):
        return {a["place"]["id"] for a in get(client, "articles", **params)["items"]}

    assert "OUTSIDE_PAKISTAN" in listed() and "OUTSIDE_PAKISTAN" not in listed(**LEFT_OUT)
    assert listed(area="OUTSIDE_PAKISTAN", **LEFT_OUT) == {"OUTSIDE_PAKISTAN"}
    assert get(client, "counts", area="OUTSIDE_PAKISTAN", **LEFT_OUT)["total"] == {"reports": 2, "articles": 3, "no_event": 0}
    assert get(client, "counts", area="OUTSIDE_PAKISTAN", **LEFT_OUT)["left_out"] == []
    assert get(client, "counts", area="P", **LEFT_OUT) == get(client, "counts", area="P")


def add_article(cur, number, day, shown="X1", processed=True, discovery="poll", source="geo", title="new", hour=5):
    cur.execute("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1,"
                " text_offset, text_length) values (%s, %s, 'en', %s, %s, %s, %s, now(), '', 0, 0) returning id",
                (f"https://x.test/new-{number}", source, title, f"{day}T{hour:02}:00:00Z", day, discovery))
    article = cur.fetchone()[0]
    if processed:
        add_result(cur, article, shown)
    return article


def test_only_articles_the_list_could_not_have_held_are_new(client):
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        try:
            waiting = add_article(cur, 1, "2026-12-28", processed=False)
            mark = get(client, "articles", area="P")["mark"]

            def fresh(**params):
                return get(client, "articles", new_since=mark, **{"area": "P", **params})["total"]

            assert fresh() == 0
            cur.execute("update extractions set processed_at = now()")  # processed again
            cur.execute("update extractions set shown_id = 'X1' where main_id = 'UNPLACED'")  # moved into this filter
            assert fresh() == 0
            add_result(cur, waiting)  # it was still waiting when the list was loaded
            add_article(cur, 2, "2026-12-28")
            add_article(cur, 3, "2026-12-26")  # too old to be news
            add_article(cur, 4, "2026-12-28", "OUTSIDE_PAKISTAN")
            add_article(cur, 5, "2026-12-28", discovery="archive")  # backfill
            assert fresh() == 2
            assert fresh(source="dawn") == 0
            everywhere = get(client, "articles", new_since=mark)
            assert everywhere["total"] == 3 and everywhere["mark"] is None
            assert get(client, "articles", new_since=mark, **LEFT_OUT)["total"] == 2
            add_article(cur, 6, "2026-12-27")  # published before midnight, found after it
            assert fresh() == 3
        finally:
            cur.execute("update extractions set shown_id = main_id where main_id = 'UNPLACED'")
            cur.execute("delete from articles where title = 'new'")


def test_a_source_report_is_one_source_area_type_and_day(client):
    c = get(client, "counts", area="X1")
    assert c["total"] == {"reports": 3, "articles": 4, "no_event": 0}
    assert c["parts"] == [] and c["not_specified"] == c["total"]


@pytest.mark.parametrize("params", [{}, {"area": "P"}, {"area": "D1"}, {"event": "crime"}, {"source": ["geo", "aaj"]},
                                    {"lang": "ur"}, {"from": "2026-12-28"}, {"to": "2026-12-27", "area": "P"}])
def test_the_parts_always_equal_the_whole(client, params):
    c = get(client, "counts", **params)
    for key in TALLY:
        assert sum(x[key] for x in c["parts"] + c["specials"]) + c["not_specified"][key] == c["total"][key]
        assert sum(x[key] for x in c["by_source"]) == c["total"][key]
    assert sum(x["reports"] for x in c["by_event"]) == c["total"]["reports"]
    assert get(client, "articles", **params)["total"] == c["total"]["articles"]


def test_a_part_shown_alone_matches_its_figure_in_the_parent(client):
    parts = {p["id"]: p for p in get(client, "counts", area="P")["parts"]}
    for area, part in parts.items():
        alone = get(client, "counts", area=area)
        assert alone["total"] == tally(part)
        assert alone["not_specified"]["reports"] == part["not_specified"]


@pytest.mark.parametrize("params", [{}, {"area": "P"}, {"area": "D1"}, {"event": "crime"}, {"lang": "ur"}])
def test_each_parts_event_types_add_up_to_its_reports(client, params):
    for part in get(client, "counts", **params)["parts"]:
        assert sum(e["reports"] for e in part["by_event"]) == part["reports"]
        alone = get(client, "counts", **{**params, "area": part["id"]})["by_event"]
        assert part["by_event"] == [{"id": e["id"], "reports": e["reports"]} for e in alone if e["reports"]]


def test_event_types_are_rolled_up_from_the_areas_inside(client):
    punjab = get(client, "counts")["parts"][0]
    assert punjab["id"] == "P" and punjab["by_event"] == [{"id": "crime", "reports": 5}, {"id": "health", "reports": 2}]


@pytest.mark.parametrize("params", [{}, {"event": "crime"}, {"lang": "ur"}, {"to": "2026-12-27"}])
def test_every_level_accounts_for_every_article(client, params):
    """At any level, what is drawn, what stops above it and the special values make up the whole."""
    c = get(client, "counts", **params)
    level = {a["id"]: a["level"] for a in get(client, "meta")["areas"]}
    for shown in (1, 2, 3):
        drawn = sum(a["reports"] for a in c["areas"] if level[a["id"]] == shown)
        above = sum(a["not_specified"] for a in c["areas"] if level[a["id"]] < shown)
        assert drawn + above + sum(s["reports"] for s in c["specials"]) == c["total"]["reports"]


def test_every_area_has_the_figures_it_has_alone(client):
    areas = {a["id"]: a for a in get(client, "counts")["areas"]}
    assert set(areas) == {"P", "D1", "X1", "X2", "D2", "X3"}  # those with Articles
    inside = {"P": {"D1", "X1", "X2", "D2", "X3"}, "D1": {"X1", "X2"}, "D2": {"X3"}}
    for area, row in areas.items():
        alone = get(client, "counts", area=area)
        assert alone["total"] == tally(row)
        assert alone["areas"] == [areas[a] for a in sorted(inside.get(area, ()))]
    assert get(client, "counts", area="UNPLACED")["areas"] == []


def test_not_specified_is_the_areas_own_share(client):
    c = get(client, "counts", area="P")
    assert c["not_specified"] == {"reports": 1, "articles": 1, "no_event": 0}
    assert {p["id"]: p["not_specified"] for p in c["parts"]} == {"D1": 1, "D2": 0}


def test_an_article_without_an_event_is_listed_but_not_reported(client):
    assert get(client, "counts", area="D2")["total"] == {"reports": 1, "articles": 2, "no_event": 1}
    everything = get(client, "counts")
    assert everything["total"]["no_event"] == 1 and get(client, "counts", event="health")["total"]["no_event"] == 0
    assert {t["id"] for t in everything["areas"] + everything["by_source"] if t["no_event"]} == {"P", "D2", "X3", "aaj"}


@pytest.mark.parametrize("params", [{"events_only": "true"}, {"not_event": "NO_EVENT"}, {"event": ["crime", "health"]}])
def test_only_articles_that_report_an_event(client, surest, params):
    everything, only = get(client, "counts"), get(client, "counts", **params)
    assert only["total"] == {**everything["total"], "articles": everything["total"]["articles"] - 1, "no_event": 0}
    assert everything["total"]["no_event"] == 1 and (everything["not_placed"], only["not_placed"]) == (3, 0)
    listed = get(client, "articles", **params)
    assert listed["total"] == only["total"]["articles"] and all(i["event"] for i in listed["items"])
    cur, ids = surest
    add_result(cur, ids["waiting"])  # not in that list before, so it is new there
    assert [i["title"] for i in get(client, "articles", new_since=listed["mark"], **params)["items"]] == ["waiting"]


@pytest.mark.parametrize("params", [{"not_event": "crime"}, {"event": ["health", "NO_EVENT"]}])
def test_an_article_that_was_listed_before_its_result_is_not_new_with_it(client, surest, params):
    cur, ids = surest
    listed = get(client, "articles", **params)
    assert "waiting" in [i["title"] for i in listed["items"]]
    add_result(cur, ids["waiting"], event="health")
    assert get(client, "articles", new_since=listed["mark"], **params)["total"] == 0


@pytest.mark.parametrize("params", [{}, LEFT_OUT, {"lang": "sd"}, {"lang": "en"}, {"area": "D2"}, {"to": "2026-12-27"}, {"source": ["awaz", "aaj"]}])
def test_every_article_is_under_exactly_one_event_type(client, surest, params):
    """Or the boxes in the web app's list wouldn't say what is shown."""
    def links(**more):
        return {r["link"] for r in read_csv(client, **params, **more)}

    every = ["crime", "health", "NO_EVENT"]
    everything, under = links(), {event: links(event=event) for event in every}
    assert sum(map(len, under.values())) == len(everything) and set().union(*under.values()) == everything
    for event, own in under.items():
        others = [other for other in every if other != event]
        assert links(not_event=event) == links(event=others) == everything - own and links(not_event=others) == own
        for more in ({"event": event}, {"not_event": event}):
            count = get(client, "counts", **params, **more)
            assert get(client, "articles", **params, **more)["total"] == len(links(**more)) == count["total"]["articles"] + count["not_placed"]


def test_sources_can_be_left_out(client, surest):
    def links(**params):
        return {r["link"] for r in read_csv(client, **params)}

    sources = ["geo", "dawn", "aaj", "awaz"]
    for source in sources:
        assert links(source=source) and links(not_source=source) == links() - links(source=source)
    assert links(not_source=sources) == set() and links(source=["geo", "dawn"], not_source="dawn") == links(source="geo")


@pytest.mark.parametrize("params", [{"event": "none"}, {"source": "none"}])
def test_a_reader_who_ticks_nothing_sees_nothing(client, surest, params):
    listed, count = get(client, "articles", **params), get(client, "counts", **params)
    assert (listed["total"], listed["items"], listed["next"]) == (0, [], None)
    assert count["total"] == {"reports": 0, "articles": 0, "no_event": 0} and count["not_placed"] == 0 and count["by_source"] == []
    assert read_csv(client, **params) == []


@pytest.mark.parametrize("params", [{"not_event": "theft"}, {"not_event": "none"}, {"not_source": "none"}, {"not_source": "x"}, {"source": "NO_EVENT"}])
def test_an_unknown_value_to_leave_out_is_refused(client, params):
    assert client.get("/api/counts", params=params).status_code == 422


def test_special_values_filter_but_have_no_parts(client):
    c = get(client, "counts", area="UNPLACED")
    assert c["total"] == {"reports": 1, "articles": 1, "no_event": 0} and c["parts"] == [] and c["specials"] == []


@pytest.fixture
def entry(client):
    """The same news from three Sources, as one entry: {Source: Article id}. Dawn's is the newest."""
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        ids = {}
        for source, day, hour, shown, event in (("geo", "2026-12-27", 9, "X1", "crime"), ("dawn", "2026-12-28", 9, "X3", "health"),
                                                ("aaj", "2026-12-28", 1, "X1", None)):
            cur.execute("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1,"
                        " text_offset, text_length) values (%s, %s, 'en', 'same', %s, %s, 'poll', now(), '', 0, 0) returning id",
                        (f"https://x.test/same-{source}", source, f"{day}T{hour:02}:00:00Z", day))
            ids[source] = cur.fetchone()[0]
            add_result(cur, ids[source], shown, event)
        cur.execute("update articles set entry = %s where title = 'same'", (min(ids.values()),))
        yield ids
        cur.execute("delete from articles where title = 'same'")


def test_an_entry_is_one_item_under_its_newest_article(client, entry):
    got = get(client, "articles")
    assert (got["total"], got["entries"]) == (len(ARTICLES) + 3, len(ARTICLES) + 1)
    [item] = [i for i in got["items"] if i["id"] in entry.values()]
    assert item["id"] == entry["dawn"] and [a["source"] for a in item["also"]] == ["aaj", "geo"]
    assert item["place"]["name"] == "Multan" and [(a["place"]["name"], a["event"]) for a in item["also"]] == [
        ("Lahore", None), ("Lahore", "crime")]  # each keeps its own result
    assert set(item) - {"also"} == set(item["also"][0]) and all(a["earlier"] == [] for a in (item, *item["also"])) and all(i["also"] == [] for i in got["items"] if i is not item)


@pytest.mark.parametrize("params, leader, others", [
    ({"source": "geo"}, "geo", []), ({"to": "2026-12-27"}, "geo", []), ({"area": "X1"}, "aaj", ["geo"]),
    ({"event": ["crime", "health"]}, "dawn", ["geo"]), ({"source": ["aaj", "dawn"], "area": "D1"}, "aaj", [])])
def test_an_entry_holds_only_articles_that_pass_the_filters(client, entry, params, leader, others):
    got = get(client, "articles", **params)
    [item] = [i for i in got["items"] if i["id"] in entry.values()]
    assert item["id"] == entry[leader] and [a["source"] for a in item["also"]] == others
    assert got["total"] - got["entries"] == len(others) and got["total"] == get(client, "counts", **params)["total"]["articles"]


def test_an_entry_does_not_hide_a_new_article(client, entry):
    mark = get(client, "articles")["mark"]
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        cur.execute("update articles set entry = null where id = %s", (entry["aaj"],))
        late = add_article(cur, 9, "2026-12-28", source="aaj")
        cur.execute("update articles set entry = (select entry from articles where id = %s) where id = %s", (entry["geo"], late))
        try:
            got = get(client, "articles", new_since=mark)
            assert (got["total"], got["entries"], [i["id"] for i in got["items"]]) == (1, 1, [late])
        finally:
            cur.execute("delete from articles where id = %s", (late,))


@pytest.fixture
def versions(client, entry):
    """Dawn's report came twice before, and Aaj's once."""
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        ids = [add_article(cur, f"{source}-{hour}", "2026-12-28", source=source, title="same", hour=hour) for source, hour in (("dawn", 7), ("dawn", 5), ("aaj", 0))]
        cur.execute("update articles set entry = %s where id = any(%s)", (min(entry.values()), ids))
    return ids  # they go with the entry


def test_a_source_is_named_once_with_its_earlier_versions(client, entry, versions):
    got = get(client, "articles")
    assert (got["total"], got["entries"]) == (len(ARTICLES) + 6, len(ARTICLES) + 1)  # each is still an Article
    [item] = [i for i in got["items"] if i["id"] == entry["dawn"]]
    assert [a["id"] for a in item["earlier"]] == versions[:2]
    assert [(a["source"], [v["id"] for v in a["earlier"]]) for a in item["also"]] == [("aaj", versions[2:]), ("geo", [])]
    assert {"url", "published_at", "time_known", "day", "title"} < set(item["earlier"][0]) and not {"entry", "text_sha1"} & (set(item["earlier"][0]) | set(item))
    assert [a["changed"] for a in item["earlier"]] == [False, False]
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("update articles set text_sha1 = 'before' where id = %s", (versions[1],))
    [item] = [i for i in get(client, "articles")["items"] if i["id"] == entry["dawn"]]
    assert [a["changed"] for a in item["earlier"]] == [False, True]


@pytest.mark.parametrize("now, then, days, hours, says", [
    (1000, 900, 0, True, (True, True)), (700, 1000, 0, True, (False, True)),  # the printed paper's short one says nothing new
    (1000, 900, 0, False, (False, False)), (1000, 900, 1, False, (True, True)),  # without an hour, only the day tells
])
def test_what_is_said_of_a_version(now, then, days, hours, says):
    from app.main import reprint  # which connects to the database of this test
    newer = {"day": date(2026, 12, 28), "time_known": True, "title": "T", "text_sha1": "b", "text_length": now}
    older = newer | {"day": date(2026, 12, 28 - days), "time_known": hours, "text_sha1": "a", "text_length": then}
    got = reprint(newer, older)
    assert (got["changed"], got["order_known"]) == says


def test_an_update_that_comes_while_one_reads_on_takes_no_report_away(client, entry):
    """Wherever it belongs, it waits for the next look at the list, and the older version is there once."""
    def rest(cursor):
        page = get(client, "articles", cursor=cursor)
        return [[v["id"] for v in (i, *i["earlier"])] for i in page["items"] if i["source"] == "geo" and i["title"] == "same"]

    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        def add(hour, day="2026-12-28"):
            made = add_article(cur, f"geo-{day}-{hour}", day, source="geo", title="same", hour=hour)
            cur.execute("update articles set entry = %s where id = %s", (first or made, made))
            return made
        first = None
        cur.execute("delete from articles where id = any(%s)", (list(entry.values()),))
        first = add(3, "2026-12-20")
        cursor = get(client, "articles", limit=1)["next"]
        add(23)
        assert rest(cursor) == [[first]]
        add(4, "2026-12-20")
        assert rest(cursor) == [[first]]
        day, published, article, _ = base64.urlsafe_b64decode(cursor).decode().split("|")
        old = base64.urlsafe_b64encode("|".join((day, published, article)).encode()).decode()
        assert get(client, "articles", cursor=old)["items"]  # of a page that was opened before
        cur.execute("delete from articles where title = 'same'")


def test_an_update_is_not_new_to_a_reader_who_saw_the_report(client, entry):
    """Nor is a first version that comes late. Another Source's copy is new, also when the update is newer than it."""
    def new():
        got = get(client, "articles", new_since=mark)
        return got["total"], got["entries"], [i["id"] for i in got["items"]]

    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        def add(source, hour, of=entry["geo"]):
            made = add_article(cur, f"{source}-{hour}", "2026-12-28", source=source, title="same", hour=hour)
            cur.execute("update articles set entry = coalesce((select entry from articles where id = %s), %s) where id = %s", (of, made, made))
            return made
        cur.execute("delete from articles where id = %s", (entry["aaj"],))
        mark = get(client, "articles")["mark"]
        add("dawn", 11), add("dawn", 2)
        assert new() == (0, 0, [])
        copy = add("aaj", 6)
        assert new() == (1, 1, [copy])
        first = add("geo", 3, None)
        assert new() == (2, 2, [copy, first])
        update = add("geo", 4, first)  # both came since: one report
        assert new() == (2, 2, [copy, update])


@pytest.mark.parametrize("limit", [1, 2, 3, 200])
def test_paging_with_entries_visits_every_article_once(client, versions, limit):
    seen, items, cursor = [], 0, None
    while True:
        page = get(client, "articles", limit=limit, **({"cursor": cursor} if cursor else {}))
        items += len(page["items"])
        seen += [v["id"] for i in page["items"] for a in (i, *i["also"]) for v in (a, *a["earlier"])]
        if not (cursor := page["next"]):
            break
    assert len(seen) == len(set(seen)) == page["total"] and items == page["entries"]


@pytest.fixture
def sindhi(client):
    """Two Articles in a language no model places. They have no result and never get one."""
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        cur.execute("insert into sources (id, name, lang) values ('awaz', 'Awaz', 'sd')")
        cur.execute("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1, text_offset,"
                    " text_length) select 'https://x.test/sd-' || n, 'awaz', 'sd', 'S', '2026-12-28T06:00:00Z', '2026-12-28', 'poll',"
                    " now(), '', 0, 0 from generate_series(1, 2) n")
        yield
        cur.execute("delete from articles where source = 'awaz'; delete from sources where id = 'awaz'")


def test_an_article_we_do_not_place_is_listed_and_never_counted(client, sindhi):
    listed, count = get(client, "articles", **LEFT_OUT), get(client, "counts", **LEFT_OUT)
    alone = get(client, "articles", lang="sd")
    assert [(i["place"], i["event"], i["also"]) for i in alone["items"]] == [(None, None, [])] * 2
    assert listed["total"] == count["total"]["articles"] + 2 and count["not_placed"] == 2
    assert get(client, "counts", lang="sd")["total"] == {"reports": 0, "articles": 0, "no_event": 0}
    for params in ({"area": "P"}, {"event": "crime"}, {"lang": "ur"}, {"source": "geo"}, {"to": "2026-12-27"}):
        count = get(client, "counts", **params)
        assert get(client, "articles", **params)["total"] == count["total"]["articles"] and count["not_placed"] == 0


def test_an_article_we_do_not_place_is_neither_waiting_nor_new_twice(client, sindhi):
    meta, mark = get(client, "meta"), get(client, "articles")["mark"]
    assert meta["articles"]["waiting"] == 0 and {"id": "sd", "placed": False, "surest": False, "looser": [], "tested": False, "searched": False, "translated": None} in meta["languages"]
    assert get(client, "articles", new_since=mark)["total"] == 0


@pytest.fixture
def surest(client):
    """Articles in a language that shows only its surest: one placed, one whose text names no place, one without a result
    yet, and one that couldn't be read."""
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        cur.execute("insert into sources (id, name, lang) values ('awaz', 'Awaz', 'sd'); insert into meta values "
                    "('placed_languages', '[\"en\", \"ur\"]'), ('surest_languages', '[\"sd\"]')")
        cur.execute("update meta set value = value || '{\"sd\": \"r\"}' where key = 'runs'")
        ids = {}
        for title in ("placed", "unsure", "waiting", "failed"):
            cur.execute("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1, text_offset, text_length)"
                        " values (%s, 'awaz', 'sd', %s, '2026-12-28T06:00:00Z', '2026-12-28', 'poll', now(), '', 0, 0) returning id", (f"https://x.test/sd-{title}", title))
            ids[title] = cur.fetchone()[0]
        add_result(cur, ids["placed"])
        add_result(cur, ids["unsure"], None, main="UNPLACED")
        cur.execute("insert into failures (article_id, run_id, text_offset, error) values (%s, 'r', 0, 'x')", (ids["failed"],))
        yield cur, ids
        cur.execute("delete from articles where source = 'awaz'; delete from sources where id = 'awaz'; update meta set value = value - 'sd' where key = 'runs';"
                    " delete from meta where key in ('placed_languages', 'surest_languages')")


@pytest.mark.parametrize("params", [{}, LEFT_OUT, {"lang": "sd"}, {"source": "awaz"}, {"lang": "sd", "to": "2026-12-27"}, {"lang": "sd", "area": "P"},
                                    {"lang": "sd", "event": "crime"}, {"within": ["X1"]}, {"lang": "ur"}])
def test_every_article_of_a_language_that_shows_its_surest_is_counted_or_only_listed(client, surest, params):
    count, listed, rows = get(client, "counts", **params), get(client, "articles", limit=200, **params), read_csv(client, **params)
    assert listed["total"] == len(rows) == count["total"]["articles"] + count["not_placed"]
    assert sum(1 for r in rows if not r["place_id"]) == count["not_placed"]


def test_a_language_is_tested_when_all_its_districts_are(client):
    district = '{"en": {"which": "all", "cutoff": 0.8, "tested": true}, "ur": {"which": "all", "cutoff": 0.8, "tested": %s}}'
    tested = lambda: {x["id"] for x in get(client, "meta")["languages"] if x["tested"]}
    with psycopg.connect(URL, autocommit=True) as cur:
        try:
            cur.execute("update areas set shown = %s where level = 3", (district % "false",))
            assert tested() == {"en"}
            cur.execute("update areas set shown = %s where id = 'X1'", (district % "true",))
            assert tested() == {"en"}  # one Urdu district isn't enough
        finally:
            cur.execute("update areas set shown = null")
    assert tested() == set()


def test_meta_says_what_a_looser_rule_adds_in_a_language(client, surest):
    added = lambda: {x["id"]: x["looser"] for x in get(client, "meta")["languages"]}
    with psycopg.connect(URL, autocommit=True) as cur:
        try:
            for on in ([], ["area"], ["area", "country"]):
                cur.execute("update areas set shown = %s where level = 3", (json.dumps({"sd": {"which": "surest", "cutoff": 0.8, "tested": False, "looser": on}}),))
                assert added()["sd"] == on and added()["ur"] == []
        finally:
            cur.execute("update areas set shown = null")
    assert added()["sd"] == []


def test_a_language_that_shows_its_surest(client, surest):
    count, listed, meta = get(client, "counts", lang="sd"), get(client, "articles", lang="sd"), get(client, "meta")
    assert count["total"] == {"reports": 1, "articles": 1, "no_event": 0} and count["not_placed"] == 3
    assert {i["title"]: (i["place"] and i["place"]["id"], i["event"]) for i in listed["items"]} == {
        "placed": ("X1", "crime"), "unsure": (None, None), "waiting": (None, None), "failed": (None, None)}
    assert {"id": "sd", "placed": True, "surest": True, "looser": [], "tested": False, "searched": False, "translated": None} in meta["languages"]
    assert {"id": "ur", "placed": True, "surest": False, "looser": [], "tested": False, "searched": True, "translated": None} in meta["languages"]
    assert meta["articles"]["waiting"] == 1 and meta["articles"]["failed"] == 1


def test_an_article_that_gets_its_place_later_is_new_only_where_it_was_not_listed(client, surest):
    cur, ids = surest
    everywhere, there = get(client, "articles")["mark"], get(client, "articles", area="X1")["mark"]
    add_result(cur, ids["waiting"])
    assert get(client, "articles", new_since=everywhere)["total"] == 0
    assert [i["title"] for i in get(client, "articles", new_since=there, area="X1")["items"]] == ["waiting"]


@pytest.fixture
def punjabi(client):
    """Headlines of Articles 0, 2 and 7 in a language without a Source. The headline of 2 has changed since."""
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        cur.execute("insert into translations select id, 'pnb', 'ترجمہ ' || title, md5(case url when 'https://x.test/2' then 'Old' else title end)"
                    " from articles where url = any(%s)", ([f"https://x.test/{n}" for n in (0, 2, 7)],))
        cur.execute("insert into meta values ('translated', '{\"pnb\": {\"from\": \"2026-12-27\", \"to\": \"2026-12-28\", \"articles\": 2}}')")
        yield
        cur.execute("truncate translations; delete from meta where key = 'translated'")


def test_translated_headlines_stand_in_for_a_language_without_a_source(client, punjabi):
    [language] = [x for x in get(client, "meta")["languages"] if x["id"] == "pnb"]
    assert language["placed"] and language["translated"]["articles"] == 2
    items = get(client, "articles", lang="pnb")["items"]
    assert [(i["url"][-1], i["lang"], i["title"], i["translated"]) for i in items] == [
        ("7", "ur", "T7", {"lang": "pnb", "title": "ترجمہ T7"}), ("0", "en", "T0", {"lang": "pnb", "title": "ترجمہ T0"})]
    count = get(client, "counts", lang="pnb")  # each where and as what its own result says
    assert count["total"] == {"reports": 2, "articles": 2, "no_event": 0} and count["not_placed"] == 0
    assert get(client, "articles", lang="pnb", area="X1")["total"] == 1
    assert [r["translated_headline"] for r in read_csv(client, lang="pnb")] == ["ترجمہ T7", "ترجمہ T0"]


def test_other_languages_show_the_publishers_own_headline(client, punjabi):
    for params in ({}, {"lang": "en"}, {"lang": "ur"}):
        assert {i["translated"] for i in get(client, "articles", **params)["items"]} == {None}
    assert {r["translated_headline"] for r in read_csv(client)} == {""}


def test_an_areas_names_come_in_every_language_that_has_one(client):
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("update areas set names = '{\"ur\": \"قصور\", \"sd\": \"قصور\"}' where id = 'X2'")
        names = {a["id"]: a["names"] for a in get(client, "meta")["areas"]}
        assert names["X2"] == {"ur": "قصور", "sd": "قصور"} and names["X1"] == {}
        assert get(client, "articles", area="X2")["items"][0]["place"]["names"] == names["X2"]
        c.execute("update areas set names = '{}' where id = 'X2'")


def test_a_view_of_the_map_limits_the_list_to_the_areas_in_it(client):
    def urls(**params):
        return {int(i["url"].rsplit("/", 1)[1]) for i in get(client, "articles", **params)["items"]}
    assert urls(within=["X1", "X3"]) == {0, 1, 2, 3, 7, 9} and urls(within=["D1"]) == {0, 1, 2, 3, 4, 5}
    assert urls(within=["P"]) == urls(area="P") and urls(within=["P", "X1"]) == urls(area="P")  # one inside the other
    assert urls(within=["X1", "X3"], area="D2") == {7, 9} and urls(within=["X1"], area="UNPLACED") == set()
    assert get(client, "counts", within=["X1", "X3"])["total"] == {"reports": 4, "articles": 6, "no_event": 1}


def test_an_area_is_also_mentioned_where_it_is_not_counted(client):
    with psycopg.connect(URL, autocommit=True) as c:
        def name(place, *which):  # the numbers are those of ARTICLES
            for i in which:
                c.execute("insert into mentions select id, %s, 0, 1 from articles where url = %s", (place, f"https://x.test/{i}"))
        name("X1", 0, 4), name("T", 7), name("D1", 8), name("S", 7)
    def urls(**params):
        return {int(i["url"].rsplit("/", 1)[1]) for i in get(client, "articles", **params)["items"]}
    assert urls(mentioned="X1") == {4, 7}  # 0 is counted there, and 7 names a tehsil in it
    assert urls(mentioned="D1") == {7, 8} and urls(mentioned="P") == {8}  # 4 is counted inside D1, 7 inside P
    assert urls(mentioned="X1", source="geo") == {4} and urls(mentioned="X2") == set()
    assert get(client, "counts", mentioned="D1")["total"]["articles"] == 2


VIEWS = [{}, LEFT_OUT, {"event": "crime"}, {"events_only": "true"}, {"events_only": "true", "area": "D2"}, {"lang": "ur"}, {"area": "P"}, {"area": "OUTSIDE_PAKISTAN"},
         {"source": ["geo", "dawn"], "from": "2026-12-28"}, {"within": ["X1", "D2"]}, {"to": "2026-12-27", "area": "D1"}]


@pytest.mark.parametrize("params", VIEWS)
def test_days_add_up_to_the_total(client, params):
    days = get(client, "timeline", **params)["days"]
    assert {key: sum(d[key] for d in days) for key in TALLY} == tally(get(client, "counts", **params)["total"])


def test_every_day_is_there_even_an_empty_one(client):
    def days(**params):
        return [(d["day"][-2:], d["reports"], d["articles"], d["no_event"]) for d in get(client, "timeline", **params)["days"]]
    assert days(source="aaj") == [("27", 0, 0, 0), ("28", 2, 3, 1)]
    assert days(source="aaj", **{"from": "2026-12-28", "to": "2027-01-05"}) == [("28", 2, 3, 1)]
    assert days(**{"to": "2026-12-20"}) == []


def read_csv(client, **params):
    r = client.get("/api/articles.csv", params=params)
    assert r.status_code == 200 and r.headers["content-type"] == "text/csv; charset=utf-8"
    assert r.content.startswith(b"\xef\xbb\xbf")  # or Excel misreads Urdu
    return list(csv.DictReader(io.StringIO(r.content.decode("utf-8-sig"), newline="")))


@pytest.mark.parametrize("params", VIEWS)
def test_the_file_agrees_with_the_list_and_the_map(client, params, monkeypatch):
    monkeypatch.setattr(export, "AT_ONCE", 4)
    rows = read_csv(client, **params)
    listed = get(client, "articles", limit=200, **params)
    assert [r["link"] for r in rows] == [i["url"] for i in listed["items"]] and len(rows) == listed["total"]
    reports = {(r["source"], r["place_id"], r["event_type"], r["date"]) for r in rows if r["event_type"] != "No event"}
    assert len(reports) == get(client, "counts", **params)["total"]["reports"]


@pytest.mark.parametrize("params, name", [
    ({}, "pakistan-2026-12-15-to-TODAY-all-languages"),
    ({"area": "X1", "from": "2026-12-27", "to": "2026-12-28", "lang": "en"}, "lahore-district-2026-12-27-to-2026-12-28-en"),
    ({"area": "D1", "event": "crime", "to": "2026-12-28"}, "lahore-division-crime-2026-12-15-to-2026-12-28-all-languages"),
    ({"area": "P", "source": "geo", "from": "2020-01-01", "to": "2026-12-28"}, "punjab-filtered-2026-12-15-to-2026-12-28-all-languages"),
    ({"area": "UNPLACED", "event": ["crime", "health"], "to": "2026-12-28"}, "unplaced-filtered-2026-12-15-to-2026-12-28-all-languages"),
    ({"within": ["X1", "X2"], "to": "2026-12-28"}, "pakistan-map-view-2026-12-15-to-2026-12-28-all-languages"),
    ({"area": "P", "within": ["X1", "X2"], "to": "2026-12-28"}, "punjab-map-view-2026-12-15-to-2026-12-28-all-languages"),
    ({"mentioned": "S", "to": "2026-12-28"}, "mentions-sindh-2026-12-15-to-2026-12-28-all-languages"),
    ({"q": "invented word", "event": "none", "to": "2026-12-28"}, "pakistan-filtered-2026-12-15-to-2026-12-28-all-languages"),
    ({"subject": "power_gas", "to": "2026-12-28"}, "pakistan-power-gas-2026-12-15-to-2026-12-28-all-languages"),
    ({"from": "2099-01-01"}, "pakistan-2099-01-01-to-2099-01-01-all-languages"),
])
def test_the_name_of_the_file_says_what_is_inside(client, params, name):
    said = client.get("/api/articles.csv", params=params).headers["content-disposition"]
    today = str(datetime.now(export.PAKISTAN).date())
    assert said == f'attachment; filename="naaas-articles-{name.replace("TODAY", today)}.csv"'


def test_the_file_names_every_level_of_a_place(client):
    [row] = [r for r in read_csv(client, area="X2")]
    assert [row[k] for k in ("place", "province", "division", "district")] == ["Kasur", "Punjab", "Lahore", "Kasur"]
    [row] = [r for r in read_csv(client, area="UNPLACED")]
    assert [row[k] for k in ("place", "province", "division", "district")] == ["Unplaced", "", "", ""]
    assert row["date"] == "2026-12-28" and row["pakistan_time"] == "10:00"


def test_a_headline_cannot_run_as_a_formula(client, sindhi):
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("update articles set title = '=HYPERLINK(\"x\"), \"ڪراچي\"', time_known = false where source = 'awaz'")
    for row in read_csv(client, source="awaz"):
        assert row["headline"] == '\'=HYPERLINK("x"), "ڪراچي"' and row["pakistan_time"] == ""
        assert row["event_type"] == row["place"] == row["place_id"] == ""  # only listed: not the same as "No event"


def test_paging_visits_every_article_once(client):
    seen, cursor = [], None
    while True:
        page = get(client, "articles", limit=3, **({"cursor": cursor} if cursor else {}))
        seen += [a["id"] for a in page["items"]]
        cursor = page["next"]
        if not cursor:
            break
    assert len(seen) == len(set(seen)) == len(ARTICLES)


@pytest.mark.parametrize("query", ["area=nope", "mentioned=nope", "mentioned=UNPLACED", "within=P&within=nope", "within=UNPLACED", "event=nope", "source=nope", "lang=fr", "from=yesterday", "limit=0",
                                   "cursor=zz", "cursor=" + base64.urlsafe_b64encode(b"notaday|2026-12-28T00:00:00|1").decode(), "from=2026-12-28&to=2026-12-27", "area=T",
                                   "new_since=zz", "new_since=" + base64.urlsafe_b64encode(b"2026-12-28||").decode(), "new_since=" + base64.urlsafe_b64encode(b"2026-12-28||5").decode(),
                                   "new_since=" + base64.urlsafe_b64encode(b"2026-12-28|1|99999999999999999999").decode(), "exclude_outside_pakistan=maybe"])
def test_unknown_values_are_refused(client, query):
    path = "articles" if query.startswith(("limit", "cursor", "new_since")) else "counts"
    assert client.get(f"/api/{path}?{query}").status_code == 422


def test_meta_reports_the_days_the_collector_was_off(client):
    assert get(client, "meta")["gaps"] == [{"from": "2026-12-18", "to": "2026-12-19"}, {"from": "2026-12-21", "to": "2026-12-21"}]


def test_meta_counts_nothing_from_before_the_first_day_shown(client):
    before = get(client, "meta")
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        hidden = add_article(cur, "hidden", "2026-12-14", processed=False)
        try:
            cur.execute("insert into failures (article_id, run_id, text_offset, error) values (%s, 'r', 0, 'x')", (hidden,))
            cur.execute("insert into collection_days values ('2026-12-14', 0, 24)")
            assert get(client, "meta") == before
            cur.execute("update articles set day = '2026-12-15' where id = %s", (hidden,))
            assert get(client, "meta")["articles"] == {**before["articles"], "failed": before["articles"]["failed"] + 1}
        finally:
            cur.execute("delete from articles where id = %s", (hidden,))
            cur.execute("delete from collection_days where day = '2026-12-14'")


def test_meta_reports_the_days_missing_from_each_source(client):
    missing = {s["id"]: s["missing"] for s in get(client, "meta")["sources"]}  # nothing from before the first day shown
    assert missing == {"aaj": [], "dawn": [], "geo": [{"from": "2026-12-18", "to": "2026-12-19"}, {"from": "2026-12-21", "to": "2026-12-21"}]}


def test_a_source_joins_on_the_day_the_worker_worked_out_not_with_its_oldest_article(client):
    assert {s["id"]: s["first_day"] for s in get(client, "meta")["sources"]} == {"aaj": "2026-12-20", "dawn": None, "geo": None}


def test_a_dropped_database_connection_is_replaced(client):
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("select pg_terminate_backend(pid) from pg_stat_activity"
                  " where pid <> pg_backend_pid() and datname = current_database()")
    assert [client.get("/api/meta").status_code for _ in range(5)] == [200] * 5


def test_an_unprepared_database_answers_503(client):
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("alter table meta rename to meta_away")
        try:
            assert client.get("/api/meta").status_code == 503
        finally:
            c.execute("alter table meta_away rename to meta")


def test_a_cancelled_download_is_over_before_its_connection_is_used_again(client, monkeypatch):
    """Left for Python to clean up later, it acts on a connection that another request has by then, and can stop both."""
    files, whole = [], export.articles

    def kept(*args):
        files.append(whole(*args))
        return files[0]

    async def download():
        gone = anyio.Event()
        asked = iter([{"type": "http.request", "body": b"", "more_body": False}])

        async def receive():
            if (message := next(asked, None)) is None:
                await gone.wait()
                return {"type": "http.disconnect"}
            return message

        async def send(message):
            if message["type"] == "http.response.body":
                gone.set()
                await anyio.sleep_forever()

        with anyio.fail_after(10):
            await client.app({"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1", "method": "GET",
                              "scheme": "http", "path": "/api/articles.csv", "raw_path": b"/api/articles.csv", "root_path": "",
                              "query_string": b"", "headers": [], "client": None, "server": None}, receive, send)

    monkeypatch.setattr(export, "articles", kept)
    anyio.run(download)
    assert [inspect.getgeneratorstate(f) for f in files] == ["GEN_CLOSED"]


def at_once(client, ask):
    """What `ask` returns, given a client for many requests at the same time, as a server gets them."""
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(client.app), base_url="http://api") as http:
            return await ask(http)
    return asyncio.run(run())


def test_sixty_requests_at_once_are_all_answered(client, monkeypatch):
    """More than there are connections and threads. Nobody may wait for a connection in a thread that its owner needs to go on."""
    from app import main
    counts = main.counts

    def slow(conn, *args):
        conn.execute("select pg_sleep(0.1)")
        return counts(conn, *args)

    async def crowd(http):
        return await asyncio.gather(*(http.get("/api/counts") for _ in range(60)))

    monkeypatch.setattr(main, "counts", slow)
    start = time.monotonic()
    assert [r.status_code for r in at_once(client, crowd)] == [200] * 60
    assert time.monotonic() - start < 10


def test_downloads_leave_connections_to_the_page(client, monkeypatch):
    begun, go_on = [], threading.Event()

    def file(*_):
        begun.append(1)
        yield b"one "
        go_on.wait(20)
        yield b"two"

    async def crowd(http):
        files = [asyncio.create_task(http.get("/api/articles.csv")) for _ in range(8)]
        await asyncio.sleep(0.5)
        page = asyncio.create_task(http.get("/api/counts"))
        answered, _ = await asyncio.wait({page}, timeout=5)
        beside = len(begun), len(answered)
        go_on.set()
        return beside, [r.text for r in await asyncio.gather(*files)], (await page).status_code

    monkeypatch.setattr(export, "articles", file)
    assert at_once(client, crowd) == ((2, 1), ["one two"] * 8, 200)


def test_a_slow_question_is_stopped_before_nginx_gives_up_on_it(client):
    with client.app.state.pool.connection() as conn:
        assert conn.execute("select setting::int as ms from pg_settings where name = 'statement_timeout'").fetchone()["ms"] < 30_000


# source, day, tehsil, Event type, run: Articles that also have a tehsil. All are at its district when tehsils are off.
TEHSILS = [("geo", "2026-12-27", "T", "crime", "r"),    # with Articles 0 and 1: the same report, but these name no tehsil
           ("dawn", "2026-12-28", "T", "crime", "r"), ("dawn", "2026-12-28", "T2", "crime", "r"),  # a report over two
           ("dawn", "2026-12-28", "T2", None, "r"), ("geo", "2026-12-28", "ONLY", "health", "r"),
           ("aaj", "2026-12-28", "M1", "health", "r"), ("geo", "2026-12-28", "M2", "health", "old")]
DISTRICT = {"T": "X1", "T2": "X1", "ONLY": "X2", "M1": "X3", "M2": "X3"}


@pytest.fixture
def tehsils(client):
    """Tehsils are on for English news in Punjab, and off for Urdu news."""
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        cur.execute("insert into runs (id, config) values ('old', '{}')")
        for n, (source, day, tehsil, event, run) in enumerate(TEHSILS):
            cur.execute("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1,"
                        " text_offset, text_length) values (%s, %s, %s, 'tehsil', %s, %s, 'poll', now(), '', 0, 0) returning id",
                        (f"https://x.test/{100 + n}", source, "ur" if source == "aaj" else "en", f"{day}T07:00:00Z", day))
            add_result(cur, cur.fetchone()[0], DISTRICT[tehsil], event, main=tehsil, run=run, held=run == "old")
        off = get(client, "counts")
        cur.execute("""update areas set shown = '{"en": {"which": "surest", "cutoff": 0.8, "tested": false}}' where id in ('T', 'T2', 'M1', 'M2')""")  # as the worker sets it
        cur.execute("update extractions set shown_id = main_id where not held and article_id in (select id from articles where title = 'tehsil' and lang = 'en')"
                    " and main_id <> 'ONLY'")  # what the worker's rule would store: a district's only tehsil stays at the district
        yield off
        cur.execute("update areas set shown = null; delete from articles where title = 'tehsil'; delete from runs where id = 'old'")


TEHSIL_VIEWS = [{}, {"exclude_outside_pakistan": "true"}, {"event": "crime"}, {"lang": "ur"}, {"lang": "en"}, {"area": "P"}, {"area": "X1"}, {"area": "T"}, {"area": "T2"},
                {"area": "X2"}, {"area": "X3"}, {"within": ["T"]}, {"within": ["T", "X2"]}, {"within": ["T", "T2"]}, {"mentioned": "T"},
                {"source": ["geo", "dawn"], "from": "2026-12-28"}, {"to": "2026-12-27", "area": "D1"}]


@pytest.mark.parametrize("params", TEHSIL_VIEWS)
def test_the_rules_hold_with_tehsils(client, tehsils, params):
    c, listed, rows = get(client, "counts", **params), get(client, "articles", limit=200, **params), read_csv(client, **params)
    for key in TALLY:
        if "within" not in params and "mentioned" not in params:
            assert sum(x[key] for x in c["parts"] + c["specials"]) + c["not_specified"][key] == c["total"][key], key
        assert sum(x[key] for x in c["by_source"]) == c["total"][key], key
    assert sum(x["reports"] for x in c["by_event"]) == c["total"]["reports"]
    assert listed["total"] == c["total"]["articles"] == len(rows)
    reports = {(r["source"], r["place_id"], r["event_type"], r["date"]) for r in rows if r["event_type"] != "No event"}
    assert len(reports) == c["total"]["reports"]
    days = get(client, "timeline", **params)["days"]
    assert {key: sum(d[key] for d in days) for key in TALLY} == tally(c["total"])
    for part in c["parts"]:
        alone = get(client, "counts", **{**params, "area": part["id"]})
        assert alone["total"] == tally(part)
        if alone["parts"]:
            assert alone["not_specified"]["reports"] == part["not_specified"]


@pytest.mark.parametrize("params", [{}, {"event": "crime"}, {"lang": "ur"}, {"lang": "en"}])
def test_every_level_accounts_for_every_report_with_tehsils(client, tehsils, params):
    c, areas = get(client, "counts", **params), get(client, "meta")["areas"]
    level, whole = {a["id"]: a["level"] for a in areas}, {a["parent"] for a in areas}
    for shown in (1, 2, 3, 4):  # an area without parts stands for itself further down
        drawn = sum(a["reports"] for a in c["areas"] if level[a["id"]] == shown or level[a["id"]] < shown and a["id"] not in whole)
        above = sum(a["not_specified"] for a in c["areas"] if level[a["id"]] < shown)
        assert drawn + above + sum(s["reports"] for s in c["specials"]) == c["total"]["reports"], shown


def test_what_tehsils_change(client, tehsils):
    on = get(client, "counts")
    print("off", tehsils["total"], "on", on["total"])
    names = {a["id"] for a in get(client, "meta")["areas"]}
    assert {"T", "T2", "M1", "M2"} <= names and "ONLY" not in names
    areas = {a["id"]: a for a in on["areas"]}
    assert "M1" not in areas and "M2" not in areas  # Urdu is off; the other Article is held at its district
    assert {a["id"]: a["shown"] for a in get(client, "meta")["areas"] if "shown" in a} == dict.fromkeys(("T", "T2", "M1", "M2"), {"en": ["surest", False]})
    assert on["total"]["articles"] == tehsils["total"]["articles"] and on["total"]["no_event"] == tehsils["total"]["no_event"]
    assert (areas["T"]["reports"], areas["T2"]["reports"]) == (2, 1)


def test_a_tehsil_takes_its_articles_along_to_another_district_and_back(client, tehsils):
    """T has 2 Source-reports in 2 Articles. It moves from Lahore (X1) to Multan (X3), which is in another division."""
    def everything():
        def rows(**params):
            return sorted((r["link"], r["district"], r["division"], r["tehsil"]) for r in read_csv(client, **params))
        areas = {a["id"]: a for a in get(client, "counts")["areas"]}
        seen = {}
        for area in ("P", "D1", "D2", "X1", "X3", "T"):
            total = get(client, "counts", area=area)["total"]
            assert total == tally(areas[area]) and total["articles"] == get(client, "articles", area=area)["total"] == len(rows(area=area))
            assert total["articles"] == get(client, "articles", within=[area])["total"] == sum(d["articles"] for d in get(client, "timeline", area=area)["days"])
            seen[area] = total["reports"], total["articles"]
        [news] = [e for e in get(client, "new", place="X3")["places"][0]["events"] if e["event"] == "crime"] or [None]
        return {"at": seen, "parts": {a: {p["id"] for p in get(client, "counts", area=a)["parts"]} for a in ("X1", "X3")}, "new crime in X3": news and news["articles"],
                "file": {r[1:] for r in rows(area="T")}, "parent": {a["id"]: a["parent"] for a in get(client, "meta")["areas"]}["T"],
                "mentioned": {a: {i["title"] for i in get(client, "articles", mentioned=a)["items"]} for a in ("X1", "X3")}}

    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("insert into mentions select id, 'T', 1, 1 from articles where title = 'T6'")  # which is about Punjab
    before = everything()
    assert before["parts"] == {"X1": {"T", "T2"}, "X3": {"M1", "M2"}} and before["file"] == {("Lahore", "Lahore", "A tehsil")}
    with psycopg.connect(URL, autocommit=True) as c:
        try:
            c.execute("update areas set parent = 'X3' where id = 'T'")
            after = everything()
        finally:
            c.execute("update areas set parent = 'X1' where id = 'T'")
        back = everything()
        c.execute("delete from mentions where article_id = (select id from articles where title = 'T6')")
    assert back == before
    assert after["parts"] == {"X1": {"T2"}, "X3": {"M1", "M2", "T"}} and after["file"] == {("Multan", "Multan", "A tehsil")} and after["parent"] == "X3"
    change = {a: tuple(x - y for x, y in zip(after["at"][a], before["at"][a])) for a in before["at"]}
    assert change == {"P": (0, 0), "D1": (-2, -2), "X1": (-2, -2), "D2": (2, 2), "X3": (2, 2), "T": (0, 0)}
    assert before["new crime in X3"] is None and after["new crime in X3"] == 2
    assert before["mentioned"]["X1"] - after["mentioned"]["X1"] >= {"T6"} and after["mentioned"]["X3"] - before["mentioned"]["X3"] == {"T6"}


def test_an_area_that_left_the_map_is_gone_but_for_where_it_leads(client, tehsils):
    listed = lambda meta: {a["id"] for a in meta["areas"]}
    meta = get(client, "meta")
    assert "T2" in listed(meta) and meta["retired"] == {} and meta["not_shown"] == {"ONLY": "X2"} and meta["pending"] == []
    with psycopg.connect(URL, autocommit=True) as c:
        try:
            c.execute("update areas set leads_to = 'T', shown = null where id = 'T2'")
            c.execute("update extractions set shown_id = 'T' where shown_id = 'T2'")  # as the worker does with it
            meta, counts = get(client, "meta"), get(client, "counts", area="X1")
            assert meta["retired"] == {"T2": "T"} and "T2" not in listed(meta) | set(meta["not_shown"])
            assert [p["id"] for p in counts["parts"]] == ["T"] and client.get("/api/counts", params={"area": "T2"}).status_code == 422
        finally:
            c.execute("update areas set leads_to = null, shown = (select shown from areas where id = 'T') where id = 'T2'")


def test_pending_areas_and_the_day_of_our_corrections_are_passed_on(client):
    area = {"id": "PENDING:NEW", "level": 3, "name": "New", "names": {}, "also": [], "leads_to": "X1", "named_on": "2026-04-15", "source": "https://x.test"}
    before = get(client, "counts")
    with psycopg.connect(URL, autocommit=True) as c:
        old = c.execute("select value from meta where key = 'boundary_version'").fetchone()[0]
        try:
            c.execute("insert into meta values ('pending', %s)", (json.dumps([area]),))
            c.execute("update meta set value = %s where key = 'boundary_version'", (json.dumps({"name": "Map", "valid_on": "2024-09-11", "corrected": "2026-12-29"}),))
            meta = get(client, "meta")
            assert meta["pending"] == [area] and "PENDING:NEW" not in {a["id"] for a in meta["areas"]} and get(client, "counts") == before
            assert "Map 2024-09-11, corrected 2026-12-29" in client.get("/api/articles.csv").text
            assert client.get("/api/counts", params={"area": "PENDING:NEW"}).status_code == 422
        finally:
            c.execute("delete from meta where key = 'pending'")
            c.execute("update meta set value = %s where key = 'boundary_version'", (json.dumps(old),))


def test_an_article_we_are_not_sure_of_in_an_untested_language_is_only_listed(client):
    before = get(client, "counts")
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        cur.execute("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1, text_offset, text_length)"
                    " values ('https://x.test/unsure', 'aaj', 'ur', 'unsure', '2026-12-28T07:00:00Z', '2026-12-28', 'poll', now(), '', 0, 0) returning id")
        add_result(cur, cur.fetchone()[0], None, main="X1")
        try:
            after, listed = get(client, "counts"), get(client, "articles", limit=200)
            assert (after["total"], after["parts"], after["specials"]) == (before["total"], before["parts"], before["specials"])
            assert after["not_placed"] == before["not_placed"] + 1 and listed["total"] == after["total"]["articles"] + after["not_placed"]
            one = next(a for a in listed["items"] if a["title"] == "unsure")
            assert one["place"] is None and one["event"] is None
            assert next(r for r in read_csv(client) if r["headline"] == "unsure")["event_type"] == ""
            assert "unsure" not in {a["title"] for a in get(client, "articles", limit=200, event="crime")["items"]}
        finally:
            cur.execute("delete from articles where title = 'unsure'")


HEADLINES = {  # what each is found by, below
    "Fog closes M-2 near Lahore": False, "Foggy night in Swat": False, "Rains of Gwadar": False,
    "M2 reopens after 14 hours": False, "Load-shedding in Karachi": False, "Loadshedding protest": False, "Load on roads, shedding light": False,
    "کوئٹہ میں ٹریفک، کراچی میں بارش": False, "لڑکے کا کارنامہ": False, "بجلی ۲۰۲۶ میں بند": False,
    "گوادر’’سیلاب‘‘ کا خطرہ": False, "تربت’آندھی": False, "Jiwani’s port": False,
    "Fog and a family": True, "Fog without a mark": None}


@pytest.fixture
def headlines(client):
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        for i, (title, held) in enumerate(HEADLINES.items()):
            cur.execute("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1, text_offset, text_length)"
                        " values (%s, 'geo', 'en', %s, '2026-12-28T08:00:00Z', '2026-12-28', 'poll', now(), '', 0, 0) returning id",
                        (f"https://x.test/headline-{i}", title))
            add_result(cur, cur.fetchone()[0], ["X1", "UNPLACED", "D1", "OUTSIDE_PAKISTAN"][i % 4], held=held)
        yield cur
        cur.execute("delete from articles where url like 'https://x.test/headline-%'")


FOUND = {
    "fog": ["Fog closes M-2 near Lahore", "Foggy night in Swat"], "FOG lahore": ["Fog closes M-2 near Lahore"],
    "M2": ["Fog closes M-2 near Lahore", "M2 reopens after 14 hours"], "m-2": ["Fog closes M-2 near Lahore", "M2 reopens after 14 hours"],
    "m 2": ["Fog closes M-2 near Lahore", "M2 reopens after 14 hours"],
    "load shedding": ["Load-shedding in Karachi", "Loadshedding protest", "Load on roads, shedding light"],
    "كراچي": ["کوئٹہ میں ٹریفک، کراچی میں بارش"], "کویٹہ": ["کوئٹہ میں ٹریفک، کراچی میں بارش"],  # an Arabic keyboard, and no hamza
    "2 m": [], "m2 1": [], "m2 14": ["M2 reopens after 14 hours"],  # a single letter or digit is a whole word
    "لڑکے": ["لڑکے کا کارنامہ"], "لڑکی": [], "2026": ["بجلی ۲۰۲۶ میں بند"], "og": [], "family": [],
    "سیلاب": ["گوادر’’سیلاب‘‘ کا خطرہ"], "آندھی": ["تربت’آندھی"], "تربت": ["تربت’آندھی"],  # a quotation mark without a space
    "jiwanis": ["Jiwani’s port"], "jiwani's": ["Jiwani’s port"], "s port": [],
}


@pytest.mark.parametrize("q", FOUND)
def test_a_search_finds_the_beginnings_of_words(client, headlines, q):
    assert sorted(i["title"] for i in get(client, "articles", q=q)["items"]) == sorted(FOUND[q])


def test_a_search_finds_no_article_of_a_sensitive_kind_or_not_yet_checked_for_it(client, headlines):
    everywhere = {"q": "fog", "event": "crime"}
    assert get(client, "counts", **everywhere)["total"]["articles"] == get(client, "articles", **everywhere)["total"] == len(read_csv(client, **everywhere)) == 2
    assert sum(d["articles"] for d in get(client, "timeline", **everywhere)["days"]) == 2
    old = base64.urlsafe_b64encode(b"2026-12-28|0|").decode()  # as if every Article had come after it
    assert get(client, "articles", q="fog", new_since=old)["total"] == 2
    headlines.execute("update articles set entry = (select id from articles where title = 'Fog closes M-2 near Lahore') where title = any(%s)", (FOUND["fog"],))
    [entry] = get(client, "articles", q="fog")["items"]
    assert sorted([entry["title"], *(a["title"] for a in entry["earlier"])]) == sorted(FOUND["fog"])


@pytest.mark.parametrize("compared", [None, "unreadable"])
def test_a_search_finds_no_article_that_was_not_compared_with_the_others(client, headlines, compared):  # it may have a marked copy
    headlines.execute("update articles set compared = %s where title = 'Foggy night in Swat'", (compared,))
    assert [i["title"] for i in get(client, "articles", q="fog")["items"]] == ["Fog closes M-2 near Lahore"]
    assert len(read_csv(client, q="fog")) == 1
    listed = get(client, "articles", limit=200)["items"]
    assert "Foggy night in Swat" in {a["title"] for i in listed for a in [i, *i["also"]]}


@pytest.mark.parametrize("entries", ["null", "id"])  # each on its own in the list, or in an entry with others: its copy can be in another
@pytest.mark.parametrize("copy", ["Fog and a family", "Fog without a mark"])
def test_a_search_finds_no_article_whose_copy_in_another_source_is_of_a_sensitive_kind(client, headlines, copy, entries):
    headlines.execute(f"update articles set copy_group = 1, entry = {entries} where title = any(%s)", (["Foggy night in Swat", copy],))
    headlines.execute("update articles set copy_group = 2 where title in ('Fog closes M-2 near Lahore', 'Rains of Gwadar')")  # copies that nobody marked
    assert [i["title"] for i in get(client, "articles", q="fog")["items"]] == ["Fog closes M-2 near Lahore"]
    assert get(client, "counts", q="fog")["total"]["articles"] + get(client, "counts", q="fog")["not_placed"] == len(read_csv(client, q="fog")) == 1
    listed = get(client, "articles", limit=200)["items"]
    assert "Foggy night in Swat" in {a["title"] for i in listed for a in [i, *i["also"]]}


def test_a_tehsil_is_not_mentioned_in_an_article_of_a_sensitive_kind(client, tehsils, headlines):
    titles = ["Load-shedding in Karachi", "Rains of Gwadar", "Fog and a family", "Fog without a mark"]  # not marked, a copy of a marked one, and two more
    headlines.execute("insert into mentions select id, 'T', 0, 1 from articles where title = any(%s)", (titles,))
    headlines.execute("update articles set copy_group = -1 where title = any(%s)", (titles[1:3],))
    mentioned = {a["title"] for i in get(client, "articles", mentioned="T")["items"] for a in [i, *i["also"]]}
    assert mentioned & set(titles) == {"Load-shedding in Karachi"}
    for compared in (None, "unreadable"):  # it may have a marked copy, so the worker keeps it at its district too
        headlines.execute("update articles set compared = %s where title = 'Load-shedding in Karachi'", (compared,))
        found = get(client, "articles", mentioned="T")["items"]
        assert not {a["title"] for i in found for a in [i, *i["also"]]} & set(titles)
    larger = {a["title"] for i in get(client, "articles", mentioned="D2")["items"] for a in [i, *i["also"]]}
    assert not larger & set(titles)
    headlines.execute("insert into mentions select id, 'X3', 0, 1 from articles where title = any(%s)", (titles,))
    larger = {a["title"] for i in get(client, "articles", mentioned="X3")["items"] for a in [i, *i["also"]]}
    assert larger >= set(titles)  # a district says all of them


def test_the_searched_languages_are_those_with_words_for_sensitive_subjects(client):
    def searched():
        return [x["id"] for x in get(client, "meta")["languages"] if x["searched"]]

    assert searched() == ["en", "ur"]
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("""update meta set value = '{"en": "1", "ur": "0"}' where key = 'words'""")
        try:
            assert searched() == ["en"]
        finally:
            c.execute("""update meta set value = '{"en": "1", "ur": "1"}' where key = 'words'""")


def test_a_mark_counts_only_for_the_headline_text_and_words_it_was_made_with(client, headlines):
    find = lambda: sorted(i["title"] for i in get(client, "articles", q="gwadar")["items"])
    assert find() == ["Rains of Gwadar"]
    compare = "update articles set compared = '1' where title = 'Girl of Gwadar'"  # a new headline or text has to be compared again
    headlines.execute("update articles set title = 'Girl of Gwadar' where title = 'Rains of Gwadar'")
    headlines.execute(compare)
    assert find() == []
    headlines.execute("update extractions e set title_md5 = md5(a.title) from articles a where a.id = e.article_id and a.title = 'Girl of Gwadar'")
    assert find() == ["Girl of Gwadar"]  # looked at again
    headlines.execute("update articles set text_sha1 = 'another' where title = 'Girl of Gwadar'")
    headlines.execute(compare)
    assert find() == []
    headlines.execute("update extractions e set text_sha1 = a.text_sha1, words = '0' from articles a where a.id = e.article_id and a.title = 'Girl of Gwadar'")
    assert find() == []  # with the words of an earlier version


@pytest.mark.parametrize("params", [{"q": "fog"}, {"q": "load shedding"}, {"q": "m2", "event": "crime"}, {"q": "میں", **LEFT_OUT}, {"q": "in", "area": "D1"}])
def test_the_sum_rule_holds_with_a_search(client, headlines, params):
    c = get(client, "counts", **params)
    for key in TALLY:
        assert sum(x[key] for x in c["parts"] + c["specials"]) + (c["not_specified"][key] if "area" not in params or c["parts"] else 0) == c["total"][key]
    assert get(client, "articles", **params)["total"] == c["total"]["articles"] and c["not_placed"] == 0


@pytest.mark.parametrize("q", ["'", "fog'", "'; drop table articles; --", "fog & !lahore", "a|b", "fog:*", "((fog", "\\", "%s %(q)s", "\0fog", "<->", "\u200f", "ﷲ" * 100,
                               "x" * 100, "x" * 101, "a", " ", "-", "one two three four five six", "one two three four five six seven", "𝒻ℴℊ"])
def test_no_search_is_an_error(client, headlines, q):
    for path in ("articles", "counts"):
        r = client.get(f"/api/{path}", params={"q": q})
        assert r.status_code in (200, 422), r.text
    refused = len(q) > 100 or q in ("'", "a", " ", "-", "\\", "<->", "\u200f", "one two three four five six seven")
    assert (r.status_code == 422) == refused
    if q in ("fog'", "fog:*", "((fog", "\0fog", "𝒻ℴℊ"):
        assert r.json()["total"] == get(client, "counts", q="fog")["total"]


OTHER_LETTERS = [("en", "بارش"), ("ur", "fog"), ("ur", "بارش fog"), (None, "بارش fog")]  # the news asked for has hardly any headline with such words
USUAL = [("en", "fog"), ("ur", "بارش"), ("en", "2026"), ("ur", "2026"), (None, "fog"), (None, "بارش"), ("xx", "fog"), ("xx", "بارش")]


@pytest.mark.parametrize(("lang", "q"), OTHER_LETTERS + USUAL)
def test_words_in_other_letters_than_the_news_are_found_first(client, headlines, lang, q):
    """Or the database, which expects some soon, looks for them from the newest Article back through a whole year. For words that
    are in many of the headlines asked for, that is the fast way."""
    headlines.execute("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1, text_offset, text_length, processed, held)"
                      " select 'https://x.test/headline-many-' || n, case n % 2 when 0 then 'geo' else 'aaj' end, case n % 2 when 0 then 'en' else 'ur' end,"
                      " case n % 2 when 0 then 'Fog, day ' else 'بارش ' end || n, '2026-12-28T08:00:00Z', '2026-12-28', 'poll', now(), '', 0, 0, true, false from generate_series(1, 4000) n")
    headlines.execute("analyze articles")
    ref = SimpleNamespace(meta={"shown_since": "2026-12-15"}, translated={"xx": {}})
    filters = Filters(lang=lang, q=" & ".join(f"'{word}':*" for word in q.split()))
    where, params = filters.where(ref)
    plan = headlines.execute(f"explain select a.id from articles a where {where} {filters.order(ref)} limit 51", params).fetchall()
    if q != "2026" and lang != "xx":
        assert any("articles_title_words" in line for line, in plan) == ((lang, q) in OTHER_LETTERS), plan
    assert ("order by a.day desc, a.published_at desc, a.id desc" == filters.order(ref)) == ((lang, q) in USUAL)


@pytest.mark.parametrize(("lang", "q"), [("en", "بارش"), ("en", "میں"), ("ur", "fog"), ("ur", "کراچی fog")])
def test_a_word_in_other_letters_than_the_news_is_found_as_in_all_news(client, headlines, lang, q):
    headlines.execute("update articles set source = 'aaj', lang = 'ur' where title in ('Fog closes M-2 near Lahore', 'Foggy night in Swat')")
    headlines.execute("update articles set day = '2026-12-27' where title = 'Foggy night in Swat'")
    alone = [i["url"] for i in get(client, "articles", q=q)["items"] if i["lang"] == lang]
    first = get(client, "articles", q=q, lang=lang, limit=1)
    assert first["total"] == len(alone) == get(client, "counts", q=q, lang=lang)["total"]["articles"] and bool(alone) == (q != "کراچی fog")
    paged = [i["url"] for i in first["items"]]
    if first["next"]:
        paged += [i["url"] for i in get(client, "articles", q=q, lang=lang, cursor=first["next"])["items"]]
    assert alone == paged == [r["link"] for r in read_csv(client, q=q, lang=lang)]


def test_a_search_has_an_index(client, headlines):
    """Which the database can use only while its expression is the one in the filter."""
    headlines.execute("set enable_seqscan = off")
    where, params = Filters(q="'fog':*").where(SimpleNamespace(meta={"shown_since": "2026-12-15"}, translated={}))
    [words] = [part for part in where.split(" and ") if "title_words" in part]
    plan = headlines.execute(f"explain select 1 from articles a where {words}", params).fetchall()
    assert any("articles_title_words" in line for line, in plan)


def test_a_report_that_comes_late_shows_no_older_one_twice(client, entry):
    """A copy that comes late, while the list is read one by one."""
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        cur.execute("delete from articles where id = any(%s)", (list(entry.values()),))

        def add(source, day, hour, first=None, **more):
            made = add_article(cur, f"{source}-{day}-{hour}", day, source=source, title="same", hour=hour, **more)
            cur.execute("update articles set entry = %s where id = %s", (first or made, made))
            return made

        def rest(page):
            seen = []
            while page["next"]:
                page = get(client, "articles", limit=1, cursor=page["next"])
                seen += [v["id"] for i in page["items"] for a in (i, *i["also"]) for v in (a, *a.get("earlier", []))]
            return seen
        old = add("geo", "2026-12-20", 3)
        add("geo", "2026-12-19", 3)  # so that there is a page after the late one
        page = get(client, "articles", limit=1)
        late = add("dawn", "2026-12-20", 4, old)
        seen = rest(page)
        assert seen.count(old) == 1, ("twice", late, old, seen)
        cur.execute("delete from articles where title = 'same'")
