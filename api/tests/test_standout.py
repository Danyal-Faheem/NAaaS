"""What stands out: the rule over made-up reports, then the whole answer from a database."""
import psycopg
import pytest

from app.reference import Reference
from app.standout import alike, nested, stand_out, usable
from test_api import URL, add_result, client, get  # noqa: F401 (the first two fixtures of this file)

AREAS = {"P": (1, "Punjab", None), "D1": (2, "Lahore", "P"), "X1": (3, "Lahore", "D1"), "X2": (3, "Kasur", "D1"),
         "T": (4, "A tehsil", "X1"), "T2": (4, "Another", "X1"), "I": (1, "Islamabad Capital Territory", None),
         "I1": (2, "Islamabad", "I"), "I2": (3, "Islamabad", "I1")}
REFERENCE = Reference.__new__(Reference)
REFERENCE.areas = {k: {"id": k, "level": level, "name": name, "parent": parent} for k, (level, name, parent) in AREAS.items()}
REFERENCE.children = {}
for one in REFERENCE.areas.values():
    REFERENCE.children.setdefault(one["parent"], []).append(one["id"])
WINDOWS = {back: {"sources": 12, "articles": 100, "waiting": 0} for back in range(8)}


def reports(sources, area="X1", event="accident", back=0, kept_back=0, first=0):
    """One Article from each of so many Sources."""
    return [{"back": back, "source": f"s{n}", "shown_id": area, "event_type": event, "articles": 1, "kept_back": int(n < kept_back)}
            for n in range(first, first + sources)]


def usually(sources, area="X1", event="accident"):
    return [r for back in range(1, 8) for r in reports(sources, area, event, back)]


def rows(reports, windows=WINDOWS):
    return [(r["area"], r["event"], r["sources"], float(r["usual"])) for r in stand_out(REFERENCE, windows, reports)]


def test_a_row_has_four_more_sources_than_usual_and_twice_as_many():
    assert rows(reports(4)) == [("X1", "accident", 4, 0)] and rows(reports(3)) == []
    assert rows(reports(10) + usually(5)) == [("X1", "accident", 10, 5)] and rows(reports(9) + usually(5)) == []
    assert rows(reports(5) + usually(1)) == [("X1", "accident", 5, 1)] and rows(reports(4) + usually(1)) == []


def test_the_limits_are_exact_where_the_shares_are_no_round_numbers():
    windows = {0: {"sources": 49, "articles": 100, "waiting": 0}} | {b: {"sources": 49, "articles": 100, "waiting": 0} for b in (1, 2, 3)}
    assert rows(reports(10) + [r for b in (1, 2, 3) for r in reports(5, back=b)], windows) == [("X1", "accident", 10, 5)]


def test_more_sources_that_report_as_often_as_the_others_are_nothing_new():
    assert rows(reports(10) + usually(5), WINDOWS | {0: {"sources": 24, "articles": 200, "waiting": 0}}) == []


def test_a_report_counts_for_the_district_and_each_source_once():
    assert rows(reports(3, "T") + reports(3, "X1", first=2) + reports(2, "T2")) == [("X1", "accident", 5, 0)]
    assert rows(reports(2, "I") + reports(2, "I1", first=2) + reports(2, "I2", first=4)) == [("I", "accident", 6, 0)]


def test_a_larger_area_has_a_row_for_what_is_spread_over_the_smaller_ones():
    assert rows(reports(3, "X1") + reports(3, "X2", first=3)) == [("D1", "accident", 6, 0)]
    assert rows(reports(2, "X1") + reports(2, "X2", first=2) + reports(2, "D1", first=1)) == [("D1", "accident", 4, 0)]  # a Source counts once


def test_a_larger_area_needs_reports_that_no_smaller_row_has_and_then_counts_all_inside():
    assert rows(reports(10, "X1")) == rows(reports(10, "X1") + reports(3, "D1", first=9)) == [("X1", "accident", 10, 0)]
    assert rows(reports(8, "X1") + reports(4, "D1", first=8)) == [("D1", "accident", 12, 0), ("X1", "accident", 8, 0)]
    assert rows(reports(8, "X1") + reports(4, "X2", first=6)) == [("X1", "accident", 8, 0), ("X2", "accident", 4, 0)]
    assert len(rows(reports(5, "X1") + reports(5, "D1", "health"))) == 2


def row(area, sources, title, event="accident", lang="en"):
    return {"area": area, "event": event, "sources": sources, "headline": {"title": title, "lang": lang}}


