"""Runs against a throwaway database (TEST_DATABASE_URL), never the real one."""
import hashlib
import json
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from importlib import resources
from unittest import mock

import numpy as np
import psycopg
import pytest
from psycopg.types.json import Jsonb
from test_worker import ROW, UNITS

from naaas import evidence, feed, hide, placement, run

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


@pytest.fixture
def conn():
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("drop schema public cascade; create schema public")
        c.execute(resources.files("naaas").joinpath("schema.sql").read_text())
        c.execute("insert into sources (id, name, lang) values ('geo', 'Geo News', 'en')")
        add_areas(c, UNITS)
        run.redisplay(c, UNITS, {"en": "none"})  # as the worker does when it starts
        yield c


def add_areas(conn, units):
    conn.cursor().executemany("insert into areas (id, level, name_en, parent) values (%s, %s, 'x', %s) on conflict do nothing",
                              [(i, u["level"], u["parent"]) for i, u in sorted(units.items()) if i.startswith("PAK")])


def write(path, *rows, tail=b""):
    path.write_bytes(b"".join(json.dumps(r).encode() + b"\n" for r in rows) + tail)


def test_ingest_resumes_waits_for_whole_lines_and_updates_in_place(conn, tmp_path):
    p = tmp_path / "articles.jsonl"
    b = {**ROW, "url": "https://x.test/b", "body_text": "second"}
    partial = json.dumps({**ROW, "url": "https://x.test/c"}).encode()
    write(p, ROW, b, tail=partial)
    assert feed.ingest(conn, str(p), ["geo"]) == (2, 0)
    assert feed.ingest(conn, str(p), ["geo"]) == (0, 0)
    write(p, ROW, b, tail=partial + b"\n" + json.dumps({**ROW, "title": "Changed"}).encode() + b"\n")
    assert feed.ingest(conn, str(p), ["geo"]) == (2, 0)
    rows = conn.execute("select url, title, text_offset, text_length from articles order by url").fetchall()
    assert [(r[0][-1], r[1]) for r in rows] == [("a", "Changed"), ("b", "T"), ("c", "T")]
    with open(p, "rb") as f:
        assert feed.read_body(f, *rows[1][2:], b["url"], b["body_sha1"]) == "second"


def test_a_rebuilt_file_is_loaded_again(conn, tmp_path):
    p = tmp_path / "articles.jsonl"
    write(p, ROW, {**ROW, "url": "https://x.test/b"})
    feed.ingest(conn, str(p), ["geo"])
    write(p, {**ROW, "title": "New"})
    assert feed.ingest(conn, str(p), ["geo"]) == (1, 0)
    assert conn.execute("select title from articles where url = %s", (ROW["url"],)).fetchone()[0] == "New"


def test_a_file_rebuilt_in_another_order_is_noticed_at_any_size(conn, tmp_path):
    p = tmp_path / "articles.jsonl"
    a, b = {**ROW, "body_text": "first", "body_sha1": "a" * 40}, {**ROW, "url": "https://x.test/b", "body_sha1": "b" * 40}
    write(p, a, b)
    feed.ingest(conn, str(p), ["geo"])
    write(p, b, a, {**ROW, "url": "https://x.test/c"})
    assert feed.ingest(conn, str(p), ["geo"]) == (3, 0)
    url, sha1, offset, length = conn.execute(
        "select url, text_sha1, text_offset, text_length from articles where url = %s", (a["url"],)).fetchone()
    with open(p, "rb") as f:
        assert feed.read_body(f, offset, length, url, sha1) == "first"
        with pytest.raises(feed.StaleText):
            feed.read_body(f, 0, length, url, sha1)


def test_rows_that_the_database_cannot_hold_do_not_stop_the_others(conn, tmp_path, capsys):
    p = tmp_path / "articles.jsonl"
    endless = "https://x.test/" + "".join(hashlib.sha1(bytes([i])).hexdigest() for i in range(150))
    write(p, {**ROW, "title": "Rain\0 in Lahore"}, {**ROW, "url": endless}, {**ROW, "url": "https://x.test/b"})
    assert feed.ingest(conn, str(p), ["geo"]) == (2, 1)
    assert feed.ingest(conn, str(p), ["geo"]) == (0, 0)
    assert conn.execute("select title from articles order by url").fetchall() == [("Rain in Lahore",), ("T",)]
    assert "not loaded (ProgramLimitExceeded): 'https://x.test/" in capsys.readouterr().out


def test_a_new_source_brings_in_the_lines_passed_over_before(conn, tmp_path):
    p = tmp_path / "articles.jsonl"
    write(p, ROW, {**ROW, "url": "https://x.test/jang", "source": "jang"})
    assert feed.ingest(conn, str(p), ["geo"]) == (1, 1)
    conn.execute("insert into sources (id, name, lang) values ('jang', 'Jang', 'ur')")
    assert feed.ingest(conn, str(p), ["geo", "jang"]) == (2, 0)
    assert feed.ingest(conn, str(p), ["jang", "geo"]) == (0, 0)


def test_loading_everything_again_writes_only_what_changed(conn, tmp_path):
    p = tmp_path / "articles.jsonl"
    write(p, ROW, {**ROW, "url": "https://x.test/b"})
    feed.ingest(conn, str(p), ["geo"])
    versions = "select url, xmin::text from articles order by url"
    before = conn.execute(versions).fetchall()
    write(p, ROW, {**ROW, "url": "https://x.test/b"}, {**ROW, "url": "https://x.test/c"})
    assert feed.ingest(conn, str(p), ["geo", "dawn"]) == (3, 0)
    assert conn.execute(versions).fetchall()[:2] == before


def test_loading_everything_again_passes_over_old_versions(conn, tmp_path, monkeypatch):
    monkeypatch.setattr(feed, "BATCH", 2)
    p = tmp_path / "articles.jsonl"
    a, b, gone, back = ({**ROW, "url": f"https://x.test/{u}"} for u in ("a", "b", "gone", "back"))
    lines = [{**a, "title": "1"}, {**a, "title": "2"}, b, gone, {**back, "gate": "empty"}, b, {**a, "title": "3"}, back, {**gone, "gate": "empty"}]

    def load(sources, between=lambda: None):
        while feed.ingest(conn, str(p), sources) != (0, 0):
            between()

    def rows():
        return conn.execute("select url, title, xmin::text, id from articles order by url").fetchall()
    write(p, *lines)
    load(["geo"])
    before = rows()
    assert [(url[15:], title) for url, title, *_ in before] == [("a", "3"), ("b", "T"), ("back", "T")]
    load(["geo", "dawn"])
    assert rows() == before
    load(["geo", "jang"], feed.AHEAD.clear)  # as when the worker is started again on the way
    assert rows() == before
    write(p, *lines, tail=b"{broken\n" + json.dumps({**a, "title": "3"}).encode())  # corrected, and a line still being written
    load(["geo", "aaj"])
    assert rows()[0][1:] == before[0][1:]
    load(["geo"], lambda: write(p, *lines[:3], {**b, "title": "New"}, {**ROW, "url": "https://x.test/c"}, tail=b"\n" * 5))  # rebuilt on the way
    assert [(url[15:], title) for url, title, *_ in rows()] == [("a", "2"), ("b", "New"), ("back", "T"), ("c", "T")]


