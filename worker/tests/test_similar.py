"""The same news from several Sources, and several versions of it from one. The texts are invented."""
import itertools
from datetime import date

import numpy as np
import psycopg
import pytest
from test_feed_db import URL, conn, result, write  # noqa: F401 (conn is a fixture)
from test_worker import ROW, UNITS

from naaas import feed, run, similar

SIZE = 1 << 12
WEIGHTS = np.ones((2, SIZE), np.float32)  # every word counts the same
SPILL = ("A tanker carrying cooking oil overturned near the toll plaza on Sunday morning and closed both lanes for three "
         "hours while rescue teams moved the driver to hospital and washed the road")
LIBRARY = ("The city library will open a reading room for children next month with two thousand picture books donated by a "
           "publisher and volunteers will read aloud every Friday afternoon after school")
PRICES = "The price of gold {} by {} rupees per tola to {} rupees on Monday while ten grams were sold for {} rupees, dealers said, " \
         "adding that the rate in the world market followed the same direction during the day"


MONDAY, TUESDAY = date(2026, 12, 28), date(2026, 12, 29)


def found(*articles, full=1, one_day=False):
    """Pairs among (Source, headline, body, day, whether its hour is known), numbered from 1. Without the last two: Monday, known."""
    shelf = {}
    for i, (source, title, body, *when) in enumerate(articles, 1):
        day, known = [*when, *(MONDAY, True)[len(when):]]
        shelf[i] = similar.Compared(source, similar.signature(title, body, "en", WEIGHTS[0]), day, known)
    return set(similar.matches(list(shelf), shelf, SIZE, full, one_day))


def test_one_report_under_two_headlines_matches():
    geo, dawn = ("geo", "Oil tanker overturns at toll plaza", SPILL), ("dawn", "Road closed for hours", SPILL + ", police said.")
    assert found(geo, dawn, ("app", "Library plans reading room", LIBRARY)) == {(1, 2)}


LONG = SPILL + ". " + ("Traffic was sent over the old bridge until the afternoon, and lorries waited in a line of four kilometres. A spokesman "
                       "for the motorway said the tanker had come from the port and was on its way to a factory in the north. Nobody else was hurt. "
                       "Engineers looked at the road surface and found no lasting damage, but they put up signs that ask for a lower speed. "
                       "It was the third such accident at this plaza since the summer, and shopkeepers nearby have asked for a barrier")
ARREST = "Police arrested a man named {} near {} on a charge of selling hashish and took {} packets from him. A case was registered and " \
         "the investigation goes on, the station officer said, adding that the drive against dealers would continue in the whole district"


@pytest.mark.parametrize("title, body", [
    ("Oil tanker overturns at toll plaza", LONG),
    ("Tanker overturns at toll plaza, road shut", LONG),
    ("Oil tanker overturns at toll plaza, 1 hurt", LONG + ". One person was hurt, police said later."),  # another figure on the same day
    ("Oil tanker overturns at toll plaza", SPILL),  # the short report that came first, or the printed one that was cut
])
def test_a_source_that_publishes_a_report_again_matches_itself(title, body):
    first = "geo", "Oil tanker overturns at toll plaza", LONG
    assert found(first, ("geo", title, body)) == {(1, 2)} == found(first, ("geo", title, body, TUESDAY))
    assert found(first) == set()


def test_two_reports_of_one_source_in_the_same_words_stay_apart():
    one, other = ARREST.format("Alpha", "the old mill", "two"), ARREST.format("Beta", "the bus stand", "nine")
    assert found(("geo", "Drug dealer arrested", one), ("geo", "Drug dealer arrested", other)) == set()
    assert found(("geo", "Drug dealer arrested", one), ("dawn", "Drug dealer arrested", other)) == {(1, 2)}  # two Sources may differ more


def test_a_shared_headline_does_not_make_two_versions():
    assert found(("geo", "Your stars today", SPILL), ("geo", "Your stars today", LIBRARY, TUESDAY)) == set()


def test_one_text_under_two_unlike_headlines_is_no_version():
    """A page with another report's text by mistake."""
    assert found(("geo", "Oil tanker overturns", LONG), ("geo", "Festival begins in Lahore", LONG)) == set()