def test_areas_inside_one_another_share_a_row_for_one_event_type():
    fall, plunge = "Six dead, 11 injured as coach falls into ravine in Lahore", "Six killed, 11 critically injured as passenger coach plunges into ravine"
    found = nested(REFERENCE, [row("X1", 16, plunge), row("P", 30, "Punjab counts its dead"), row("X2", 9, "Bridge collapses in Kasur"),
                               row("D1", 26, fall), row("X1", 5, "Dengue cases rise", "health"), row("I", 4, fall)])
    assert [(r["area"], r["event"]) for r in found] == [("P", "accident"), ("X1", "health"), ("I", "accident")]
    assert [(r["area"], r["headline"] and r["headline"]["title"]) for r in found[0]["inside"]] == [
        ("D1", fall), ("X1", None), ("X2", "Bridge collapses in Kasur")]  # the most Sources first, and each piece of news once
    assert found[1]["inside"] == found[2]["inside"] == []


def test_areas_side_by_side_share_a_row_only_with_the_same_news():
    def areas(*pairs):
        found = nested(REFERENCE, [row("X2", 5, "two"), row("X1", 9, "one"), row("I", 7, "three"), row("T", 4, "four"), row("X2", 6, "five", "health")],
                       {(a, b, "accident") for pair in pairs for a, b in (pair, pair[::-1])})
        return [(r["area"], r["event"], *(inner["area"] for inner in r["inside"])) for r in found]

    apart = [("X2", "accident"), ("X1", "accident", "T"), ("I", "accident"), ("X2", "health")]
    assert areas() == apart
    assert areas(("X1", "I")) == [("X2", "accident"), ("X1", "accident", "I", "T"), ("X2", "health")]
    assert areas(("X2", "I")) == [("X1", "accident", "T"), ("I", "accident", "X2"), ("X2", "health")]  # the one with more Sources has the row
    # What is under another area takes none of its own, or a row could go from one piece of news to the next.
    assert areas(("X1", "I"), ("I", "X2")) == [("X2", "accident"), ("X1", "accident", "I", "T"), ("X2", "health")]
    assert areas(("X1", "I"), ("X1", "X2")) == [("X1", "accident", "I", "X2", "T"), ("X2", "health")]


@pytest.mark.parametrize("one, other, same", [
    ("لوئر چترال میں فلائنگ کوچ کھائی میں جاگری، 6 افراد جاں بحق، 11 زخمی", "چترال ؛ مسافر کوچ گہری کھائی میں جاگری، 6 افراد جاں بحق، 11 زخمی", True),
    ("مظفر آباد، پک اپ گاڑی پر پتھر لگنے سے دو سیاح جاں بحق،ایک زخمی", "شاردہ میں پل منہدم، دریائے نیلم میں گرنے والے 15 افراد کو بحفاظت بچا لیا گیا", False),
    # Half of the words are in both, but they are "in", "killed", "one" and "injured".
    ("کوئٹہ میں بس پر درخت گرنے سے دو مسافر جاں بحق، ایک زخمی", "سکھر میں ٹرک کا ٹائر پھٹنے سے ایک مزدور جاں بحق، 12 زخمی", False),
    ("Heavy snowfall blocks Neelum Valley road, leaves tourists stranded", "3 killed, over 290 rescued amid AJK snowfall", False)])
def test_when_two_headlines_say_the_same(one, other, same):
    assert alike({"title": one, "lang": "ur"}, {"title": other, "lang": "ur"}) is same
    assert not alike({"title": one, "lang": "ur"}, {"title": one, "lang": "en"})


def test_what_is_usual_for_a_larger_areas_reason_leaves_out_the_smaller_rows_too():
    # Lahore district usually has 4 of the 12 Sources and now 10. The other 4 are new, so the division has its row by them.
    assert rows(reports(10, "X1") + usually(4, "X1") + reports(4, "D1", first=8)) == [("D1", "accident", 12, 4), ("X1", "accident", 10, 4)]


def test_a_larger_area_has_no_row_when_its_own_numbers_do_not_stand_out():
    before = usually(5, "X1") + [r for back in range(1, 8) for r in reports(4, "D1", back=back, first=5)]
    assert rows(reports(10, "X1") + reports(8, "D1") + before) == [("X1", "accident", 10, 5)]  # it would say 10 Sources, usually 9


@pytest.mark.parametrize("area, event", [("X1", "crime"), ("X1", "other"), ("PAKISTAN_WIDE", "accident"), ("OUTSIDE_PAKISTAN", "accident"),
                                         ("INDIAN_ADMINISTERED_KASHMIR", "accident"), ("UNPLACED", "accident")])