def test_an_article_that_becomes_unusable_is_removed(conn, tmp_path):
    p = tmp_path / "articles.jsonl"
    write(p, ROW)
    feed.ingest(conn, str(p), ["geo"])
    write(p, ROW, {**ROW, "gate": "empty"})
    assert feed.ingest(conn, str(p), ["geo"]) == (0, 1)
    assert conn.execute("select count(*) from articles").fetchone()[0] == 0


def result(title):
    return {"main_id": "UNPLACED", "main_confidence": 1.0, "place_options": [["UNPLACED", 1.0]],
            "event_type": None, "event_confidence": 1.0, "event_options": {"title": title}, "kind": "report", "mentions": [],
            "place_read": None, "text_read": None, "reach": None}


def test_one_bad_article_does_not_stop_the_rest(conn, tmp_path):
    p = tmp_path / "articles.jsonl"
    conn.execute("insert into runs (id, config) values ('r', '{}')")
    write(p, *({**ROW, "url": f"https://x.test/{i}", "title": f"T{i}"} for i in range(4)))
    feed.ingest(conn, str(p), ["geo"])
    seen = []

    def extract(source, lang, title, body, dateline, last):
        seen.append(title)
        if title == "T1":
            raise RuntimeError("bad input")
        return result(title)

    with open(p, "rb") as f:
        assert run.process(conn, {"en": extract}, UNITS, {"en": "r"}, f) == (3, 1)
        assert run.process(conn, {"en": extract}, UNITS, {"en": "r"}, f) == (0, 0)  # the bad one is not picked again
        assert len(seen) == 4
        conn.execute("update articles set title = 'New' where title = 'T2'")
        assert run.process(conn, {"en": extract}, UNITS, {"en": "r"}, f) == (1, 0) and seen[-1] == "New"  # a new headline is a new input
        conn.execute("insert into runs (id, config) values ('r2', '{}')")
        assert run.process(conn, {"en": extract}, UNITS, {"en": "r2"}, f) == (3, 1)  # new code or models: try everything again
        for hours, tried in ((23, 0), (2, 1), (0, 0)):  # 23 hours later, 25 hours later, and at once after that
            conn.execute("update failures set failed_at = failed_at - make_interval(hours => %s)", (hours,))
            assert run.process(conn, {"en": extract}, UNITS, {"en": "r2"}, f) == (0, tried)


def test_months_left_out_wait_and_the_newest_day_comes_first(conn, tmp_path, monkeypatch):
    p, read = tmp_path / "articles.jsonl", []
    conn.execute("insert into runs (id, config) values ('r', '{}')")
    write(p, *({**ROW, "url": f"https://x.test/{day}", "title": day, "day_pkt": day} for day in
               ("2026-08-30", "2026-09-30", "2026-10-01", "2026-10-02", "2025-12-31")))
    feed.ingest(conn, str(p), ["geo"])
    monkeypatch.setattr(run, "PROCESS_SINCE", "2026-01-01")
    monkeypatch.setattr(run, "PROCESS_LATER", ["2026-09"])
    monkeypatch.setattr(run, "CLAIM", 1)

    def extract(source, lang, title, body, dateline, last):
        read.append(title)
        return result(title)

    with open(p, "rb") as f:
        while newest := run.newest_waiting(conn, {"en": "r"}):
            assert run.process(conn, {"en": extract}, UNITS, {"en": "r"}, f, newest) == (1, 0) and read[-1] == newest.isoformat()
        assert read == ["2026-10-02", "2026-10-01", "2026-08-30"]
        monkeypatch.setattr(run, "PROCESS_LATER", [])
        assert run.newest_waiting(conn, {"en": "r"}).isoformat() == "2026-09-30"


def test_a_new_run_asks_a_model_again_only_when_it_would_read_something_else(conn, tmp_path, monkeypatch):
    class Model:
        def __init__(self, answer):
            self.version, self.reads, self.answer, self.asked = ["1"], {"links"}, answer, 0

        def __call__(self, *read):
            self.asked += 1
            return self.answer(*read)

    extractor = object.__new__(run.Extractor)
    extractor.gaz = extractor.cfg = None
    extractor.place = Model(lambda title, body, labels: np.array([0.7] + [0.3 / (len(labels) - 1)] * (len(labels) - 1)))
    extractor.text = Model(lambda body: (np.eye(len(run.TextModel.EVENTS))[0], np.eye(len(run.KINDS))[0], None))
    offered = [("PAK.004", "Punjab"), ("UNPLACED", "Unplaced")]
    monkeypatch.setattr(run.candidates, "mentions", lambda *_: [])
    monkeypatch.setattr(run.candidates, "rank", lambda *_: [{"id": "PAK.004", "lead": 1, "body": len(offered)}])
    monkeypatch.setattr(run.candidates, "options", lambda *_: offered)
    conn.execute("insert into event_types values ('terrorism-and-militancy', 'Terrorism and militancy', 0), ('crime', 'Crime', 5)")
    p, runs = tmp_path / "articles.jsonl", iter(range(20))

    def asked(**changes):
        """How often a new run asks the place model and the text model about the Article, which it always stores as its own."""
        write(p, {**ROW, **changes})
        feed.ingest(conn, str(p), ["geo"])
        before, name = (extractor.place.asked, extractor.text.asked), f"r{next(runs)}"
        conn.execute("insert into runs (id, config) values (%s, '{}')", (name,))
        with open(p, "rb") as f:
            assert run.process(conn, {"en": extractor}, UNITS, {"en": name}, f) == (1, 0)
        assert conn.execute("select run_id from articles").fetchone() == (name,)
        return extractor.place.asked - before[0], extractor.text.asked - before[1]

    def stored():
        return conn.execute(f"select {', '.join(run.PLACE_ANSWER + run.TEXT_ANSWER)}, shown_id from extractions").fetchone()
    assert asked() == (1, 1)
    first = stored()
    assert asked() == (0, 0) and stored() == first
    monkeypatch.setattr(run.events, "corrected", lambda options, *_: "crime")  # a rule on top of the answer holds for old answers too
    assert asked() == (0, 0) and conn.execute("select event_type from extractions").fetchone() == ("crime",)
    monkeypatch.setattr(run.events, "corrected", lambda options, *_: max(options, key=options.get))
    assert asked() == (0, 0) and stored() == first
    offered[1] = ("UNPLACED", "Nowhere")
    assert asked() == (1, 0) and stored()[4:] == first[4:]
    offered.append(("PAK.004.005.002", "Lahore, Lahore, Punjab"))
    assert asked() == (1, 0) and conn.execute("select in_body from mentions").fetchone() == (3,)
    extractor.place.version = ["2"]
    assert asked() == (1, 0)
    assert asked(title="Another headline") == (1, 0)
    assert asked(title="Another headline", body_text="another text", body_sha1=hashlib.sha1(b"another text").hexdigest()) == (1, 1)
    monkeypatch.setattr(run, "PIPELINE", "changed")
    assert asked(title="Another headline", body_text="another text", body_sha1=hashlib.sha1(b"another text").hexdigest()) == (1, 1)


