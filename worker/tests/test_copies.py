"""A tehsil never shows a copy of a sensitive report, whatever happens first. The texts are invented."""
import itertools
from datetime import date

import numpy as np
import psycopg
import pytest
import test_similar
from test_feed_db import DISTRICT, LARGER, SUREST, TOWN, URL, add_areas, conn, result, start, write  # noqa: F401 (two are fixtures)
from test_similar import LIBRARY, SPILL, WEIGHTS
from test_worker import UNITS

from naaas import evidence, feed, hide, placement, run, similar

pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
TELLS = "A child was hurt"  # a headline that is marked, beside one that isn't
HARMLESS = "Tanker overturns"
WITH_TEHSILS = {**UNITS, **{f"{DISTRICT}.00{n}": {"level": 4, "parent": DISTRICT} for n in (1, 2)}}
ON = {"en": {"levels": {**LARGER, "4": SUREST}}}


def article(source, day, title=HARMLESS, body=SPILL, **changes):
    return {**test_similar.TestInTheDatabase.row(source, day, body, title), **changes}


class Worker:
    """The real steps of the worker. After each it checks what a reader sees."""

    def __init__(self, conn, start, tmp_path):  # noqa: F811
        self.conn, self.begin, self.path = conn, start, tmp_path / "articles.jsonl"
        self.files = {"en": (tmp_path / "weights.npy", 0)}
        self.finder = similar.Similar(self.files)
        self.rows = []
        self.path.touch()

    def places(self):
        return dict(self.conn.execute("select split_part(url, '/', 4), shown_id from articles where processed").fetchall())

    def at(self):
        """What is shown at the tehsil. Checked against the rule, worked out here from the pairs themselves."""
        told = {i: (name, own, held is False and compared not in (None, similar.UNREADABLE)) for i, name, own, held, compared in self.conn.execute(
            "select a.id, split_part(a.url, '/', 4), e.shown_id, a.held, a.compared from articles a left join extractions e on e.article_id = a.id")}
        marked = {i for i, held in self.conn.execute("select id, held from articles") if held is not False}
        groups = similar.copy_groups(self.conn.execute("select a, b from similar_pairs").fetchall())
        bad = {groups[i] for i in marked if i in groups}
        want = {name: DISTRICT if own == TOWN and not (fine and groups.get(i) not in bad) else own for i, (name, own, fine) in told.items() if own}
        assert self.places() == want
        return {name for name, area in want.items() if area == TOWN}

    def load(self, *rows):
        self.rows += rows
        write(self.path, *self.rows)
        while feed.ingest(self.conn, str(self.path), ["geo", "dawn", "app"]) != (0, 0):
            pass
        return self.at()

    def compare(self):
        with open(self.path, "rb") as texts:
            while self.finder.update(self.conn, texts, "2026-12-15"):
                self.at()
        return self.at()

    def process(self, run_id="r", extract=None):
        extract = extract or (lambda source, lang, title, *rest: {**result(title), "place_options": [[TOWN, 0.9], ["UNPLACED", 0.1]]})
        with open(self.path, "rb") as texts:
            while run.process(self.conn, {"en": extract}, WITH_TEHSILS, {"en": run_id}, texts) != (0, 0):
                self.at()
        return self.at()

    def restart(self):
        self.begin(WITH_TEHSILS)
        run.redisplay(self.conn, WITH_TEHSILS, {"en": "r"}, ON)
        return self.at()

    def reread(self):
        below = run.START
        with open(self.path, "rb") as texts:
            while below := run.reread(self.conn, WITH_TEHSILS, {"en": "r"}, texts, below):
                self.at()
        return self.at()

    def all(self, *rows):
        self.load(*rows), self.compare()
        return self.process()

    def versions(self):
        """Which version of each row the database holds: another one if anything was written."""
        return self.conn.execute("select id, a.xmin::text, e.xmin::text from articles a join extractions e on e.article_id = id order by id").fetchall()