@pytest.mark.parametrize("known, day, same", [(True, MONDAY, True), (True, TUESDAY, False), (False, MONDAY, False)])
def test_a_source_changes_a_figure_only_within_a_day_whose_hours_are_known(known, day, same):
    """A toll that rises is an update. Tomorrow's petrol price is news, and so is a second arrest in a printed paper."""
    body = LONG + ". The count stood at {} hurt, 12 vehicles and 40 rescuers at the end of the day."
    first = "geo", "Tanker overturns at toll plaza", body.format(3), MONDAY, known
    assert found(first, ("geo", "Tanker overturns at toll plaza", body.format(5), day, known)) == ({(1, 2)} if same else set())


def test_two_dates_in_the_headline_are_two_reports():
    """Even where the text itself wasn't changed."""
    gold = "Gold price in the city today, {} December 2026"
    assert found(("geo", gold.format(28), LONG), ("geo", gold.format(29), LONG, TUESDAY)) == set()


@pytest.mark.parametrize("one, other", [("on Monday", "on Tuesday"), ("until 28 December", "until December 29th")])
def test_reports_of_two_days_that_each_name_their_own_stay_apart(one, other):
    """A forecast without a figure, or a price that didn't move."""
    first, text = ("geo", "Dry weather forecast", f"{LONG}. It stays dry {one}, they said"), f"{LONG}. It stays dry {other}, they said"
    assert found(first, ("geo", "Dry weather forecast", text, TUESDAY)) == set()
    assert found(first, ("geo", "Dry weather forecast", text)) == {(1, 2)}  # corrected on the same day
    assert found(first, ("geo", "Dry weather forecast", f"{first[2]}. It was colder {other}", TUESDAY)) == {(1, 2)}  # it names both


def test_days_are_read_in_urdu_too():
    text = "محکمہ موسمیات نے کہا کہ جمعرات ۲۸ دسمبر کو موسم خشک رہے گا"
    got = similar.signature("موسم", text, "ur", WEIGHTS[0])
    assert got.weekdays == set(similar.words("جمعرات", "ur")) and got.dates == {(28, *similar.words("دسمبر", "ur"))}


@pytest.mark.parametrize("together", ["پیر9نومبر", "پیر 9نومبر", "پیر ۹نومبر"])
def test_a_day_written_together_with_its_figure_is_read(together):
    got = similar.signature(f"آج بروز {together} پیٹرول کی قیمت", "", "ur", WEIGHTS[0])
    assert got.weekdays == set(similar.words("پیر", "ur")) and got.dates == {(9, *similar.words("نومبر", "ur"))}


def test_where_prices_are_words_a_source_has_versions_only_within_a_day():
    first, again = ("geo", "Fuel prices cut", LONG), ("geo", "Fuel prices cut", LONG, TUESDAY)
    assert found(first, again) == {(1, 2)} and found(first, again, one_day=True) == set()
    assert found(first, first, one_day=True) == {(1, 2)} == found(first, ("dawn", *again[1:]), one_day=True)
    assert "ps" in similar.ONE_DAY