def test_a_new_bar_for_the_reach_moves_stored_articles_without_a_model(conn, tmp_path, monkeypatch):
    p, district = tmp_path / "articles.jsonl", "PAK.004.005.002"
    units = {**UNITS, "PAK.004.005.001": {"level": 3, "parent": "PAK.004.005"}}  # a province of one district keeps its news
    reach = {"wide": {"district": 0.05, "province": 0.7, "country": 0.2, "none": 0.05}, "local": {"district": 0.9, "province": 0.1, "country": 0.0, "none": 0.0}, "unknown": None}
    levels = {n: {"which": "all", "cutoff": 0.8, "tested": True} for n in "123"}
    rule = lambda **bar: {"en": {"levels": {**levels, "3": {**levels["3"], **bar}}}}
    conn.execute("insert into runs (id, config) values ('r', '{}')")
    run.redisplay(conn, units, {"en": "r"}, rule())
    write(p, *({**ROW, "url": f"https://x.test/{t}", "title": t} for t in reach))
    feed.ingest(conn, str(p), ["geo"])
    with open(p, "rb") as f:
        assert run.process(conn, {"en": lambda source, lang, title, *_: {**result("T"), "place_options": [[district, 1.0]], "reach": reach[title]}}, units, {"en": "r"}, f) == (3, 0)

    def shown():
        return dict(conn.execute("select title, shown_id from articles"))
    at_first = dict.fromkeys(reach, district)
    assert shown() == at_first and dict(conn.execute("select a.title, e.reach from articles a join extractions e on e.article_id = a.id")) == reach
    monkeypatch.setattr(run, "text_answer", None)  # whoever asked a model now would fail
    assert run.redisplay(conn, units, {"en": "r"}, rule(reach=0.8)) == 1 and shown() == {**at_first, "wide": "PAK.004"}
    monkeypatch.setattr(run, "look", lambda *_: (None, False))
    conn.execute("update extractions set words = 'older'")
    with open(p, "rb") as f:
        run.reread(conn, units, {"en": "r"}, f)  # new words for sensitive reports: the texts are read again
    assert shown() == {**at_first, "wide": "PAK.004"}
    assert run.redisplay(conn, units, {"en": "r"}, rule()) == 1 and shown() == at_first


def test_an_article_carries_its_result(conn, tmp_path):
    """Lists and counts read the copy on the Article, so it must follow whatever happens to the result."""
    def copy():
        return conn.execute("select processed, run_id, shown_id, event_type, held from articles").fetchone()

    def load(name, **changes):
        write(tmp_path / name, {**ROW, **changes})
        feed.ingest(conn, str(tmp_path / name), ["geo"])
    conn.execute("insert into runs values ('r', '{}'), ('r2', '{}'); insert into event_types values ('crime', 'Crime', 0)")
    run.marks_count_by(conn, {"en": "1"})
    load("articles.jsonl")
    assert copy() == (False, None, None, None, None)
    with open(tmp_path / "articles.jsonl", "rb") as f:
        run.process(conn, {"en": lambda *article: result("T")}, UNITS, {"en": "r"}, f)
    assert copy()[:4] == (True, "r", "UNPLACED", None)
    conn.execute("update extractions set shown_id = null, event_type = 'crime', run_id = 'r2', held = true, words = '1'")
    assert copy() == (True, "r2", None, "crime", True)
    run.marks_count_by(conn, {"en": "2"})  # the words changed: the mark says nothing until the text is read again
    assert copy() == (True, "r2", None, "crime", None)
    conn.execute("update extractions set shown_id = null")  # nor does it come back with another change
    assert copy() == (True, "r2", None, "crime", None)
    conn.execute("update extractions set held = false, words = '2'")
    assert copy() == (True, "r2", None, "crime", False)
    load("again.jsonl")  # the same text, from a rebuilt file
    assert copy() == (True, "r2", None, "crime", False)
    load("corrected.jsonl", title="Corrected")
    assert copy() == (True, None, None, "crime", None)  # still listed as before, and waiting for a new result
    conn.execute("update extractions set shown_id = 'UNPLACED'")  # nor does the mark of the earlier headline come back with it
    assert copy() == (True, None, "UNPLACED", "crime", None)
    load("back.jsonl")
    conn.execute("update extractions set shown_id = null")
    assert copy() == (True, "r2", None, "crime", False)
    load("rewritten.jsonl", body_text="Another text.", body_sha1="c" * 40)
    conn.execute("update extractions set shown_id = 'UNPLACED'")  # nor that of the earlier text
    assert copy() == (True, None, "UNPLACED", "crime", None)
    conn.execute("delete from extractions")
    assert copy() == (False, None, None, None, None)


def test_a_text_that_changes_while_its_result_moves_asks_for_a_new_result(conn, tmp_path):
    p = tmp_path / "articles.jsonl"
    conn.execute("insert into runs (id, config) values ('r', '{}')")
    write(p, ROW)
    feed.ingest(conn, str(p), ["geo"])
    with open(p, "rb") as f:
        run.process(conn, {"en": lambda *article: result(article[2])}, UNITS, {"en": "r"}, f)
    assert conn.execute("select run_id from articles").fetchone() == ("r",)
    with psycopg.connect(URL) as loader:
        loader.execute("update articles set title = 'Changed'")
        mover = threading.Thread(target=conn.execute, args=("update extractions set shown_id = 'PAK'",))
        mover.start()
        while not loader.execute("select 1 from pg_locks where not granted").fetchone():
            time.sleep(0.02)
        loader.commit()
        mover.join()
    assert conn.execute("select run_id, shown_id from articles").fetchone() == (None, "PAK")


def test_a_new_rule_waits_for_whoever_changes_articles(conn):
    conn.execute("set lock_timeout = '100ms'")
    for lock in (4800, 4801, 4802):  # the claim, the loader and the comparison
        with psycopg.connect(URL) as other:
            other.execute("select pg_advisory_xact_lock(%s)", (lock,))
            with pytest.raises(psycopg.errors.LockNotAvailable):
                run.switch(conn, UNITS, {"en": "none"}, [["en", 3, None]])


def test_two_workers_claim_different_articles(conn, tmp_path, monkeypatch):
    write(tmp_path / "articles.jsonl", *({**ROW, "url": f"https://x.test/{n}"} for n in range(5)))
    feed.ingest(conn, str(tmp_path / "articles.jsonl"), ["geo"])
    ask = {**run.waiting({"en": "r"}), "claim": 2}
    with psycopg.connect(URL) as one, psycopg.connect(URL) as other:
        first, second, third = ({row[0] for row in c.execute(run.NEXT, ask)} for c in (one, other, other))
        assert len(first) == len(second) == 2 and not first & second and second == third


def test_new_models_for_one_language_leave_the_others_alone(conn, tmp_path):
    p = tmp_path / "articles.jsonl"
    conn.execute("insert into sources (id, name, lang) values ('awaz', 'Awaz', 'sd'); insert into runs (id, config) values ('r', '{}'), ('r2', '{}')")
    write(p, {**ROW, "title": "E"}, {**ROW, "url": "https://x.test/s", "source": "awaz", "lang": "sd", "title": "S"})
    feed.ingest(conn, str(p), ["geo", "awaz"])
    seen = []
    extractors = {lang: lambda source, lang, title, *rest: seen.append((lang, title)) or result(title) for lang in ("en", "sd")}
    with open(p, "rb") as f:
        assert run.process(conn, {"en": extractors["en"]}, UNITS, {"en": "r"}, f) == (1, 0)  # Sindhi has no models yet
        assert run.process(conn, extractors, UNITS, {"en": "r", "sd": "r"}, f) == (1, 0)
        assert run.process(conn, extractors, UNITS, {"en": "r", "sd": "r2"}, f) == (1, 0)
    assert seen == [("en", "E"), ("sd", "S"), ("sd", "S")]
    # Worked through, but its text names no place: listed only, not even Unplaced.
    assert dict(conn.execute("select lang, shown_id from articles where processed").fetchall()) == {"en": "UNPLACED", "sd": None}