@pytest.fixture
def worker(conn, start, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(similar, "today", lambda: date(2026, 12, 28))
    monkeypatch.setattr(run, "PROCESS_SINCE", "2026-12-15")
    np.save(tmp_path / "weights.npy", WEIGHTS)
    conn.execute("insert into sources (id, name, lang) values ('dawn', 'Dawn', 'en'), ('app', 'APP', 'en')")
    conn.execute("insert into runs (id, config) values ('r', '{}'), ('next', '{}')")
    add_areas(conn, WITH_TEHSILS)
    words(monkeypatch, "1", "child")
    worker = Worker(conn, start, tmp_path)
    worker.restart()
    return worker


def words(monkeypatch, version, *telling):
    monkeypatch.setattr(evidence, "WORDS", {**evidence.WORDS, "en": version})
    monkeypatch.setattr(evidence, "read", lambda source, lang, title, *rest: (TOWN, any(word in title for word in telling)))


MARKED, COPY = article("geo", 27, TELLS), article("dawn", 28)


def test_the_marked_one_is_there_first(worker):
    assert worker.all(MARKED) == set()
    assert worker.all(COPY) == set()


def test_the_marked_one_comes_later(worker):
    assert worker.all(COPY) == {"dawn-28"}
    assert worker.load(MARKED) == {"dawn-28"}  # nobody can know yet
    assert worker.compare() == set()  # not checked yet
    assert worker.process() == set()


def test_a_copy_that_is_not_marked_changes_nothing_once_it_is_checked(worker):
    worker.all(COPY)
    worker.load(article("geo", 27))
    assert worker.compare() == set() and worker.process() == {"dawn-28", "geo-27"}


def test_an_article_waits_at_its_district_until_it_was_compared(worker):
    worker.load(COPY, MARKED)
    assert worker.process() == set()
    assert worker.compare() == set()
    worker.load(article("app", 28, body=LIBRARY))
    assert worker.process() == set() and worker.places()["app-28"] == DISTRICT
    assert worker.compare() == {"app-28"}


def test_an_earlier_version_of_a_marked_report_is_held_too(worker):
    """The Source's own update says what its first version left out."""
    first, update = article("geo", 28), article("geo", 28, "Tanker overturns, " + TELLS.lower(), url="https://x.test/geo-28-update")
    assert worker.all(first) == {"geo-28"}
    assert worker.all(update) == set()


def test_a_copy_of_a_copy_counts(worker):
    chain = article("geo", 25), article("dawn", 26), article("app", 27, TELLS)
    assert worker.all(*chain) == set()


@pytest.mark.parametrize("change", ["other text", "gone"])
def test_a_pair_that_goes_frees_what_it_held(worker, change):
    first, bridge, marked = article("geo", 25), article("dawn", 26), article("app", 27, TELLS)
    worker.all(first, bridge, marked)
    assert worker.all(article("dawn", 26, body=LIBRARY) if change == "other text" else {**bridge, "gate": "empty"}) == (
        {"geo-25", "dawn-26"} if change == "other text" else {"geo-25"})
    assert worker.all(bridge) == set()
    assert worker.all({**marked, "gate": "empty"}) == {"geo-25", "dawn-26"}


def test_a_copy_that_is_corrected_takes_the_others_with_it_at_once(worker):
    assert worker.all(COPY, article("geo", 27)) == {"dawn-28", "geo-27"}
    assert worker.load(MARKED) == set()  # its new headline wasn't checked yet
    worker.compare()
    assert worker.process() == set()
    assert worker.load(article("geo", 27)) == set() and worker.compare() == set() and worker.process() == {"dawn-28", "geo-27"}


def test_new_words_hold_the_copies_too_and_let_them_go(worker, monkeypatch):
    alone = article("app", 28, body=LIBRARY)
    assert worker.all(MARKED, COPY, alone) == {"app-28"}
    words(monkeypatch, "2", "Tanker")
    assert worker.restart() == set()  # no text was looked at with these
    assert worker.reread() == set()
    words(monkeypatch, "3", "nothing")
    assert worker.restart() == set() and worker.reread() == {"geo-27", "dawn-28", "app-28"}
    words(monkeypatch, "4", "child")
    worker.restart()
    assert worker.reread() == {"app-28"}


def test_a_start_writes_nothing_and_nor_does_a_minute_without_news(worker):
    worker.all(MARKED, COPY, article("app", 28, body=LIBRARY))
    before = worker.versions()
    for step in (worker.restart, worker.compare, worker.process, worker.reread, worker.load, worker.restart):
        assert step() == {"app-28"} and worker.versions() == before


def test_a_start_mends_what_an_older_worker_left(worker):
    assert worker.all(MARKED, COPY, article("app", 28, body=LIBRARY)) == {"app-28"}
    worker.conn.execute("update articles a set copy_group = null, shown_id = e.shown_id from extractions e where e.article_id = a.id")
    assert worker.restart() == {"app-28"}


def test_another_rule_of_comparing_or_other_models_move_nothing_on_the_way(worker, monkeypatch):
    assert worker.all(MARKED, COPY, article("app", 28, body=LIBRARY)) == {"app-28"}
    monkeypatch.setitem(similar.RULE, "en", "next")
    worker.finder = similar.Similar(worker.files)
    assert worker.restart() == {"app-28"} and worker.compare() == {"app-28"}
    run.redisplay(worker.conn, WITH_TEHSILS, {"en": "next"}, ON)
    assert worker.at() == {"app-28"} and worker.process("next") == {"app-28"}


def test_a_text_that_could_not_be_compared_stays_at_its_district(worker):
    worker.load(COPY)
    worker.process()
    worker.conn.execute("update articles set text_offset = 7")
    assert worker.compare() == set()
    assert worker.conn.execute("select compared, held from articles").fetchone() == (similar.UNREADABLE, False)


def test_every_order_ends_the_same(worker):
    """Two that hold the third, one step at a time, with a restart anywhere. at() checks the rule after each step."""
    rows = article("geo", 25), article("dawn", 26), article("app", 27, TELLS)
    steps = "compare", "process", "restart"
    for order in itertools.permutations(rows):
        for between in itertools.permutations(steps, 2):
            worker.conn.execute("truncate articles restart identity cascade; truncate feed")
            worker.finder.remembered.clear()
            worker.rows = []
            for row, doing in zip(order, (between, between, ("process", "compare"))):
                worker.load(row)
                for step in doing:
                    getattr(worker, step)()
            assert worker.at() == set()


@pytest.mark.parametrize("step", ["load", "compare", "process", "reread", "words", "display"])
def test_a_crash_in_the_middle_of_a_step_leaves_what_was_there(worker, monkeypatch, step):
    """The worker dies after a step's own changes and before their effect on the copies."""
    class Crash(Exception):
        pass

    def crash(*_):
        raise Crash
    rows = MARKED, COPY, article("app", 28, body=LIBRARY)
    worker.all(*rows)
    if step in ("compare", "process"):
        worker.load(article("app", 28, TELLS, LIBRARY))
    elif step in ("reread", "words"):
        words(monkeypatch, "2", "Tanker")
        if step == "reread":
            worker.restart()
    before = worker.versions(), worker.at()
    does = {"load": lambda: worker.load(article("app", 28, TELLS, LIBRARY)), "words": worker.restart,
            "display": lambda: run.switch(worker.conn, WITH_TEHSILS, {"en": "r"}, [["en", 4, None]], ON)}.get(step) or getattr(worker, step)
    with monkeypatch.context() as patch:
        if step == "words":  # the marks come after the groups
            patch.setattr(run, "group_all", lambda conn: 0)
        patch.setattr(placement, "settle", crash)
        with pytest.raises(Crash):
            does()
    assert (worker.versions(), worker.at()) == before
    does()
    worker.at()


def test_what_is_switched_off_by_hand_stays_off(worker, monkeypatch, capsys):
    monkeypatch.setattr(run.redisplay, "__defaults__", (ON,))
    monkeypatch.setattr(run.switch, "__defaults__", (ON,))
    run.keep(worker.conn, "runs", {"en": "r"})
    assert worker.all(MARKED, COPY, article("app", 28, body=LIBRARY)) == {"app-28"}
    hide.main(worker.conn, ["en", "4", "PAK.004"])
    assert worker.at() == worker.restart() == worker.compare() == set()
    assert worker.all(article("app", 28, TELLS, LIBRARY), article("app", 28, body=LIBRARY)) == set()
    hide.main(worker.conn, ["--undo", "en", "4", "PAK.004"])
    assert worker.at() == {"app-28"}


def test_a_row_that_another_worker_holds_is_left_for_the_next_minute(worker):
    """Two workers can each miss what the other is just storing. Waiting for one another could stop both."""
    worker.all(MARKED, COPY)
    worker.conn.execute("update articles set shown_id = %s where source = 'dawn'", (TOWN,))  # as two such steps would leave it
    worker.conn.execute("set lock_timeout = '100ms'")
    with psycopg.connect(URL) as other:
        other.execute("select 1 from articles where source = 'dawn' for update")
        placement.settle(worker.conn)
    assert worker.compare() == set()
