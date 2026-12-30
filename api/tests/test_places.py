"""What is new in the places that a reader keeps."""
import base64

import psycopg
import pytest

from test_api import URL, add_result, client, get  # noqa: F401 (the first two fixtures of this file)


def mark(text):
    return base64.urlsafe_b64encode(text.encode()).decode()


@pytest.fixture(scope="module")
def news(client):  # noqa: F811
    """Six Sources, the last three in Urdu. Each Article is put in by the test that needs it."""
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        cur.execute("delete from articles; insert into event_types values ('accident', 'Accident', 2), ('other', 'Other', 9), ('unrest', 'Unrest', 3)")
        cur.executemany("insert into sources (id, name, lang) values (%s, %s, %s)", [(f"s{n}", f"S{n}", "ur" if n > 2 else "en") for n in range(6)])
        yield cur


@pytest.fixture
def add(news):
    made = 0

    def add(sources, day, shown="X1", event="accident", hour=5, held=False, title="t", entry=None, result=True, discovery="poll", known=True):
        nonlocal made
        for n in sources:
            made += 1
            news.execute("insert into articles (url, source, lang, title, published_at, time_known, day, discovery, fetched_at, text_sha1, text_offset, text_length, entry, copy_group)"
                         " values (%s, %s, %s, %s, %s, %s, %s, %s, now(), '', 0, 0, %s, %s) returning id",
                         (f"https://x.test/{made}", f"s{n}", "ur" if n > 2 else "en", title, f"{day}T{hour:02}:00:00Z", known, day, discovery, entry, entry))
            number = news.fetchone()[0]
            if result:
                add_result(news, number, shown, event, held=held)
        return number

    yield add
    news.execute("delete from articles")


def events(client, *places, **params):  # noqa: F811
    answer = get(client, "new", place=list(places), **params)
    assert [p["area"] for p in answer["places"]] == list(dict.fromkeys(places))
    return {p["area"]: [(e["event"], e["sources"], e["articles"]) for e in p["events"]] for p in answer["places"]}


def test_a_tehsil_has_only_what_the_worker_shows_there(client, add, news):  # noqa: F811
    """A result can name the tehsil while a copy keeps the Article at its district: the Article says where it is shown."""
    news.execute("""update areas set shown = '{"en": {"which": "surest", "cutoff": 0.8, "tested": false}}' where id = 'T'""")
    try:
        add([0], "2026-12-28", "T")
        kept = add([1], "2026-12-28", "T")
        news.execute("update articles set shown_id = 'X1' where id = %s", (kept,))
        assert events(client, "T", "X1") == {"T": [("accident", 1, 1)], "X1": [("accident", 2, 2)]}
    finally:
        news.execute("update areas set shown = null")


def test_without_a_mark_it_is_the_last_two_days_as_the_places_page_counts_them(client, add):  # noqa: F811
    add([0, 1], "2026-12-28")
    add([1, 2], "2026-12-27", "T")  # a tehsil that no language shows counts for nothing by itself, but its district has it
    add([3], "2026-12-28", "D1", discovery="archive")
    add([4], "2026-12-28", "P", "unrest")
    add([5], "2026-12-26")
    add([5], "2026-12-28", "X3")
    add([5], "2026-12-28", "UNPLACED")
    news = get(client, "new", place=["P", "D1", "S"])
    assert (news["since_known"], news["from"], news["to"]) == (False, "2026-12-27", "2026-12-28")
    for place in news["places"]:
        for event in place["events"]:
            there = get(client, "counts", area=place["area"], event=event["event"], **{"from": news["from"]})
            assert (event["sources"], event["articles"]) == (len(there["by_source"]), there["total"]["articles"]) != (0, 0)
    assert events(client, "P", "S", "P")["P"][1] == ("unrest", 1, 1) and events(client, "S") == {"S": []}


def test_since_a_mark_it_has_what_the_list_calls_new(client, add):  # noqa: F811
    add([0, 1], "2026-12-28")
    waiting = add([2], "2026-12-28", result=False)
    first = get(client, "new", place="X1")
    assert events(client, "X1", since=first["mark"]) == {"X1": []}
    add_result_of(waiting)
    add([3], "2026-12-27")  # published before midnight, found after it
    add([4], "2026-12-26")  # too old to be news
    add([5], "2026-12-28", discovery="archive")
    assert events(client, "X1", "P", since=first["mark"]) == {"X1": [("accident", 2, 2)], "P": [("accident", 2, 2)]}
    assert get(client, "articles", area="X1", new_since=first["mark"])["total"] == 2
    again = get(client, "new", place="X1", since=first["mark"])
    assert again["since_known"] and again["from"] == "2026-12-27"
    assert events(client, "X1", since=again["mark"]) == {"X1": []}


def add_result_of(article):
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        add_result(cur, article, "X1", "accident")


def test_an_old_mark_covers_fourteen_days_and_one_of_another_table_none(client, add):  # noqa: F811
    last = [add([0], f"2026-12-{day}") for day in range(14, 29)][-1]
    news = get(client, "new", place="X1", since=mark("2026-12-01|0|"))
    assert news["since_known"] and (news["from"], news["places"][0]["events"][0]["articles"]) == ("2026-12-15", 14)
    assert get(client, "new", place="X1", since=mark("0001-01-01|0|"))["from"] == news["from"]
    lost = get(client, "new", place="X1", since=mark(f"2026-12-20|{last + 1}|"))
    assert not lost["since_known"] and lost["places"][0]["events"][0]["articles"] == 2
    assert get(client, "new", place="X1", since=mark(f"2026-12-20|{last}|"))["since_known"]
    assert events(client, "X1", since=mark("2030-01-01|0|")) == {"X1": []}