def test_translated_headlines_follow_their_file(conn, tmp_path, monkeypatch):
    p, file = tmp_path / "articles.jsonl", tmp_path / "headlines.v1.jsonl"
    monkeypatch.setattr(run, "path", lambda name: str(file))
    write(p, {**ROW, "title": "A"}, {**ROW, "url": "https://x.test/b", "title": "B"})
    feed.ingest(conn, str(p), ["geo"])

    def line(url, title, of):
        return {"url": url, "lang": "pnb", "title": title, "md5": hashlib.md5(of.encode()).hexdigest()}

    def stored():
        return conn.execute("select lang, title from translations order by title").fetchall()

    assert run.load_translations(conn) == {}  # no file
    write(file, line(ROW["url"], "one", "A"), line("https://x.test/b", "two", "an older headline"), line("https://x.test/gone", "x", "x"))
    day = conn.execute("select day from articles limit 1").fetchone()[0].isoformat()
    assert run.load_translations(conn) == {"pnb": {"from": day, "to": day, "articles": 1}} and stored() == [("pnb", "one"), ("pnb", "two")]
    assert run.load_translations(conn) is None
    file.unlink()
    assert run.load_translations(conn) == {} and stored() == []


def test_the_schema_can_be_applied_again_over_data(conn, tmp_path):
    test_one_bad_article_does_not_stop_the_rest(conn, tmp_path)
    conn.execute(resources.files("naaas").joinpath("schema.sql").read_text())
    assert conn.execute("select count(*) from extractions").fetchone()[0] == 3


def test_a_new_display_rule_moves_stored_articles_as_a_fresh_run_would(conn, tmp_path):
    p, district = tmp_path / "articles.jsonl", "PAK.004.005.002"
    options = {"sure": [[district, 0.9], ["PAKISTAN_WIDE", 0.1]], "unsure": [[district, 0.5], ["PAK.004", 0.35], ["UNPLACED", 0.15]],
               "abroad": [["OUTSIDE_PAKISTAN", 0.6], [district, 0.2], ["UNPLACED", 0.2]]}
    conn.execute("insert into runs (id, config) values ('r', '{}')")
    write(p, *({**ROW, "url": f"https://x.test/{t}", "title": t} for t in options))
    feed.ingest(conn, str(p), ["geo"])

    def under(rule):
        def extract(source, lang, title, body, dateline, last):
            return {**result(title), "place_options": options[title]}
        conn.execute("delete from extractions")
        run.redisplay(conn, UNITS, {"en": "none"}, rule)
        with open(p, "rb") as f:
            assert run.process(conn, {"en": extract}, UNITS, {"en": "r"}, f) == (3, 0)
        return shown()

    def shown():
        return dict(conn.execute("select title, shown_id from articles where processed").fetchall())

    lax, strict, province = (
        {"en": {"levels": {str(n): {"which": "all", "cutoff": c, "tested": True} for n in range(1, level + 1)}}} for c, level in ((0.4, 3), (0.8, 3), (0.8, 1)))
    want = {name: under(rule) for name, rule in (("strict", strict), ("province", province), ("lax", lax))}
    assert want["lax"] == {"sure": district, "unsure": district, "abroad": "OUTSIDE_PAKISTAN"}
    assert run.redisplay(conn, UNITS, {"en": "r"}, strict) == 1 and shown() == want["strict"] and want["strict"]["unsure"] == "PAK.004"
    assert run.redisplay(conn, UNITS, {"en": "r"}, strict) is None
    assert run.redisplay(conn, UNITS, {"en": "r"}, province) == 1 and shown() == want["province"] and want["province"]["sure"] == "PAK.004"
    assert run.redisplay(conn, UNITS, {"en": "the next run"}, strict) == 0 and shown() == want["province"]  # so we can go back to run r
    assert run.redisplay(conn, UNITS, {"en": "r"}, lax) == 2 and shown() == want["lax"]


def test_what_the_collector_says_about_a_source_reaches_the_database(conn, tmp_path, monkeypatch):
    now = datetime.now(timezone.utc)
    today = now.astimezone(feed.PAKISTAN).date()
    monkeypatch.setattr(run, "COLLECTOR", str(tmp_path))
    monkeypatch.setattr(run, "SOURCE_KEYS", ["geo", "bol", "dawn", "jang"])
    monkeypatch.setattr(run, "SHOWN_SINCE", (today - timedelta(days=4)).isoformat())
    conn.execute("insert into sources (id, name, lang) values ('bol', 'Bol', 'ur'), ('dawn', 'Dawn', 'en'), ('jang', 'Jang', 'ur')")
    refused = {"blocked_until": now.timestamp() + 3600, "blocked_reason": "block page (HTTP 403)"}
    status = {"updated_utc": now.isoformat(), "sources": {
        "geo": {"db": {"kv": {}}}, "dawn": {"db": {"kv": {}}},
        "bol": {"db": {"kv": refused, "archive_days": {}}}}}  # its archive was never read to the end
    (tmp_path / "coverage").mkdir()
    with open(tmp_path / "coverage" / "coverage_hourly.jsonl", "w") as f:
        for back in range(6, -1, -1):  # from two days before the first one on the site
            for source in ("geo", "bol", "dawn"):
                for hour in range(24):
                    ok = source != "bol" or back not in (0, 1, 5)  # Bol refused us yesterday, and once before the site begins
                    f.write(json.dumps({"hour_pkt": f"{today - timedelta(days=back)} {hour:02}", "source": source,
                                        "counters": {"polls_ok": ok, "poll_listed": 9 * ok, "poll_new": 1}}) + "\n")
    row = ("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1, text_offset,"
           " text_length, time_known) values (%s, %s, 'en', 'T', %s, %s, 'archive', now(), '', 0, 0, %s)")
    conn.execute(row, ("https://x.test/1", "geo", now - timedelta(hours=2), (now - timedelta(hours=2)).astimezone(feed.PAKISTAN).date(), True))
    conn.execute(row, ("https://x.test/2", "dawn", now - timedelta(hours=60), today - timedelta(days=2), True))
    run.update_sources(conn, status)
    run.update_collection_days(conn, status)
    states = dict(conn.execute("select id, state from sources").fetchall())
    assert states == {"geo": "ok", "bol": "blocked", "dawn": "quiet",  # however we found it, a new Article is new
                      "jang": "ok"}  # the collector doesn't follow it yet
    first = dict(conn.execute("select id, first_day from sources").fetchall())
    assert first == {**dict.fromkeys(("geo", "bol", "dawn"), today - timedelta(days=4)), "jang": None}
    assert conn.execute("select source, day from missing_days").fetchall() == [("bol", today - timedelta(days=1))]
    run.update_sources(conn, {**status, "pause_reason": "data_cap"})  # Dawn isn't quiet then: nobody asks it
    assert dict(conn.execute("select id, state from sources").fetchall()) == {"geo": "paused", "bol": "blocked", "dawn": "paused", "jang": "ok"}