def test_what_never_stands_out(area, event):
    assert rows(reports(12, area, event)) == []


def test_a_row_goes_when_half_of_its_articles_are_kept_back():
    assert rows(reports(6, kept_back=3)) == [] and len(rows(reports(6, kept_back=2))) == 1


def test_a_larger_area_does_not_tell_what_a_smaller_one_keeps_back():
    assert rows(reports(6, kept_back=3) + reports(3, "D1", first=6)) == []
    assert rows(reports(6, kept_back=3) + reports(4, "D1", first=6)) == [("D1", "accident", 10, 0)]  # told by its own four
    assert rows(reports(6, kept_back=6) + reports(4, "D1", first=6)) == []  # but not where half of all inside is kept back


def test_which_windows_say_what_is_usual():
    assert usable(WINDOWS | {1: {"sources": 12, "articles": 100, "waiting": 6}, 2: {"sources": 12, "articles": 100, "waiting": 5},
                             3: {"sources": 5, "articles": 100, "waiting": 0}, 4: {"sources": 6, "articles": 100, "waiting": 0}}) == [2, 4, 5, 6, 7]
    three = {b: WINDOWS[b] for b in range(4)}
    assert rows(reports(12), three) and not rows(reports(12), {b: WINDOWS[b] for b in range(3)})


@pytest.fixture(scope="module")
def two_weeks(client):  # noqa: F811
    """Ten Sources from 15 to 28 December, half of them in Urdu, each with an Article a day that reports no event."""
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        cur.execute("delete from articles; insert into event_types values ('accident', 'Accident', 2)")
        cur.execute("""update areas set shown = '{"en": {"which": "surest", "cutoff": 0.8, "tested": false}}' where id in ('T', 'T2')""")
        cur.executemany("insert into sources (id, name, lang) values (%s, %s, %s)", [(f"s{n}", f"S{n}", "ur" if n > 4 else "en") for n in range(10)])
        made = 0

        def add(sources, day, shown=None, event=None, held=False, title="t", entry=None, result=True):
            nonlocal made
            for n in sources:
                made += 1
                cur.execute("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1, text_offset, text_length, entry, copy_group)"
                            " values (%s, %s, %s, %s, %s, %s, 'poll', now(), '', 0, 0, %s, %s) returning id",
                            (f"https://x.test/{made}", f"s{n}", "ur" if n > 4 else "en", title, f"{day}T{made % 12:02}:00:00Z", day, entry, entry))
                if result:
                    add_result(cur, cur.fetchone()[0], shown or "P", event, held=held)

        for day in range(15, 29):
            add(range(10), f"2026-12-{day}")
        for day in range(15, 27, 2):
            add([0], f"2026-12-{day}", "X1", "accident")  # one Source in ten, usually
        add([0, 1], "2026-12-27", "T", "accident", title="alone")
        add([2], "2026-12-28", "X1", "accident", title="together", entry=1)
        add([3], "2026-12-28", "X1", "accident", title="together", entry=1)
        add([5, 6, 7], "2026-12-28", "X1", "accident", title="اکٹھے", entry=2)
        add([4], "2026-12-28", "X1", "accident", held=True, title="sensitive")
        add([8], "2026-12-28", "X1", "accident", held=None, title="not checked")
        add(range(5), "2026-12-28", "D1", "accident")
        add(range(9), "2026-12-28", "UNPLACED", "accident")
        add(range(9), "2026-12-28", "X2", "crime")
        add(range(3), "2026-12-28", "X3", "health")
        add(range(3, 6), "2026-12-28", "X3", "health", held=True)
        add(range(5), "2026-12-28", "S", "health", title="Sindh")
        add([1], "2030-01-01", "S", "health")  # a publisher's wrong date
        yield add, cur


def every(answer):
    """The rows, each followed by those inside it."""
    return [one for row in answer["rows"] for one in (row, *row["inside"])]


def row_of(client, area, **params):  # noqa: F811
    return next((row for row in every(get(client, "standout", **params)) if row["area"] == area), None)


def test_no_headline_whose_copy_in_another_source_is_of_a_sensitive_kind(client, two_weeks):  # noqa: F811
    _, cur = two_weeks
    cur.execute("update articles set copy_group = 1 where title in ('sensitive', 'together')")
    try:
        assert row_of(client, "X1")["headline"]["title"] == "alone"
    finally:
        cur.execute("update articles set copy_group = entry")


