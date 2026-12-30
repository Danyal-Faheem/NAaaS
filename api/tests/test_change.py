"""The chosen days beside as many before them. Its days are counted back from today, which is left out."""
from datetime import timedelta

import psycopg
import pytest

from app import change
from test_api import URL, add_result, client, get  # noqa: F401 (the first two fixtures of this file)


@pytest.fixture(scope="module")
def news(client):  # noqa: F811
    """Last 7 days: days 1 to 7 back, beside days 8 to 14. Three Sources were held on all of them, three weren't."""
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        cur.execute("delete from articles; delete from missing_days; insert into event_types values ('accident', 'Accident', 2)")
        cur.execute("""update meta set value = '"2020-01-01"' where key = 'shown_since'""")
        today = cur.execute("select (now() at time zone 'Asia/Karachi')::date").fetchone()[0]
        ago = lambda days: today - timedelta(days=days)
        cur.executemany("insert into sources (id, name, lang) values (%s, %s, 'en')", [(s, s) for s in ("late", "gap", "gap2", "new")])
        cur.execute("update sources set first_day = %s where id <> 'new'", (ago(40),))
        cur.execute("update sources set first_day = %s where id = 'late'", (ago(13),))
        # A day missing before both periods, or today, takes a Source out of neither.
        cur.executemany("insert into missing_days values (%s, %s)", [("gap", ago(10)), ("gap2", ago(3)), ("geo", ago(15)), ("dawn", today)])
        made = 0

        def add(source, days, shown="X1", event="accident", result=True, title="t"):
            nonlocal made
            made += 1
            cur.execute("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1,"
                        " text_offset, text_length) values (%s, %s, %s, %s, %s, %s, 'poll', now(), '', 0, 0) returning id",
                        (f"https://x.test/{made}", source, "ur" if source == "aaj" else "en", title, f"{ago(days)}T05:00:00Z", ago(days)))
            if result:
                add_result(cur, cur.fetchone()[0], shown, event)

        for source in ("geo", "dawn", "aaj", "late", "gap", "gap2", "new"):
            for days in (1, 9):
                add(source, days)
        add("geo", 1)  # the same Source-report again
        add("geo", 7, "X2", "crime"), add("geo", 14, "X2", "crime")
        add("geo", 0), add("geo", 15), add("geo", 2, "D1", "health"), add("dawn", 2, "X3", "health")
        add("aaj", 8, "UNPLACED", "crime"), add("aaj", 3, "X1", None)
        add("dawn", 9, "OUTSIDE_PAKISTAN", "crime")
        yield add, cur, ago


@pytest.fixture(autouse=True)
def few(monkeypatch):
    monkeypatch.setattr(change, "FEWEST_SOURCES", 3)


def ask(client, ago, days=7, **params):  # noqa: F811
    """As the web app asks for a range that moves on with the news."""
    return get(client, "change", **{"from": str(ago(days - 1)), **params})


def pairs(rows):
    return {r["id"]: (r["now"], r["before"]) for r in rows}


def test_the_days_up_to_yesterday_beside_those_before_in_the_sources_held_on_all_of_them(client, news):  # noqa: F811
    _, _, ago = news
    found = ask(client, ago)["change"]
    assert (found["now"], found["before"]) == ({"from": str(ago(7)), "to": str(ago(1))}, {"from": str(ago(14)), "to": str(ago(8))})
    assert found["sources"] == 3  # not the one that joined between, those with a day missing, or the one without a first day
    assert pairs(found["by_event"]) == {"accident": (3, 3), "crime": (1, 3), "health": (2, 0)}
    assert [r["id"] for r in found["by_event"]] == ["crime", "health", "accident"]  # in the glossary's order


def test_the_days_that_were_chosen_keep_their_number(client, news):  # noqa: F811
    _, _, ago = news
    found = get(client, "change", **{"from": str(ago(3)), "to": str(ago(2))})["change"]
    assert (found["now"], found["before"]) == ({"from": str(ago(3)), "to": str(ago(2))}, {"from": str(ago(5)), "to": str(ago(4))})