@pytest.mark.parametrize("shown, later, starts", [("2026-12-15", ["2026-09", "2026-02"], True), ("2026-10-01", ["2026-09"], True), ("2026-01-01", [], True),
                                                  ("2026-09-30", ["2026-02", "2026-09"], False), ("2026-08-01", ["2026-09", "2026-02"], False)])
def test_the_worker_does_not_start_when_the_site_would_show_a_month_that_is_left_out(monkeypatch, shown, later, starts):
    class Started(Exception):
        pass
    monkeypatch.setattr(run, "SHOWN_SINCE", shown)
    monkeypatch.setattr(run, "PROCESS_LATER", later)
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setattr(run.psycopg, "connect", mock.Mock(side_effect=Started))
    with pytest.raises(Started if starts else SystemExit, match=None if starts else "SHOWN_SINCE is .* 2026-09 is one of the months in PROCESS_LATER"):
        run.main()


def test_map_areas_that_differ_from_the_place_list_stop_the_worker():
    areas = [{"id": i, "name_en": "x", **u} for i, u in UNITS.items()]
    run.check_areas(UNITS, areas)
    with pytest.raises(SystemExit, match="1 areas differ"):
        run.check_areas(UNITS, [*areas[:-1], {**areas[-1], "level": 2}])


def test_a_reader_that_never_finishes_does_not_hold_up_a_start(conn, monkeypatch):
    """Whoever reads after a waiting `alter table` waits too, so one open transaction once took the whole site down."""
    with conn.transaction(), conn.cursor() as cur:
        run.make_tables(cur)
    monkeypatch.setattr(run, "LOCK_WAIT", "50ms")
    with psycopg.connect(URL) as reader:
        reader.execute("select count(*) from areas")
        with conn.transaction(), conn.cursor() as cur:
            run.make_tables(cur)  # nothing changed, nothing to wait for
        conn.execute("update meta set value = '1' where key = 'schema'")
        with pytest.raises(psycopg.errors.LockNotAvailable), conn.transaction(), conn.cursor() as cur:
            run.make_tables(cur)
    with conn.transaction(), conn.cursor() as cur:
        run.make_tables(cur)
    assert conn.execute("select value from meta where key = 'schema'").fetchone()[0] != 1


@pytest.fixture
def start(conn, tmp_path, monkeypatch):
    """What the worker does to the database when it starts, with a made-up run and the areas of these tests."""
    file = tmp_path / "areas.json"
    monkeypatch.setattr(run, "path", lambda name: str(file))
    monkeypatch.setattr(run, "configs", lambda: {"en": ("r", {})})
    monkeypatch.setattr(run, "SHOWN_SINCE", "2026-12-20")

    def begin(units=UNITS):
        file.write_text(json.dumps({"boundary_version": {}, "areas": [{"id": i, "name_en": "x", "name_ur": None, **u} for i, u in units.items()]}))
        return run.prepare(conn, units)
    return begin


def test_a_start_with_new_words_takes_the_earlier_marks_out_of_force(conn, start, tmp_path, monkeypatch):
    def held():
        return conn.execute("select held from articles").fetchone()[0]
    assert start() == {"en": "r"} and conn.execute("select value from meta where key = 'shown_since'").fetchone() == ("2026-12-20",)
    p = tmp_path / "articles.jsonl"
    write(p, ROW)
    feed.ingest(conn, str(p), ["geo"])
    monkeypatch.setattr(evidence, "read", lambda *text: (None, False))
    with open(p, "rb") as f:
        assert run.process(conn, {"en": lambda *article: result("T")}, UNITS, {"en": "r"}, f) == (1, 0)
    start()
    assert held() is False
    monkeypatch.setattr(evidence, "WORDS", {**evidence.WORDS, "en": "later"})
    start()
    assert held() is None


def test_new_marks_do_not_close_a_changed_table_to_readers(conn, start, tmp_path, monkeypatch):
    """Both come with one deployment, and the marks of a year take minutes. The groups of the stored pairs come before them."""
    start()
    write(tmp_path / "articles.jsonl", ROW, {**ROW, "url": "https://x.test/b"})
    feed.ingest(conn, str(tmp_path / "articles.jsonl"), ["geo"])
    conn.execute("insert into similar_pairs select min(id), max(id), 1 from articles")
    conn.execute("alter table articles drop column copy_group")
    conn.execute("update meta set value = '1' where key = 'schema'")
    marks, asked = run.marks_count_by, []

    def ask(*args):
        with psycopg.connect(URL) as reader:
            reader.execute("set lock_timeout = '100ms'")
            asked.append(reader.execute("select count(copy_group) from articles").fetchone())
        marks(*args)
    monkeypatch.setattr(run, "marks_count_by", ask)
    start()
    assert asked == [(2,)]


DISTRICT, TOWN = "PAK.004.005.002", "PAK.004.005.002.001"
LARGER = {n: {"which": "all", "cutoff": 0.8, "tested": True} for n in "123"}
SUREST = {"which": "surest", "cutoff": 0.8, "tested": False}


@pytest.fixture
def town(conn, tmp_path, monkeypatch):
    """Four Articles that the model places in a tehsil, each with another thing that its text says."""
    p = tmp_path / "articles.jsonl"
    units = {**UNITS, **{f"{DISTRICT}.00{n}": {"level": 4, "parent": DISTRICT} for n in (1, 2)}}
    add_areas(conn, units)
    conn.execute("insert into runs (id, config) values ('r', '{}'), ('next', '{}')")
    says = {"named": (TOWN, False), "not named": (DISTRICT, False), "held": (TOWN, True), "unknown": (None, None)}
    monkeypatch.setattr(evidence, "read", lambda source, lang, title, *rest: says[title])
    write(p, *({**ROW, "url": f"https://x.test/{t}", "title": t} for t in says))
    feed.ingest(conn, str(p), ["geo"])
    conn.execute("update articles set compared = '1'")  # copies have their own tests
    run.marks_count_by(conn, {"en": evidence.words_version("en")})

    class Town:
        def rule(self, **four):
            return {"en": {"levels": {**LARGER, "4": {**SUREST, **four}}}}

        def process(self, run_id="r"):
            extract = lambda source, lang, title, *rest: {**result(title), "place_options": [[TOWN, 0.9], ["UNPLACED", 0.1]]}
            with open(p, "rb") as f:
                return run.process(conn, {"en": extract}, units, {"en": run_id}, f)

        def reread(self, **more):
            """The whole background pass, one step after the other. Returns how many steps it took."""
            below, steps = run.START, 0
            with open(p, "rb") as f:
                while (below := run.reread(conn, units, {"en": "r", **more}, f, below)) is not None:
                    steps += 1
            return steps

        def at(self):
            return {t for t, area in conn.execute("select title, shown_id from articles where processed") if area == TOWN}

        def offered(self):
            return conn.execute("select count(*) from areas where level = 4 and shown is not null").fetchone()[0]

    town = Town()
    town.units, town.says = units, says
    return town


def test_tehsils_are_switched_off_by_hand_at_once_and_stay_off(conn, town):
    on, r = town.rule(), {"en": "r"}
    run.redisplay(conn, town.units, r, on)
    assert town.process() == (4, 0) and town.at() == {"named"} and town.offered() == 2
    assert run.switch(conn, town.units, r, [["en", 4, None]], on) == 1 and town.at() == set() and town.offered() == 0
    assert run.redisplay(conn, town.units, r, on) is None  # a restart changes nothing
    run.redisplay(conn, town.units, {"en": "next"}, on)
    assert town.process("next") == (4, 0) and town.at() == set()  # nor does a new run
    assert run.switch(conn, town.units, {"en": "next"}, [], on) == 1 and town.at() == {"named"} and town.offered() == 2
    # A rule for a later run that shows no tehsils leaves none behind in the results of this one.
    assert run.redisplay(conn, town.units, r, {"en": {"levels": LARGER}}) == 1 and town.at() == set()