def test_versions_of_one_source_do_not_make_a_headline_the_most_carried(client, two_weeks):  # noqa: F811
    add, cur = two_weeks
    try:
        for title in ("first", "second", "third"):
            add([0], "2026-12-28", "X1", "accident", title=title, entry=7)
        assert row_of(client, "X1")["headline"]["title"] == "together" and row_of(client, "X1")["sources"] == row_of(client, "X1", ui="ur")["sources"]
    finally:
        cur.execute("delete from articles where entry = 7")


@pytest.mark.parametrize("held", [True, None])
def test_a_row_goes_when_every_headline_has_a_sensitive_copy(client, two_weeks, held):  # noqa: F811
    """Seven Sources carry one text, and it is marked in one of them, or not checked yet. None of the seven may be named."""
    add, cur = two_weeks
    try:
        add(range(6), "2026-12-28", "X3", "accident", title="one text", entry=9)
        assert row_of(client, "D2")["headline"]["title"] == "one text"
        add([6], "2026-12-28", "X3", "accident", title="one text", entry=9, held=held)
        answer = get(client, "standout")
        assert {row["area"] for row in every(answer)} == {"D1", "X1", "S"}  # the others stay
    finally:
        cur.execute("delete from articles where title = 'one text'")


@pytest.mark.parametrize("to", [f"2026-12-{day}" for day in range(22, 29)])
def test_each_row_has_the_numbers_of_the_page_it_leads_to(client, two_weeks, to):  # noqa: F811
    answer = get(client, "standout", to=to)
    for row in every(answer):
        there = get(client, "counts", area=row["area"], event=row["event"], **{"from": answer["from"], "to": answer["to"]})
        assert (row["sources"], row["articles"]) == (len(there["by_source"]), there["total"]["articles"]), row
    assert to != "2026-12-28" or {"D1", "X1", "S"} == {row["area"] for row in every(answer)}


def test_islamabads_row_has_the_numbers_of_its_page_too(client, two_weeks):  # noqa: F811
    """It is one area here, though the news of it is placed at all three of its levels."""
    add, cur = two_weeks
    levels = [("I", 1, "Islamabad Capital Territory", None), ("I1", 2, "Islamabad", "I"), ("I2", 3, "Islamabad", "I1")]
    cur.executemany("insert into areas (id, level, name_en, parent) values (%s, %s, %s, %s)", levels)
    try:
        for sources, area in ((range(3), "I"), (range(2, 5), "I1"), (range(4, 7), "I2")):
            add(sources, "2026-12-28", area, "accident", title="Islamabad")
        answer = get(client, "standout")
        [row] = [row for row in answer["rows"] if row["area"].startswith("I")]
        there = get(client, "counts", area="I", event="accident", **{"from": answer["from"], "to": answer["to"]})
        assert (row["area"], row["sources"], row["articles"]) == ("I", 7, 9) == ("I", len(there["by_source"]), there["total"]["articles"])
    finally:
        cur.execute("delete from articles where title = 'Islamabad'; delete from areas where id in ('I', 'I1', 'I2')")


def test_the_answer(client, two_weeks):  # noqa: F811
    answer = get(client, "standout")
    [division, sindh] = answer.pop("rows")
    [lahore] = division["inside"]
    assert answer == {"from": "2026-12-27", "to": "2026-12-28", "sources": 10, "windows": 6, "too_few_days": False, "unread": False}
    assert (division["area"], division["sources"], division["articles"], division["usual"]) == ("D1", 9, 14, 1.0)
    assert division["headline"]["title"] == "t"  # of the reports in the division only, by which it has its row
    headline = lahore.pop("headline")
    assert lahore == {"area": "X1", "event": "accident", "sources": 9, "articles": 9, "usual": 1.0}
    assert headline.pop("id") and headline.pop("published_at") and headline.pop("url")
    assert headline == {"title": "together", "lang": "en", "source": "s3", "time_known": True, "day": "2026-12-28"}
    assert (sindh["area"], sindh["sources"], sindh["usual"], sindh["headline"]["title"]) == ("S", 5, 0, "Sindh")