def test_events_come_by_their_sources_then_the_latest_and_other_last(client, add):  # noqa: F811
    add([0, 1, 2], "2026-12-28", event="other")
    add([0, 1], "2026-12-28", event="health", hour=3)
    add([0, 1], "2026-12-28", event="accident", hour=2)
    add([0], "2026-12-28", event="accident", hour=4, known=False)
    [place] = get(client, "new", place="X1")["places"]
    assert [(e["event"], e["sources"], e["articles"]) for e in place["events"]] == [("accident", 2, 3), ("health", 2, 2), ("other", 3, 3)]
    assert (place["events"][0]["last_at"], place["events"][0]["time_known"]) == ("2026-12-28T04:00:00+00:00", False)
    add([0], "2026-12-28", event="unrest")
    assert [e[0] for e in events(client, "X1")["X1"]] == ["accident", "health", "unrest"]  # three at most


def headline(client, **params):  # noqa: F811
    [place] = get(client, "new", place="X1", **params)["places"]
    one = place["events"][0]["headline"]
    return one and one["title"]


def test_a_headline_never_comes_from_a_sensitive_article_or_its_copy_or_a_crime(client, add):  # noqa: F811
    add([0], "2026-12-28", title="marked", held=True, hour=9)
    add([1], "2026-12-28", title="not checked", held=None, hour=9)
    add([2], "2026-12-28", title="its copy", entry=1, hour=9)
    add([3], "2026-12-28", title="marked", entry=1, held=True)
    assert headline(client) is None and events(client, "X1") == {"X1": [("accident", 4, 4)]}
    add([0], "2026-12-27", title="free")
    assert headline(client) == "free"
    add(range(5), "2026-12-28", event="crime", title="a family")
    assert events(client, "X1")["X1"][0] == ("crime", 5, 5) and headline(client) is None


def test_a_headline_is_new_and_in_a_language_that_the_reader_knows(client, add):  # noqa: F811
    add([0, 1], "2026-12-28", title="most", entry=1)
    add([2], "2026-12-28", title="latest", hour=8)
    add([3], "2026-12-28", title="اردو")
    assert headline(client) == headline(client, ui="ur", lang="en") == "most"
    assert headline(client, ui="sd") == headline(client, lang="ur") == "اردو"
    assert events(client, "X1", lang="ur") == {"X1": [("accident", 1, 1)]}
    since = get(client, "new", place="X1")["mark"]
    add([2], "2026-12-28", title="since")
    assert headline(client, since=since) == headline(client, since=since, ui="ur") == "since"


def test_an_update_is_not_new_and_does_not_count_as_another_source(client, add):  # noqa: F811
    add([0], "2026-12-28", title="first", entry=1)
    since = get(client, "new", place="X1")["mark"]
    add([0], "2026-12-28", title="updated", entry=1, hour=8)
    assert events(client, "X1", since=since) == {"X1": []}
    add([0], "2026-12-28", title="updated again", entry=1, hour=9)
    add([1, 2], "2026-12-28", title="two Sources", entry=2)
    assert events(client, "X1", since=since) == {"X1": [("accident", 2, 2)]}
    assert headline(client) == headline(client, since=since) == "two Sources"  # not the one with three versions


def test_the_first_version_in_another_place_was_not_seen_here(client, add):  # noqa: F811
    add([0], "2026-12-28", "X3", entry=1)
    since = get(client, "new", place="X1")["mark"]
    add([0], "2026-12-28", "X1", entry=1, hour=8)
    assert events(client, "X1", since=since) == {"X1": [("accident", 1, 1)]}


def test_an_update_of_a_report_from_two_days_before_the_mark_is_not_new(client, add):  # noqa: F811
    """As in the list, which knows the older versions of all its days."""
    add([0], "2026-12-26", entry=1)
    add([1], "2026-12-28")
    since = get(client, "new", place="X1")["mark"]
    add([0], "2026-12-27", entry=1)
    assert events(client, "X1", since=since) == {"X1": []}
    assert get(client, "articles", area="X1", new_since=since)["total"] == 0


def test_a_headline_is_there_once(client, add):  # noqa: F811
    """What is new in a district is new in its division and its province too."""
    def titles(*places):
        return [[(e["event"], e["headline"] and e["headline"]["title"]) for e in p["events"]] for p in get(client, "new", place=list(places))["places"]]

    add([0], "2026-12-28", title="in Lahore")
    add([1], "2026-12-28", "D1", title="in Lahore", hour=8)  # the same words from another Source, placed less exactly
    add([2], "2026-12-28", "P", "unrest", title="in Punjab")
    assert titles("X1", "D1", "P") == [[("accident", "in Lahore")], [("accident", None)], [("accident", None), ("unrest", "in Punjab")]]
    assert titles("P", "X1") == [[("accident", "in Lahore"), ("unrest", "in Punjab")], [("accident", None)]]


@pytest.mark.parametrize("query", ["", "place=nope", "place=UNPLACED", "place=X1&place=", "place=T", "place=X1&since=zz", "place=X1&lang=fr", "place=X1&ui=fr",
                                   "place=X1&since=" + mark("2026-12-28||"), "&".join(["place=X1"] * 9)])
def test_what_it_refuses(client, query):  # noqa: F811
    assert client.get(f"/api/new?{query}").status_code == 422