def test_another_check_of_the_text_puts_tehsils_off_until_it_was_tested_too(conn, town, monkeypatch):
    r = {"en": "r"}
    on = town.rule(**{"for": ["r", evidence.version("en")]})
    run.redisplay(conn, town.units, r, on)
    town.process()
    assert town.at() == {"named"}
    monkeypatch.setattr(evidence, "PROOF", {**evidence.PROOF, "en": "later"})
    town.says["not named"] = (TOWN, False)  # what the later check finds
    assert run.redisplay(conn, town.units, r, on) == 1 and town.at() == set() and town.offered() == 0
    assert town.reread() == 1 and town.at() == set() and town.reread() == 0  # all read again, but nobody has tested it yet
    assert run.redisplay(conn, town.units, r, on) is None
    assert run.redisplay(conn, town.units, r, town.rule(**{"for": ["r", "later"]})) == 2 and town.at() == {"named", "not named"}


def test_a_check_that_keeps_what_the_one_before_proved_leaves_tehsils_on_while_texts_are_read_again(conn, town, monkeypatch):
    r, old = {"en": "r"}, evidence.version("en")
    run.redisplay(conn, town.units, r, town.rule(**{"for": ["r", old]}))
    town.process()
    monkeypatch.setattr(evidence, "PROOF", {**evidence.PROOF, "en": "later"})
    monkeypatch.setattr(evidence, "KEPT", {old})
    town.says["not named"] = (TOWN, False)  # what only the later check finds
    run.redisplay(conn, town.units, r, town.rule(**{"for": ["r", "later"]}))
    assert town.at() == {"named"} and town.offered() == 2
    conn.execute("update extractions set proof = null where shown_id = %s", (TOWN,))  # one that was never checked puts them off
    monkeypatch.setattr(run, "setting", lambda conn, key, default=None: default)
    run.redisplay(conn, town.units, r, town.rule(**{"for": ["r", "later"]}))
    assert town.at() == set() and town.offered() == 0


@pytest.mark.parametrize("part", ["PROOF", "WORDS"])
def test_another_check_or_other_words_for_one_language_leave_the_others_alone(conn, town, monkeypatch, part):
    town.process()
    conn.execute("update articles set lang = 'ur' where title = 'held'")
    conn.execute("update extractions set proof = %s, words = %s where article_id = (select id from articles where lang = 'ur')",
                 (evidence.version("ur"), evidence.words_version("ur")))
    town.says.update(dict.fromkeys(town.says, (None, None)))
    assert town.reread(ur="r") == 0
    monkeypatch.setattr(evidence, part, {**getattr(evidence, part), "ur": "later"})
    assert town.reread(ur="r") == 1 and town.reread(ur="r") == 0
    named = "select title, proof from extractions join articles on id = article_id where named is not null"
    assert dict(conn.execute(named).fetchall()) == dict.fromkeys(("named", "not named"), evidence.version("en"))


def test_tehsils_wait_until_every_text_was_read(conn, town):
    on = town.rule(**{"for": ["r", evidence.version("en")]})
    run.redisplay(conn, town.units, {"en": "r"}, {"en": {"levels": LARGER}})
    town.process()
    conn.execute("update extractions set named = null, held = null, proof = null, words = null")  # an older worker's
    run.redisplay(conn, town.units, {"en": "r"}, on)
    assert town.at() == set() and town.offered() == 0
    assert town.reread() == 1 and town.at() == set()
    assert run.redisplay(conn, town.units, {"en": "r"}, on) == 1 and town.at() == {"named"} and town.offered() == 2


def test_new_words_take_tehsils_off_until_each_text_was_read_with_them(conn, town, monkeypatch):
    run.redisplay(conn, town.units, {"en": "r"}, town.rule())
    town.process()
    monkeypatch.setattr(evidence, "WORDS", {**evidence.WORDS, "en": "later"})
    town.says.update({"named": (TOWN, True), "held": (TOWN, False)})
    run.marks_count_by(conn, {"en": "later"})
    assert run.redisplay(conn, town.units, {"en": "r"}, town.rule()) is None and town.at() == set()
    assert town.reread() == 1 and town.at() == {"held"} and town.offered() == 2


def test_the_newest_day_is_read_again_first(conn, town, monkeypatch):
    """The site shows the newest days. Older news is still being fetched, so its ids are the highest."""
    town.process()
    days = {"named": "2026-12-28", "held": "2026-12-28", "not named": "2026-12-20", "unknown": "2026-10-01"}
    for title, day in days.items():
        conn.execute("update articles set day = %s, published_at = %s where title = %s", (day, day, title))
    monkeypatch.setattr(evidence, "WORDS", {**evidence.WORDS, "en": "later"})
    monkeypatch.setattr(run, "REREAD", 1)
    read, look = [], run.look
    monkeypatch.setattr(run, "look", lambda *article: read.append(article[3]) or look(*article))
    assert town.reread() == 4 and [days[title] for title in read] == sorted(days.values(), reverse=True)


def test_a_text_that_cannot_be_checked_stays_at_its_district(conn, town, monkeypatch):
    run.redisplay(conn, town.units, {"en": "r"}, town.rule())
    town.process()
    monkeypatch.setattr(evidence, "WORDS", {**evidence.WORDS, "en": "later"})
    monkeypatch.setattr(evidence, "read", lambda *text: 1 / 0)
    assert town.reread() == 1 and town.at() == set() and town.reread() == 0  # and it isn't tried for ever
    assert {area for area, in conn.execute("select shown_id from articles")} == {DISTRICT}


def test_a_text_that_moved_is_checked_once_the_file_is_loaded(conn, town, tmp_path, monkeypatch):
    def marked():
        return {title for title, in conn.execute("select title from extractions join articles on id = article_id where proof = 'later'")}
    monkeypatch.setattr(run, "SOURCE_KEYS", ["geo"])
    town.process()
    monkeypatch.setattr(evidence, "PROOF", {**evidence.PROOF, "en": "later"})
    p = tmp_path / "articles.jsonl"
    lines = p.read_bytes().splitlines(keepends=True)
    p.write_bytes(b"".join([lines[1], lines[0], lines[2]]))  # rebuilt, and "unknown" is no longer in it
    unread = []
    with open(p, "rb") as f:
        run.reread(conn, town.units, {"en": "r"}, f, run.START, unread)
        assert len(unread) == 3 and marked() == {"held"}  # that one is where it was
    feed.ingest(conn, str(p), ["geo"])
    assert town.reread() == 1 and marked() == set(town.says)
    assert conn.execute("select named from extractions join articles on id = article_id where title = 'named'").fetchone() == (TOWN,)
    assert town.reread() == 0  # what is gone for good isn't waited for