def test_the_districts_add_up_to_the_whole(client, news):  # noqa: F811
    _, _, ago = news
    found = ask(client, ago, exclude_outside_pakistan="true")["change"]
    areas, events = pairs(found["areas"]), pairs(found["by_event"])
    for period in (0, 1):
        districts = sum(areas.get(d, (0, 0))[period] for d in ("X1", "X2", "X3"))
        in_no_district = areas["P"][period] - districts
        unplaced = (0, 1)[period]
        assert areas["P"][period] + unplaced == sum(pair[period] for pair in events.values())
        assert in_no_district == (1, 0)[period]  # the report placed in the division
    assert areas["D1"] == (areas["X1"][0] + areas["X2"][0] + 1, areas["X1"][1] + areas["X2"][1])


@pytest.mark.parametrize("params, sources, events", [
    ({"lang": "ur"}, 1, {"accident": (1, 1), "crime": (0, 1)}),
    ({"source": ["geo", "late"]}, 1, {"accident": (1, 1), "crime": (1, 1), "health": (1, 0)}),
    ({"not_source": ["geo", "aaj"]}, 1, {"accident": (1, 1), "crime": (0, 1), "health": (1, 0)}),
    ({"event": "health"}, 3, {"health": (2, 0)}),
    ({"area": "X1"}, 3, {"accident": (3, 3)}),
    ({"area": "OUTSIDE_PAKISTAN"}, 3, {"crime": (0, 1)}),
    ({"exclude_outside_pakistan": "true", "event": "crime"}, 3, {"crime": (1, 2)}),
])
def test_the_filters_of_the_page_hold(client, news, params, sources, events):  # noqa: F811
    _, _, ago = news
    found = ask(client, ago, **params)["change"]
    assert (found["sources"], pairs(found["by_event"])) == (sources, events)


@pytest.mark.parametrize("days, params, reason", [
    (32, {}, "too_long"),
    (7, {"source": "late"}, "no_source_chosen"),
    (7, {"source": "none"}, "no_source_chosen"),
])
def test_no_comparison(client, news, days, params, reason):  # noqa: F811
    _, _, ago = news
    assert ask(client, ago, days, **params) == {"change": None, "reason": reason}


def test_none_for_all_days_nor_without_news_before(client, news):  # noqa: F811
    _, cur, ago = news
    assert get(client, "change") == {"change": None, "reason": "all_days"}
    assert get(client, "change", to=str(ago(2)))["reason"] == "all_days"
    cur.execute("update meta set value = %s where key = 'shown_since'", (f'"{ago(13)}"',))
    try:
        assert ask(client, ago)["reason"] == "before_the_site"
        assert ask(client, ago, 6)["change"]
    finally:
        cur.execute("""update meta set value = '"2020-01-01"' where key = 'shown_since'""")


def test_fewer_than_twenty_sources_give_none(client, news, monkeypatch):  # noqa: F811
    _, _, ago = news
    monkeypatch.undo()
    assert change.FEWEST_SOURCES == 20
    assert ask(client, ago) == {"change": None, "reason": "too_few_sources"}
    monkeypatch.setattr(change, "FEWEST_SOURCES", 4)
    assert ask(client, ago)["reason"] == "too_few_sources"


def test_none_while_too_much_of_either_period_waits(client, news):  # noqa: F811
    add, cur, ago = news
    for days in (2, 12):
        add("geo", days, result=False, title="waits")
        try:
            assert ask(client, ago)["reason"] == "waiting"
            assert ask(client, ago, source="dawn")["change"]  # what waits is none of its
        finally:
            cur.execute("delete from articles where title = 'waits'")


def test_none_for_translated_headlines(client, news):  # noqa: F811
    _, cur, ago = news
    cur.execute("""insert into meta values ('translated', '{"pnb": {"from": "2026-12-22", "to": "2026-12-28", "articles": 1}}')""")
    try:
        assert ask(client, ago, lang="pnb")["reason"] == "translated"
    finally:
        cur.execute("delete from meta where key = 'translated'")