@pytest.mark.parametrize("in_multan, in_sindh, event, together", [(3, 2, "accident", True), (2, 4, "accident", False), (6, 1, "accident", False), (6, 4, "health", False)])
def test_one_event_in_two_areas_has_one_row(client, two_weeks, in_multan, in_sindh, event, together):  # noqa: F811
    """Of the six Articles in Multan so many name Sindh too, and so many of the four in Sindh name a tehsil of Multan, which the map doesn't show."""
    add, cur = two_weeks
    try:
        for sources, area, kind, title, named, other in ((6, "X3", "accident", "20 killed in Multan and Sindh raids", in_multan, "S"),
                                                         (4, "S", event, "Raids in Sindh and Multan kill 20", in_sindh, "M1")):
            add(range(sources), "2026-12-28", area, kind, title=title)
            cur.execute("insert into mentions select id, %s, 0, 1 from articles where title = %s order by id limit %s", (other, title, named))
        found = {(row["area"], row["event"]): [(r["area"], r["headline"]) for r in row["inside"]] for row in get(client, "standout")["rows"]}
        assert found["D2", "accident"] == ([("S", None)] if together else [])  # Multan district is the whole division
        assert (("S", event) in found) is not together
        alone = get(client, "standout", area="S")["rows"]
        assert ("S", event) in [(row["area"], row["event"]) for row in alone] and all(row["inside"] == [] for row in alone)
    finally:
        cur.execute("delete from articles where title like '%raids%' or title like 'Raids%'")


@pytest.mark.parametrize("ui, title", [("en", "together"), *((ui, "اکٹھے") for ui in ("ur", "sd", "ps", "pnb", "bal"))])
def test_the_headline_is_in_a_language_that_the_reader_knows(client, two_weeks, ui, title):  # noqa: F811
    assert row_of(client, "X1", ui=ui)["headline"]["title"] == title


def test_an_area_has_the_rows_inside_it(client, two_weeks):  # noqa: F811
    def areas(**params):
        return [(row["area"], *(r["area"] for r in row["inside"])) for row in get(client, "standout", **params)["rows"]]

    assert areas(area="P") == areas(area="D1") == [("D1", "X1")] and areas(area="X1") == [("X1",)] and areas(area="S") == [("S",)] and areas(area="X2") == []


def test_other_days(client, two_weeks):  # noqa: F811
    def days(to):
        answer = get(client, "standout", to=to)
        return answer["from"], answer["to"], answer["windows"], answer["too_few_days"], len(every(answer))

    assert days("2027-05-01") == ("2026-12-27", "2026-12-28", 6, False, 3)
    assert days("2026-12-22") == ("2026-12-21", "2026-12-22", 3, False, 0)
    assert days("2026-12-21") == ("2026-12-20", "2026-12-21", 2, True, 0)  # the third would start before the first day
    assert days("0001-01-01") == days("2026-12-15") == ("2026-12-15", "2026-12-15", 0, True, 0)  # the day before isn't on the site


def test_a_day_before_the_site_begins_is_in_no_window(client, two_weeks):  # noqa: F811
    add, cur = two_weeks
    try:
        cur.execute("insert into sources (id, name, lang) values ('early', 'Early', 'en') on conflict do nothing")
        add([0, 1], "2026-12-14", title="hidden", result=False)
        add([2], "2026-12-14", title="hidden")
        cur.execute("update articles set source = 'early' where title = 'hidden' and processed")
        answer = get(client, "standout", to="2026-12-15")
        assert (answer["from"], answer["sources"], answer["unread"]) == ("2026-12-15", 10, False)
    finally:
        cur.execute("delete from articles where title = 'hidden'; delete from sources where id = 'early'")


@pytest.mark.parametrize("query", ["area=nope", "area=UNPLACED", "ui=fr", "to=yesterday"])
def test_what_is_refused(client, two_weeks, query):  # noqa: F811
    assert client.get(f"/api/standout?{query}").status_code == 422


def test_days_that_wait_for_results_do_not_say_what_is_usual(client, two_weeks):  # noqa: F811
    add, cur = two_weeks
    add([0, 1], "2026-12-26", title="waits", result=False)
    assert get(client, "standout")["windows"] == 5  # 2 of 23
    cur.execute("update articles set lang = 'sd' where title = 'waits'")  # a language in which none gets a result
    assert get(client, "standout")["windows"] == 6
    cur.execute("delete from articles where title = 'waits'")


def test_the_days_shown_can_wait_for_results_too(client, two_weeks):  # noqa: F811
    add, cur = two_weeks
    [articles] = cur.execute("select count(*) from articles where day between '2026-12-27' and '2026-12-28'").fetchone()
    try:
        for waiting in range(articles // 19 + 1):
            assert get(client, "standout")["unread"] is (waiting * 20 > articles + waiting)
            add([waiting % 10], "2026-12-28", title="waits", result=False)
        answer = get(client, "standout")
        assert answer["unread"] and len(every(answer)) == 3  # what stands out already, does
    finally:
        cur.execute("delete from articles where title = 'waits'")