def test_a_headline_that_changes_and_changes_back_does_not_bring_the_mark_of_the_other(conn, town, tmp_path, monkeypatch):
    def find():
        return conn.execute("select held from articles where url like '%%/held'").fetchone()[0]

    def load(title):
        with open(tmp_path / "articles.jsonl", "ab") as f:
            f.write(json.dumps({**ROW, "url": "https://x.test/held", "title": title}).encode() + b"\n")
        feed.ingest(conn, str(tmp_path / "articles.jsonl"), ["geo"])
    words = lambda version: (monkeypatch.setattr(evidence, "WORDS", {**evidence.WORDS, "en": version}), run.marks_count_by(conn, {"en": evidence.words_version("en")}))
    words("1")
    town.process()
    assert find() is True
    load("not named")  # which has nothing sensitive in it
    words("2")
    monkeypatch.setattr(evidence, "PROOF", {**evidence.PROOF, "en": "later"})
    on = town.rule(**{"for": ["r", evidence.version("en")]})
    assert town.reread() == 1 and run.redisplay(conn, town.units, {"en": "r"}, on) and town.offered() == 2  # nor do tehsils wait for it
    load("held")
    conn.execute("update extractions set shown_id = 'UNPLACED'")
    assert find() is None


class Enough(Exception):
    pass


def main_loop(conn, folder, monkeypatch, clock, **steps):
    """The worker's loop with nothing behind it, until one of these steps raises Enough."""
    (folder / "text").mkdir()
    (folder / "text" / "articles.jsonl").touch()
    monkeypatch.setattr(run, "COLLECTOR", str(folder))
    monkeypatch.setattr(run.psycopg, "connect", lambda *_, **__: conn)
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setattr(run, "time", clock)
    monkeypatch.setattr(evidence, "load", lambda *_: None)
    for name, result in {"Similar": None, "Extractor": mock.Mock(), "NamesExtractor": None, "patiently": {"en": "r"}, "redisplay": None,
                         "load_translations": None, "update_sources": None, "update_collection_days": None, "compare": 0,
                         "newest_waiting": ROW["day_pkt"], "open_stories": None, **steps}.items():
        monkeypatch.setattr(run, name, result if name in steps else lambda *_, result=result: result)
    with pytest.raises(Enough):
        run.main()


@pytest.mark.parametrize("waiting", [0, 9])
def test_texts_are_read_again_beside_the_news_and_until_all_were(conn, tmp_path, monkeypatch, waiting):
    clock, reads = iter(range(1000, 6000, 50)), []  # each look at the clock is 50 seconds later

    def reread(conn, units, runs, texts, below, unread):
        reads.append(below)
        if len(reads) == 4:
            raise Enough
        if len(reads) == 2:
            unread.append(1)
        return 7 if len(reads) % 2 else None  # each pass takes two steps

    main_loop(conn, tmp_path, monkeypatch, mock.Mock(time=lambda: next(clock), strftime=time.strftime),
              process=lambda *_: (waiting, 0), reread=reread)
    assert reads == [run.START, 7, run.START, 7]


def test_news_that_waits_has_its_turn_again_after_some_seconds_of_reading(conn, tmp_path, monkeypatch):
    now, turns = [1000], []

    def process(*_):
        turns.append("news")
        return 24, 0

    def reread(*_):
        now[0] += 8
        turns.append("texts")
        if len(turns) == 10:
            raise Enough
        return 7

    main_loop(conn, tmp_path, monkeypatch, mock.Mock(time=lambda: now[0], strftime=time.strftime), newest_waiting=lambda *_: "2026-12-28",
              process=process, reread=reread)
    assert turns == (["news"] + ["texts"] * 3) * 2 + ["news", "texts"]


def test_stories_take_one_turn_a_minute_beside_the_news_and_every_round_without(conn, tmp_path, monkeypatch):
    now, turns, claims = [1000], [], iter([24] * 10)

    def process(*_):
        n = next(claims, 0)
        now[0] += 20 * (n > 0)
        return n, 0

    def join(*_):
        now[0] += 7
        turns.append(now[0])
        return len(turns) < 7  # there is more to do for so many turns

    main_loop(conn, tmp_path, monkeypatch, mock.Mock(time=lambda: now[0], strftime=time.strftime, sleep=mock.Mock(side_effect=Enough)),
              process=process, reread=lambda *_: None, open_stories=lambda *_: "stories", join=join)
    apart = [after - before for before, after in zip(turns, turns[1:])]
    assert apart[:2] == [87, 87] and set(apart[3:]) == {7} and len(turns) == 7


def test_a_tehsil_that_may_be_counted_from_now_on_gets_its_articles(conn, town):
    held_back = {**town.units, TOWN: {**town.units[TOWN], "counted": False}}
    run.redisplay(conn, held_back, {"en": "r"}, town.rule())
    town.process()
    assert town.at() == set() and town.offered() == 1
    assert run.redisplay(conn, town.units, {"en": "r"}, town.rule()) == 1 and town.at() == {"named"} and town.offered() == 2


def test_the_command_that_switches_levels_off(conn, town, monkeypatch, capsys):
    monkeypatch.setattr(run.redisplay, "__defaults__", (town.rule(),))
    monkeypatch.setattr(run.switch, "__defaults__", (town.rule(),))
    run.keep(conn, "runs", {"en": "r", "sd": "s"})
    run.redisplay(conn, town.units, {"en": "r", "sd": "s"})
    town.process()
    hide.main(conn, ["en", "4", "PAK.004"])
    assert town.at() == set() and "1 Articles moved\nswitched off by hand: en 4 PAK.004" in capsys.readouterr().out
    hide.main(conn, [])
    assert "en 4 PAK.004" in capsys.readouterr().out
    hide.main(conn, ["--undo", "en", "4", "PAK.004"])
    assert town.at() == {"named"} and "nothing" in capsys.readouterr().out
    hide.main(conn, ["sd", "country"])  # an answer of the looser rule: levels stay as they are
    assert run.setting(conn, "looser_off", None) == [["sd", "country"]] and run.setting(conn, "hidden", None) == [] and town.at() == {"named"}
    hide.main(conn, ["--undo", "sd", "country"])
    assert run.setting(conn, "looser_off", None) == [] and "nothing" in capsys.readouterr().out
    for wrong in (["xx", "4"], ["en"], ["en", "4", "PAK.9"], ["--undo", "en", "4"], ["sd", "area", "PAK.004"], ["--undo", "sd", "area"]):
        with pytest.raises(SystemExit):
            hide.main(conn, wrong)


def test_the_command_waits_for_stories_and_stopped_while_it_waits_it_has_changed_nothing(conn, town, monkeypatch):
    monkeypatch.setattr(run.switch, "__defaults__", (town.rule(),))
    run.keep(conn, "runs", {"en": "r", "sd": "s"})
    run.redisplay(conn, town.units, {"en": "r", "sd": "s"}, town.rule())
    town.process()
    conn.execute("set lock_timeout = '200ms'")
    for step in (lambda: hide.main(conn, ["en", "4"]), lambda: hide.main(conn, ["sd", "country"]),
                 lambda: run.switch(conn, town.units, {"en": "r"}, [["en", 4, None]])):
        with psycopg.connect(URL) as other:
            other.execute("select pg_advisory_xact_lock(4803)")  # a turn of stories.py, which changes the same Articles
            with pytest.raises(psycopg.errors.LockNotAvailable):
                step()
        assert not run.setting(conn, "hidden", []) and not run.setting(conn, "looser_off", []) and town.at() == {"named"}