def test_a_shared_headline_helps_but_is_not_enough():
    half = SPILL[:len(SPILL) // 2] + LIBRARY[len(LIBRARY) // 2:]
    assert found(("geo", "Oil tanker overturns", SPILL), ("dawn", "Traffic update", half)) == set()
    assert found(("geo", "Oil tanker overturns", SPILL), ("dawn", "Oil tanker overturns", half)) == {(1, 2)}
    assert found(("geo", "Oil tanker overturns", SPILL), ("dawn", "Oil tanker overturns", LIBRARY)) == set()


def test_scores_that_are_low_for_the_whole_language_are_raised_but_a_headline_is_still_not_enough():
    half = SPILL[:len(SPILL) // 2] + LIBRARY[len(LIBRARY) // 2:]
    assert found(("geo", "Oil tanker overturns", SPILL), ("dawn", "Traffic update", half)) == set()
    assert found(("geo", "Oil tanker overturns", SPILL), ("dawn", "Traffic update", half), full=0.6) == {(1, 2)}
    assert found(("geo", "Oil tanker overturns", SPILL), ("dawn", "Oil tanker overturns", LIBRARY), full=0.6) == set()


def test_price_reports_with_other_figures_do_not_match():
    monday, copy = PRICES.format("rose", "1,800", "391,300", "335,476"), PRICES.format("increased", "1,800", "391,300", "335,476")
    tuesday = PRICES.format("rose", "2,500", "393,800", "337,620")
    assert found(("geo", "Gold rises", monday), ("dawn", "Gold rises", copy), ("app", "Gold rises", tuesday)) == {(1, 2)}


def test_very_short_texts_never_match():
    assert found(("geo", "Watch the video", "Watch the video here"), ("dawn", "Watch the video", "Watch the video here")) == set()


@pytest.mark.parametrize("lang, one, other", [
    ("sd", "هن شهر ۾ ٻه ماڻهو ۽ 3 ٻار رهن ٿا", "ھن شھر ۾ ٻہ ماڻھو ۽ ۳ ٻار رھن ٿـا"),
    ("ps", "دې ښار کې وسله وال ۱۲ کسان نیولي دي", "دی ښار کی وسله\u200cوال 12 کسان نيولې دے"),
])
def test_two_spellings_of_a_word_are_one(lang, one, other):
    assert similar.words(one, lang) == similar.words(other, lang)
    assert similar.words(one, "ur") != similar.words(other, "ur")  # English and Urdu stay as they were compared


def test_the_figures_of_a_price_report_are_read_in_any_digits():
    figures = [similar.signature("", text, "sd", WEIGHTS[0]).numbers for text in ("2026 ۾ 25 مان 40 رپيا", "۲۰۲۶ ۾ ۲۵ مان ٤٠ رپيا")]
    assert figures == [{"25", "40"}] * 2


def test_everyone_in_an_entry_matches_everyone_else():
    sources, age = {1: "geo", 2: "dawn", 3: "app", 4: "geo"}, {n: n for n in range(1, 5)}
    chain = {(1, 2): 0.9, (2, 3): 0.8}
    assert similar.entries(chain, sources, age) == {1: 1, 2: 1}  # 3 matches only one of them
    assert similar.entries(chain | {(1, 3): 0.76}, sources, age) == {1: 1, 2: 1, 3: 1}
    assert similar.entries({(1, 2): 0.8, (2, 4): 0.9}, sources, age) == {2: 2, 4: 2}  # one report per Source: the closer one


def test_versions_stay_together_and_bring_the_other_sources_along():
    sources, age = {1: "geo", 2: "geo", 3: "dawn", 4: "app"}, {1: 1, 2: 4, 3: 2, 4: 3}
    assert similar.entries({(1, 2): 1.2}, sources, age) == {1: 1, 2: 1}
    assert similar.entries({(1, 2): 0.6, (1, 3): 0.9}, sources, age) == {1: 1, 2: 1, 3: 1}  # Dawn printed the first version
    split = {(1, 2): 1.2, (1, 3): 0.9, (2, 4): 0.8}
    assert similar.entries(split, sources, age) == {1: 1, 2: 1, 3: 1}  # APP's matches Geo's but not Dawn's
    assert set(similar.entries(split | {(3, 4): 0.76}, sources, age)) == {1, 2, 3, 4}


def test_every_version_matches_the_newest():
    """A page that is published again all day: each matches the next, and the first no longer the last."""
    sources, age = dict.fromkeys(range(1, 6), "geo"), {n: 10 - n for n in range(1, 6)}  # the newest arrived first
    live = [(1, 2), (2, 3), (3, 4), (4, 5), (1, 3)]
    assert similar.versions(live, sources, age) == {1: [1, 2, 3], 2: [1, 2, 3], 3: [1, 2, 3], 4: [4, 5], 5: [4, 5]}
    assert similar.entries(dict.fromkeys(live, 1.3), sources, age) == {1: 1, 2: 1, 3: 1, 4: 4, 5: 4}


def test_a_group_holds_whatever_pairs_connect():
    assert similar.copy_groups([(5, 6), (2, 3), (3, 5), (8, 9), (2, 5)]) == {2: 2, 3: 2, 5: 2, 6: 2, 8: 8, 9: 8}


def stored_groups(conn):
    """{Article id: group id}, after a check that each is what the stored pairs say: no more and no less."""
    groups = dict(conn.execute("select id, copy_group from articles where copy_group is not null").fetchall())
    assert groups == similar.copy_groups(conn.execute("select a, b from similar_pairs").fetchall())
    return groups


@pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
class TestInTheDatabase:
    @pytest.fixture
    def db(self, conn, tmp_path, monkeypatch):  # noqa: F811
        monkeypatch.setattr(similar, "today", lambda: date(2026, 12, 28))
        np.save(tmp_path / "weights.npy", WEIGHTS)
        conn.execute("insert into sources (id, name, lang) values ('dawn', 'Dawn', 'en'), ('app', 'APP', 'en')")
        np.save(tmp_path / "sindhi.npy", WEIGHTS[:1])
        files = {"en": (tmp_path / "weights.npy", 0), "ur": (tmp_path / "weights.npy", 1), "sd": (tmp_path / "sindhi.npy", 0)}
        return conn, similar.Similar(files), tmp_path / "articles.jsonl"

    @staticmethod
    def row(source, day, body, title="Tanker"):
        return {**ROW, "url": f"https://x.test/{source}-{day}", "source": source, "title": title, "day_pkt": f"2026-12-{day}",
                "published_at_utc": f"2026-12-{day}T05:00:00+00:00", "fetched_at_utc": f"2026-12-{day}T06:00:00+00:00",
                "body_text": body, "body_sha1": f"{abs(hash(body)):040d}"[:40]}

    @staticmethod
    def update(db, *rows, limit=similar.AT_ONCE):
        """Load the rows, compare until nothing is left, and return (how many were compared, the entries by address)."""
        conn, finder, path = db
        write(path, *rows)
        feed.ingest(conn, str(path), ["geo", "dawn", "app"])
        compared = 0
        with open(path, "rb") as texts:
            while n := finder.update(conn, texts, "2026-12-15", limit=limit):
                compared += n
        stored_groups(conn)
        groups = {}
        for url, entry in conn.execute("select url, entry from articles where entry is not null order by url"):
            groups.setdefault(entry, []).append(url.rsplit("/", 1)[1])
        return compared, sorted(groups.values())

    def test_entries_follow_the_articles(self, db):
        geo, dawn, app = self.row("geo", 27, SPILL), self.row("dawn", 28, SPILL), self.row("app", 28, LIBRARY)
        assert self.update(db, geo, dawn, app) == (3, [["dawn-28", "geo-27"]])
        assert self.update(db, geo, dawn, app) == (0, [["dawn-28", "geo-27"]])
        changed = self.row("dawn", 28, LIBRARY)
        assert self.update(db, geo, changed, app) == (1, [["app-28", "dawn-28"]])
        assert self.update(db, geo, dawn, app, self.row("app", 28, SPILL)) == (2, [["app-28", "dawn-28", "geo-27"]])
        assert self.update(db, {**geo, "gate": "too short"}, dawn, app)[1] == []  # app went back to its own story as well

    def test_an_entry_does_not_keep_the_name_of_an_article_that_went(self, db):
        rows = geo, dawn, app = [self.row(source, 28, SPILL) for source in ("geo", "dawn", "app")]
        assert self.update(db, *rows)[1] == [["app-28", "dawn-28", "geo-28"]]
        assert self.update(db, geo, dawn, app, {**geo, "gate": "empty"}) == (2, [["app-28", "dawn-28"]])
        gone = db[0].execute("select 1 from articles a where not exists (select 1 from articles where id = a.entry)")
        assert not gone.fetchone()
        assert self.update(db, geo, dawn, app, {**geo, "gate": "empty"}, {**dawn, "gate": "empty"}) == (1, [])

    def test_a_copy_shares_the_group_also_when_it_is_in_another_entry(self, db):
        """A chain over four days: each matches only the days beside it."""
        conn = db[0]
        chain = [self.row(source, day, SPILL) for source, day in (("geo", 25), ("dawn", 26), ("app", 27), ("geo", 28))]

        def groups():
            out = {}
            for name, group in conn.execute("select split_part(url, '/', 4), copy_group from articles where copy_group is not null order by day"):
                out.setdefault(group, []).append(name)
            return sorted(out.values())
        assert len(self.update(db, *chain)[1]) == 2 and groups() == [["geo-25", "dawn-26", "app-27", "geo-28"]]
        first, bridge, *rest = chain
        assert self.update(db, first, self.row("dawn", 26, LIBRARY), *rest)[0] == 1 and groups() == [["app-27", "geo-28"]]
        assert self.update(db, *chain)[0] == 1 and len(groups()) == 1
        assert self.update(db, *chain, {**first, "gate": "empty"})[0] == 1 and groups() == [["dawn-26", "app-27", "geo-28"]]  # its number was the group's
        self.update(db, *chain, {**first, "gate": "empty"}, {**rest[0], "gate": "empty"})
        assert groups() == []

    def test_articles_compared_before_there_were_groups_get_theirs_once(self, db):
        conn = db[0]
        self.update(db, *[self.row(source, day, SPILL) for source, day in (("geo", 25), ("dawn", 26), ("app", 27))], self.row("app", 25, LIBRARY))
        want = stored_groups(conn)
        assert len(want) == 3 and similar.group_all(conn) == 0
        conn.execute("update articles set copy_group = null")
        assert similar.group_all(conn) == 3 and stored_groups(conn) == want
        conn.execute("update articles set copy_group = 7 where source = 'app'")  # as an older worker could leave it
        assert similar.group_all(conn) == 2 and stored_groups(conn) == want

    def test_text_we_cannot_read_does_not_hold_up_the_rest(self, db):
        conn, finder, path = db
        write(path, self.row("geo", 27, SPILL), self.row("dawn", 28, SPILL))
        feed.ingest(conn, str(path), ["geo", "dawn", "app"])
        move = "update articles set text_offset = text_offset + %s where source = 'dawn'"
        conn.execute(move, (1,))
        with open(path, "rb") as texts:
            assert [finder.update(conn, texts, "2026-12-15", limit=1) for _ in range(4)] == [0, 1, 0, 0]
            conn.execute(move, (-1,))  # as loading the file again does
            assert finder.update(conn, texts, "2026-12-15", limit=1) == 1
        assert conn.execute("select count(distinct entry), count(entry) from articles").fetchone() == (1, 2)

    def test_an_article_that_changes_while_we_compare_is_compared_again(self, db, monkeypatch):
        conn, finder, path = db
        write(path, self.row("geo", 28, SPILL))
        feed.ingest(conn, str(path), ["geo", "dawn", "app"])
        read = finder.signature

        def change(*args):
            with psycopg.connect(URL, autocommit=True) as other:
                other.execute("update articles set title = 'Corrected'")
            return read(*args)
        with open(path, "rb") as texts:
            monkeypatch.setattr(finder, "signature", change)
            assert finder.update(conn, texts, "2026-12-15") == 1
            monkeypatch.undo()
            assert [finder.update(conn, texts, "2026-12-15") for _ in range(2)] == [1, 0]

    def test_of_the_older_days_the_one_with_the_most_waiting_comes_first(self, db):
        conn, finder, path = db
        write(path, self.row("geo", 24, SPILL), *[self.row(source, 21, SPILL) for source in ("geo", "dawn", "app")])
        feed.ingest(conn, str(path), ["geo", "dawn", "app"])
        with open(path, "rb") as texts:
            assert [finder.update(conn, texts, "2026-12-15") for _ in range(3)] == [3, 1, 0]
            conn.execute("update articles set compared = null")
            assert [finder.update(conn, texts, "2026-12-15", shown="2026-12-24") for _ in range(3)] == [1, 3, 0]  # first what is on the site

    def test_of_the_older_days_one_is_compared_at_a_time(self, db):
        conn, finder, path = db
        write(path, *[self.row(source, day, SPILL) for source in ("geo", "dawn") for day in (22, 24, 26, 27, 28)])
        feed.ingest(conn, str(path), ["geo", "dawn", "app"])
        done = "select array_agg(distinct extract(day from day)::int) from articles where compared is not null"
        with open(path, "rb") as texts:
            assert finder.update(conn, texts, "2026-12-23") == 8 and conn.execute(done).fetchone() == ([24, 26, 27, 28],)
            assert finder.update(conn, texts, "2026-12-23") == 0  # the 22nd is before the days we look at
            assert finder.update(conn, texts, "2026-12-15") == 2 and conn.execute(done).fetchone() == ([22, 24, 26, 27, 28],)

    def test_months_left_out_are_not_compared(self, db):
        conn, finder, path = db
        write(path, *[self.row(source, 22, SPILL) for source in ("geo", "dawn")])
        feed.ingest(conn, str(path), ["geo", "dawn", "app"])
        with open(path, "rb") as texts:
            assert [finder.update(conn, texts, "2026-12-15", later) for later in (["2026-12"], ["2026-11"])] == [0, 2]

    def again(self, source, day, hour, body=SPILL, title="Oil tanker overturns at toll plaza", known=True):
        """One of several versions, each at an address of its own."""
        minute = "05" if known else "00"  # midnight means that no hour is known
        when = f"2026-12-{day}T{hour:02}:{minute}:00+05:00"
        return {**self.row(source, day, body, title), "url": f"https://x.test/{source}-{day}-{hour}", "published_at_utc": when,
                "fetched_at_utc": "2026-12-28T20:00:00+00:00"}

    def test_a_report_published_again_is_one_entry_with_the_other_sources(self, db):
        rows = self.again("geo", 28, 11), self.again("geo", 28, 12, SPILL + ", police said."), self.again("dawn", 28, 13)
        assert self.update(db, *rows) == (3, [["dawn-28-13", "geo-28-11", "geo-28-12"]])
        assert self.update(db, *rows, {**rows[0], "gate": "empty"})[1] == [["dawn-28-13", "geo-28-12"]]

    def test_another_time_alone_is_compared_again(self, db):
        """It says which version is the newest."""
        rows = self.again("geo", 28, 9), self.again("geo", 28, 11)
        later = {**rows[0], "published_at_utc": "2026-12-28T12:05:00+05:00"}
        assert [self.update(db, *rows, *more) for more in ((), (later,), (later,))] == [(n, [["geo-28-11", "geo-28-9"]]) for n in (2, 1, 0)]

    def test_a_text_changed_at_its_own_address_joins_and_leaves(self, db):
        first, second = self.again("geo", 28, 9), self.again("geo", 28, 10)
        other = {**second, **{key: self.again("geo", 28, 10, LIBRARY, "Library")[key] for key in ("title", "body_text", "body_sha1")}}
        assert self.update(db, first, other) == (2, [])
        assert self.update(db, first, second) == (1, [["geo-28-10", "geo-28-9"]])
        assert self.update(db, first, other) == (1, [])

    def test_versions_end_up_the_same_in_whatever_order_they_arrive(self, db):
        """The archive can bring the first version last. Two have the same day and no hour, so only the address tells them apart."""
        conn, finder, _ = db
        rows = [self.again("geo", 26, 9), self.again("geo", 27, 0), {**self.again("geo", 27, 0), "url": "https://x.test/geo-27-b"},
                self.again("geo", 28, 9), self.again("dawn", 28, 8)]
        wants = set()
        for order in itertools.permutations(rows):
            conn.execute("truncate articles restart identity cascade; truncate feed")
            finder.remembered.clear()
            for n in range(1, len(order) + 1):
                got = self.update(db, *order[:n], limit=1)[1]
            wants.add(str(got))
            assert len(set(stored_groups(conn).values())) == 1
        assert wants == {str([["dawn-28-8", "geo-27-0", "geo-27-b", "geo-28-9"]])}  # the first is two days before the newest

    def test_two_days_apart_is_too_far(self, db):
        assert self.update(db, self.row("geo", 26, SPILL), self.row("dawn", 28, SPILL)) == (2, [])

    def test_articles_that_arrive_one_by_one_end_up_as_if_they_came_together(self, db):
        conn, finder, _ = db
        rows = [self.row("geo", 26, SPILL), self.row("dawn", 27, SPILL), self.row("app", 28, SPILL, "Spill"), self.row("geo", 28, SPILL)]
        for order in itertools.permutations(rows):
            conn.execute("truncate articles restart identity cascade; truncate feed")
            finder.remembered.clear()
            for n in range(1, len(order) + 1):
                got = self.update(db, *order[:n], limit=1)[1]
            conn.execute("truncate similar_pairs; update articles set entry = null, copy_group = null, compared = null")
            assert got == self.update(db, *order)[1] != []
            assert len(set(stored_groups(conn).values())) == 1

    def test_a_new_rule_or_file_compares_its_language_again_and_no_other(self, db, monkeypatch):
        conn, finder, path = db
        rows = self.row("geo", 27, SPILL), self.row("dawn", 28, SPILL), *[{**self.row(source, 27, SPILL), "lang": "sd", "url": f"https://x.test/sd-{source}"}
                                                                          for source in ("geo", "dawn", "app")]
        want = [["dawn-28", "geo-27"], ["sd-app", "sd-dawn", "sd-geo"]]
        assert self.update(db, *rows) == (5, want)
        files = {"en": (path.with_name("weights.npy"), 0), "sd": (path.with_name("sindhi.npy"), 0)}
        np.save(files["sd"][0], WEIGHTS[:1] * 2)
        assert self.update((conn, similar.Similar(files), path), *rows) == (3, want)
        monkeypatch.setitem(similar.RULE, "en", "next")
        assert self.update((conn, similar.Similar(files), path), *rows) == (2, want)

    def test_scores_in_pashto_are_raised(self, db):
        conn, _, path = db
        half = SPILL[:len(SPILL) // 2] + LIBRARY[len(LIBRARY) // 2:]
        rows = [{**self.row(source, 28, body, title), "lang": lang, "url": f"https://x.test/{lang}-{source}"} for lang in ("en", "ps")
                for source, title, body in (("geo", "Oil tanker overturns", SPILL), ("dawn", "Traffic update", half))]
        finder = similar.Similar({lang: (path.with_name("weights.npy"), 0) for lang in ("en", "ps")})
        assert self.update((conn, finder, path), *rows) == (4, [["ps-dawn", "ps-geo"]])

    def test_a_language_without_word_weights_is_loaded_and_left_alone(self, db):
        conn, _, path = db
        conn.execute("update sources set lang = 'bal' where id = 'app'")
        rows = self.row("geo", 28, SPILL), self.row("dawn", 28, SPILL), {**self.row("app", 28, SPILL), "lang": "bal"}
        assert self.update(db, *rows) == (2, [["dawn-28", "geo-28"]])
        conn.execute("insert into runs (id, config) values ('r', '{}')")
        run.redisplay(conn, UNITS, {"en": "none"})
        with open(path, "rb") as texts:
            assert run.process(conn, {"en": lambda *article: result("T")}, UNITS, {"en": "r"}, texts) == (2, 0)

    def test_a_copy_that_nobody_looks_at_yet_is_none(self, db):
        """One from a month that is left out, or from before the first day, would keep an Article out of the search for good."""
        conn, finder, path = db
        before, after = {**self.row("geo", "01", SPILL), "day_pkt": "2026-11-30"}, self.row("dawn", "01", SPILL)
        write(path, before, after)
        feed.ingest(conn, str(path), ["geo", "dawn"])
        with open(path, "rb") as texts:
            for since, later in (("2026-11-01", ["2026-11"]), ("2026-12-01", [])):
                assert finder.update(conn, texts, since, later) == 1 and stored_groups(conn) == {}
                conn.execute("update articles set compared = null")
            assert finder.update(conn, texts, "2026-11-01", ["2026-11"]) == 1
            assert finder.update(conn, texts, "2026-11-01") == 1 and len(stored_groups(conn)) == 2  # its month is read now

    def test_the_worker_compares_the_days_on_the_site_first_and_leaves_out_the_months_for_later(self, db, monkeypatch):
        conn, finder, path = db
        rows = [self.row(source, day, SPILL) for source, day in (("geo", 18), ("dawn", 18), ("geo", 24))]
        write(path, *rows, {**self.row("app", 24, SPILL), "day_pkt": "2026-11-24"})
        feed.ingest(conn, str(path), ["geo", "dawn", "app"])
        for name, value in (("PROCESS_SINCE", "2026-11-01"), ("PROCESS_LATER", ["2026-11"]), ("SHOWN_SINCE", "2026-12-20")):
            monkeypatch.setattr(run, name, value)
        assert [run.compare(conn, finder, path) for _ in range(3)] == [1, 2, 0]

    def test_a_fault_does_not_stop_the_worker(self, db, capsys):
        class Broken:
            def update(self, conn, *_):
                conn.execute("select 1 / 0")
        conn, _, path = db
        write(path)
        assert run.compare(conn, Broken(), path) == 0 and "DivisionByZero" in capsys.readouterr().out
        assert conn.execute("select 1").fetchone() == (1,)