# Two districts in different divisions, with ids that say nothing about where an area lies.
PROVINCE, EAST, WEST, HERE, THERE = "north", "e", "west-division", "here", "there-district"
MOVES, STAYS, OTHER, LAST = "t", "stays", "o", "the-last-tehsil"
FIRST_MAP = {PROVINCE: (1, None), EAST: (2, PROVINCE), WEST: (2, PROVINCE), HERE: (3, EAST), THERE: (3, WEST),
             MOVES: (4, HERE), STAYS: (4, HERE), "third": (4, HERE), OTHER: (4, THERE), LAST: (4, THERE)}


@pytest.fixture
def maps(conn, tmp_path, monkeypatch):
    """Starts a worker with one map after the other, on four Articles. `on(map)` gives where each is before any was read again,
    and then where it is after that."""
    texts, file = tmp_path / "articles.jsonl", tmp_path / "areas.json"
    named = {"tehsil": [[MOVES, 0.9], ["UNPLACED", 0.1]], "torn": [[MOVES, 0.5], [HERE, 0.5]], "other": [[STAYS, 0.9], ["UNPLACED", 0.1]],
             "district": [[THERE, 0.9], ["UNPLACED", 0.1]]}
    gone = {}  # the place list of a new map has the areas of that map
    options = lambda title: [[gone.get(i, i), p] for i, p in named[title]]
    conn.execute("delete from areas")
    write(texts, *({**ROW, "url": f"https://x.test/{t}", "title": t} for t in named))
    feed.ingest(conn, str(texts), ["geo"])
    conn.execute("update articles set compared = '1'")  # or none is shown at its tehsil
    monkeypatch.setattr(run, "path", lambda name: str(file) if name == run.AREAS else name)
    monkeypatch.setattr(run, "sha256", lambda p: hashlib.sha256(file.read_bytes() if p == str(file) else p.encode()).hexdigest())
    monkeypatch.setattr(evidence, "read", lambda source, lang, title, *rest: (options(title)[0][0], False))
    extract = lambda source, lang, title, *rest: {**result(title), "place_options": options(title), "mentions": [(options(title)[0][0], 1, 1)]}
    rule = {"en": {"levels": {**LARGER, "4": SUREST}}}

    def shown():
        return dict(conn.execute("select title, shown_id from articles").fetchall())

    def on(hierarchy, retired={}):
        units = {i: {"level": level, "parent": parent} for i, (level, parent) in hierarchy.items()}
        file.write_text(json.dumps({"boundary_version": {}, "retired": retired,
                                    "areas": [{"id": i, "name_en": i, "name_ur": None, **u} for i, u in units.items()]}))
        runs = run.prepare(conn, units)
        between = shown()
        gone.clear()
        gone.update(conn.execute("select id, leads_to from areas where leads_to is not null").fetchall())
        units = run.areas_of(conn)
        assert {i: (u["level"], u["parent"]) for i, u in units.items()} == hierarchy
        run.redisplay(conn, units, runs, rule)
        with open(texts, "rb") as f:
            on.read = run.process(conn, {"en": extract}, units, runs, f)[0]
        return between, shown()
    return on


def test_a_tehsil_moves_to_another_district_and_back(conn, maps):
    before = {"tehsil": MOVES, "torn": HERE, "other": STAYS, "district": THERE}
    assert maps(FIRST_MAP)[1] == before and maps.read == 4
    assert maps(FIRST_MAP) == (before, before) and maps.read == 0  # a restart reads nothing again
    moved = {**FIRST_MAP, MOVES: (4, THERE)}
    # Unsure between the tehsil and its old district, which now have only the province in common.
    assert maps(moved) == (before, {**before, "torn": PROVINCE}) and maps.read == 4
    assert maps(FIRST_MAP)[1] == before and maps.read == 4


def test_an_area_can_change_its_level(maps):
    before = maps(FIRST_MAP)[1]
    assert maps({**FIRST_MAP, OTHER: (3, WEST)})[1] == before  # and maps() compares the areas


def test_an_area_that_left_the_map_leads_to_another_until_it_is_back(conn, maps):
    before = maps(FIRST_MAP)[1]
    run.keep(conn, "hidden", [["ur", 4, STAYS], ["ur", 4, None]])
    leads = lambda: dict(conn.execute("select id, leads_to from areas where leads_to is not null").fetchall())
    without = {i: at for i, at in FIRST_MAP.items() if i != STAYS}
    between, _ = maps(without, {STAYS: MOVES})
    assert between == {**before, "other": MOVES} and leads() == {STAYS: MOVES}  # at once, or the site has no name for its place
    assert run.setting(conn, "hidden", []) == [["ur", 4, MOVES], ["ur", 4, None]]
    assert maps(FIRST_MAP)[1] == before and leads() == {}
    assert maps(without)[0] == {**before, "other": HERE} and leads() == {STAYS: HERE}  # the file says nothing: the area around it


def test_a_successor_that_no_language_shows_yet_leaves_the_news_to_its_district(conn, maps):
    before = maps(FIRST_MAP)[1]
    joined = {i: at for i, at in FIRST_MAP.items() if i != STAYS} | {"new": (4, HERE)}
    assert maps(joined, {STAYS: "new"})[0] == {**before, "other": HERE}


def test_pending_areas_go_to_the_api_as_the_file_has_them(conn, monkeypatch, tmp_path):
    units = {i: {"level": level, "parent": parent} for i, (level, parent) in FIRST_MAP.items()}
    pending = [{"id": "PENDING:NEW", "name": "New", "level": 3, "leads_to": MOVES}]
    file = tmp_path / "areas.json"
    monkeypatch.setattr(run, "path", lambda name: str(file))
    monkeypatch.setattr(run, "configs", lambda: {"en": ("run", {})})
    conn.execute("delete from extractions")
    conn.execute("delete from areas")
    for some, stops in ((pending, None), ([], None), ([{**pending[0], "id": MOVES}], "1 Pending areas are on the map"),
                        ([{**pending[0], "leads_to": "nowhere"}], "or lead to an area that isn't")):
        file.write_text(json.dumps({"boundary_version": {}, "pending": some,
                                    "areas": [{"id": i, "name_en": i, "name_ur": None, **u} for i, u in units.items()]}))
        if stops:
            with pytest.raises(SystemExit, match=stops):
                run.prepare(conn, units)
        else:
            run.prepare(conn, units)
            assert run.setting(conn, "pending", None) == some
    assert conn.execute("select count(*) from areas where id like 'PENDING%'").fetchone() == (0,)


@pytest.mark.parametrize("change, retired, wrong", [
    ({LAST: None}, {}, "1 areas differ from the place list, such as the-last-tehsil"), ({LAST: (4, HERE)}, {}, "1 areas differ"),
    ({LAST: (4, EAST)}, {}, "don't lie in one of the next larger level"), ({}, {STAYS: MOVES}, "both retired and on the map"),
    ({}, {"gone": "nowhere"}, "both retired and on the map, or lead to one that isn't")])
def test_a_map_that_does_not_hold_together_stops_the_worker(change, retired, wrong):
    units = {i: {"level": level, "parent": parent} for i, (level, parent) in FIRST_MAP.items()}
    areas = [{"id": i, "level": at[0], "parent": at[1]} for i, at in (FIRST_MAP | change).items() if at]
    if change.get(LAST) == (4, EAST):
        units[LAST]["parent"] = EAST  # in both files
    with pytest.raises(SystemExit, match=wrong):
        run.check_areas(units, areas, retired)
