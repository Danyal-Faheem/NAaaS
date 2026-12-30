"""Answers worked out ahead: what goes out, what comes back and how the worker uses it. Runs against a throwaway database."""
import gzip
import hashlib
import json
from types import SimpleNamespace

import numpy as np
import psycopg
import pytest
from test_feed_db import URL, add_areas, conn, write  # noqa: F401 (conn is a fixture)
from test_worker import ROW, UNITS

from naaas import ahead, feed, models, run
from tools import read_ahead

pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")


class Model:
    """Stands in for a model. Its raw answer hangs on the token numbers alone, here the text's own bytes."""

    def __init__(self, tmp_path, kind, outputs):
        self.file = tmp_path / f"{kind.__name__}.onnx"
        self.file.write_text(kind.__name__)
        self.version, self.reads, self.outputs = [hashlib.sha256(self.file.read_bytes()).hexdigest(), "tokenizer"], {"links"}, outputs
        self.answers, self.asked, self.tokenizer = kind.answers, 0, SimpleNamespace(encode=self.tokens)

    def tokens(self, text):
        return SimpleNamespace(ids=list(text.encode()), type_ids=[0] * len(text.encode()))

    def encode(self, title, body, labels):
        return [self.tokens(f"{title}\n{body}\n{label}") for label in labels]

    def raw(self, ids):
        return np.random.default_rng(ids).normal(size=self.outputs).astype(np.float32).tolist()

    def __call__(self, *what):
        self.asked += 1
        read = [self.tokens(*what)] if len(what) == 1 else self.encode(*what)
        return self.answers(np.array([z for e in read for z in self.raw(e.ids)]))


@pytest.fixture
def worker(tmp_path, monkeypatch):
    """The worker's extractor with two such models, as `inputs` and `process` use it."""
    extractor = object.__new__(run.Extractor)
    extractor.gaz = extractor.cfg = None
    extractor.place, extractor.text = Model(tmp_path, models.MainPlaceModel, 1), Model(tmp_path, models.TextModel, 27)
    monkeypatch.setattr(run, "FILES", {"en": {"place_model": "models/place.onnx", "text_model": "models/text.onnx", "text_tokenizer": "t"}})
    monkeypatch.setattr(run, "Extractor", lambda files, run: extractor)
    monkeypatch.setattr(run, "text_model", lambda *files, run: extractor.text)
    monkeypatch.setattr(run, "configs", lambda: dict.fromkeys(run.FILES, ("now", {})))
    monkeypatch.setattr(run, "PROCESS_SINCE", "2026-01-01")
    monkeypatch.setattr(run.candidates, "mentions", lambda *_: [])
    monkeypatch.setattr(run.candidates, "rank", lambda *_: [])
    monkeypatch.setattr(run.candidates, "options", lambda *_: [("PAK.004", "Punjab"), ("PAK.004.005.002", "Lahore"), ("UNPLACED", "Unplaced")])
    monkeypatch.setattr(read_ahead, "on_processors", lambda path, side: lambda inputs: [
        next(m for m in (extractor.place, extractor.text) if str(m.file) == path).raw(ids) for ids, _ in inputs])
    return extractor


def articles(conn, tmp_path, *days, **changes):
    p = tmp_path / "articles.jsonl"
    write(p, *({**ROW, "url": f"https://x.test/{day}", "title": f"Of {day}", "day_pkt": day, "body_text": f"Text of {day}",
                "body_sha1": hashlib.sha1(day.encode()).hexdigest(), **changes} for day in days))
    feed.ingest(conn, str(p), ["geo"])
    conn.execute("insert into runs (id, config) values ('now', '{}'), ('next', '{}') on conflict do nothing")
    conn.cursor().executemany("insert into event_types values (%s, %s, %s) on conflict do nothing",
                              [(run.slug(n), n, i) for i, n in enumerate(models.EVENT_LABELS)])
    return p


def written(folder, name):
    with gzip.open(folder / f"{name}.jsonl.gz", "rt") as f:
        return [json.loads(line) for line in f][1:]


def answered(tmp_path, worker, conn):
    """What the reader makes of the inputs, loaded into the table."""
    for name, model in (("text", worker.text), ("place", worker.place)):
        read_ahead.main([str(model.file), str(tmp_path / f"{name}.jsonl.gz"), str(tmp_path / f"{name}.answers")])
        ahead.load(conn, str(tmp_path / f"{name}.answers"))


def results(conn):
    columns = ", ".join(f"e.{name}" for name in run.PLACE_ANSWER + run.TEXT_ANSWER)
    rows = conn.execute(f"select a.title, {columns}, e.shown_id from articles a join extractions e on e.article_id = a.id").fetchall()
    return {title: rest for title, *rest in rows}


def test_answers_worked_out_ahead_give_the_same_results(conn, tmp_path, worker):
    p = articles(conn, tmp_path, "2026-12-01", "2026-12-02")
    with open(p, "rb") as f:
        assert run.process(conn, {"en": worker}, UNITS, {"en": "now"}, f) == (2, 0) and (worker.place.asked, worker.text.asked) == (2, 2)
        alone = results(conn)
        conn.execute("delete from extractions")
        assert ahead.inputs(conn, f, tmp_path, "2026-12-01", "9999-12-31") == {"text": 2, "place": 2}
        answered(tmp_path, worker, conn)
        assert ahead.inputs(conn, f, tmp_path, "2026-12-01", "9999-12-31") == {"text": 0, "place": 0}  # answered, though not used yet
        worker.ahead = run.finder(conn)
        assert run.process(conn, {"en": worker}, UNITS, {"en": "now"}, f) == (2, 0) and (worker.place.asked, worker.text.asked) == (2, 2)
        flags = [(run.PLACE_ANSWER + run.TEXT_ANSWER).index(k) for k in ("place_ahead", "text_ahead")]
        for title, row in results(conn).items():
            assert [row[i] for i in flags] == [True, True] and [alone[title][i] for i in flags] == [False, False]
            assert [v for i, v in enumerate(row) if i not in flags] == [v for i, v in enumerate(alone[title]) if i not in flags]
        # A new run keeps the answer and still says where it came from; another headline is another input for the place model alone.
        conn.execute("delete from answers")
        assert run.process(conn, {"en": worker}, UNITS, {"en": "next"}, f) == (2, 0) and worker.place.asked == 2 and results(conn)["Of 2026-12-01"][flags[0]]
        conn.execute("update articles set title = 'Other' where title = 'Of 2026-12-01'")
        assert run.process(conn, {"en": worker}, UNITS, {"en": "next"}, f) == (1, 0) and (worker.place.asked, worker.text.asked) == (3, 2)
        assert [results(conn)["Other"][i] for i in flags] == [False, True]


def test_an_answer_counts_only_for_the_same_text_and_the_same_model(conn, tmp_path, worker):
    p = articles(conn, tmp_path, "2026-12-01")
    worker.ahead = run.finder(conn)
    with open(p, "rb") as f:
        ahead.inputs(conn, f, tmp_path, "2026-12-01", "2026-12-01")
        answered(tmp_path, worker, conn)
        worker.text.version = ["another", "tokenizer"]
        assert run.process(conn, {"en": worker}, UNITS, {"en": "now"}, f) == (1, 0) and (worker.place.asked, worker.text.asked) == (0, 1)
    p = articles(conn, tmp_path, "2026-12-01", body_text="Changed", body_sha1="c" * 40)
    with open(p, "rb") as f:
        assert run.process(conn, {"en": worker}, UNITS, {"en": "now"}, f) == (1, 0) and (worker.place.asked, worker.text.asked) == (1, 2)
    run.forget(conn, {"en": "now"})
    assert conn.execute("select count(*) from answers").fetchone() == (2,)  # they may be for the next version
    conn.execute("update answers set loaded_at = now() - interval '15 days'; update runs set config = jsonb_build_object('place_model', %s::text) where id = 'now'".replace("%s", f"'{worker.place.version[0]}'"))
    run.forget(conn, {"en": "now"})
    assert conn.execute("select model from answers").fetchall() == [(worker.place.version[0],)]


@pytest.mark.parametrize("later", [[], ["2026-10"]])
def test_no_setting_lets_a_month_kept_for_the_test_into_the_inputs(conn, tmp_path, worker, monkeypatch, later):
    kept = [f"{month}-{day}" for month in ahead.KEPT for day in ("01", "28")]
    p = articles(conn, tmp_path, *kept, "2026-01-31", "2026-04-01", "2026-05-31", "2026-08-01", "2026-10-01", "2026-12-01")
    monkeypatch.setattr(run, "PROCESS_LATER", later)
    with psycopg.connect(URL, autocommit=True, options="-c default_transaction_read_only=on") as reading, open(p, "rb") as f:
        ahead.inputs(reading, f, tmp_path, "2026-01-01", "9999-12-31")
    days = [bytes(line["ids"][0]).decode()[-10:] for line in written(tmp_path, "text")]
    assert days == [d for d in ("2026-12-01", "2026-10-01", "2026-08-01", "2026-05-31", "2026-04-01", "2026-01-31") if d[:7] not in later]  # the newest first
    assert not any(day in json.dumps([bytes(ids).decode() for line in written(tmp_path, "place") for ids in line["ids"]]) for day in kept)


def test_only_these_sources_and_only_what_has_no_answer(conn, tmp_path, worker):
    p = articles(conn, tmp_path, "2026-12-01", "2026-12-02")
    with open(p, "rb") as f:
        assert ahead.inputs(conn, f, tmp_path, "2026-12-01", "2026-12-02", ["text"], ["dawn"]) == {"text": 0}
        assert run.process(conn, {"en": worker}, UNITS, {"en": "next"}, f) == (2, 0)
        worker.text.version = ["another", "tokenizer"]
        assert ahead.inputs(conn, f, tmp_path, "2026-12-02", "2026-12-02") == {"text": 1, "place": 0}  # the last result holds the place


def test_languages_with_different_text_models_get_a_file_each(conn, tmp_path, worker, monkeypatch):
    p, second = articles(conn, tmp_path, "2026-12-01", "2026-12-02"), Model(tmp_path, type("Second", (models.TextModel,), {}), 27)
    second.reads = {"headline"}
    conn.execute("update articles set lang = 'ur' where title = 'Of 2026-12-02'")
    monkeypatch.setattr(run, "FILES", {**run.FILES, "ur": {"text_model": "models/second.onnx", "text_tokenizer": "t", "names": "n"}})
    monkeypatch.setattr(run, "text_model", lambda file, _, run: second if "second" in file else worker.text)
    with open(p, "rb") as f:
        assert ahead.inputs(conn, f, tmp_path, "2026-12-01", "2026-12-02") == {"text": 1, "place": 1, "second": 1}
    line, = written(tmp_path, "second")
    assert bytes(line["ids"][0]).decode() == "Of 2026-12-02\nText of 2026-12-02" and line["read"] == run.fingerprint(second, "Of 2026-12-02", "Text of 2026-12-02")


def test_the_reader_goes_on_where_it_was_and_refuses_another_model(conn, tmp_path, worker, monkeypatch):
    p = articles(conn, tmp_path, "2026-12-01", "2026-12-02", "2026-12-03")
    with open(p, "rb") as f:
        ahead.inputs(conn, f, tmp_path, "2026-12-01", "2026-12-03", ["text"])
    source, target = str(tmp_path / "text.jsonl.gz"), tmp_path / "answers"
    read_ahead.main([str(worker.text.file), source, str(target)])
    whole = target.read_bytes()
    lines = whole.splitlines(keepends=True)
    assert [set(json.loads(line)) for line in lines[1:]] == [{"read", "logits"}] * 3  # never what was read: that is the text
    target.write_bytes(b"".join(lines[:2]) + lines[2][:20])  # stopped in the middle of the second answer
    assert ahead.load(conn, str(target)) == (1, 0)
    read_ahead.main([str(worker.text.file), source, str(target)])
    assert target.read_bytes() == whole and ahead.load(conn, str(target)) == (3, 0)
    with pytest.raises(SystemExit, match="another model"):
        read_ahead.main([str(worker.place.file), source, str(target)])
    ahead.inputs(conn, open(p, "rb"), tmp_path, "2026-12-01", "2026-12-03", ["place"])
    with pytest.raises(SystemExit, match="another model"):
        read_ahead.main([str(worker.place.file), str(tmp_path / "place.jsonl.gz"), str(target)])


DISTRICT, TEHSIL = "PAK.004.005.002", "PAK.004.005.002.001"


@pytest.mark.parametrize("options, taken", [
    ({DISTRICT: 0.95, "UNPLACED": 0.05}, True),
    ({DISTRICT: 0.85, "UNPLACED": 0.15}, False),  # a little less would be too little
    ({DISTRICT: 0.75, "UNPLACED": 0.25}, False),  # and a little more enough
    ({DISTRICT: 0.55, "PAK.004": 0.4, "UNPLACED": 0.05}, True),  # it counts in the province either way
    ({DISTRICT: 0.5, "PAK.004": 0.3, "UNPLACED": 0.2}, False),
    ({TEHSIL: 0.45, DISTRICT: 0.5, "UNPLACED": 0.05}, True),  # whichever of them is the best
    ({TEHSIL: 0.85, DISTRICT: 0.14, "UNPLACED": 0.01}, False),  # with a map that shows tehsils
    ({"OUTSIDE_PAKISTAN": 0.95, "UNPLACED": 0.05}, True),
    ({"OUTSIDE_PAKISTAN": 0.55, "UNPLACED": 0.45}, False),
])
def test_a_place_that_could_come_out_differently_is_left_to_the_worker(conn, tmp_path, options, taken):
    add_areas(conn, {"PAK.004.005.002.002": {"level": 4, "parent": DISTRICT}})  # a district's only tehsil is never shown
    line = {"read": "x", "options": list(options), "logits": np.log(list(options.values())).tolist()}
    (tmp_path / "answers").write_text("".join(json.dumps(row) + "\n" for row in [{"answers": "place", "model": "m"}, line]))
    assert ahead.load(conn, str(tmp_path / "answers"), 0.3) == ((1, 0) if taken else (0, 1))
    assert ahead.load(conn, str(tmp_path / "answers")) == (1, 0)


def test_an_event_type_that_could_come_out_differently_is_left_to_the_worker(conn, tmp_path):
    clear, close = [0.0, 9.0] + [0.0] * 12, [0.0, 0.5, 0.4] + [0.0] * 11
    terrorism = [run.slug(name) for name in models.TextModel.EVENTS].index("terrorism-and-militancy")
    second = [9.0 if i == terrorism else 5.0 if i == (terrorism + 1) % 14 else 0.0 for i in range(14)]  # the next one is clear too
    unsure = [min(x, 9.0) if x != 5.0 else 0.1 for x in second]  # and here it isn't, which decides between terrorism and crime
    lines = [{"read": "both", "logits": clear + clear[:9]}, {"read": "type", "logits": close + clear[:9]}, {"read": "kind", "logits": clear + close[:9]},
             {"read": "second", "logits": second + clear[:9]}, {"read": "unsure", "logits": unsure + clear[:9]}]
    (tmp_path / "answers").write_text("".join(json.dumps(row) + "\n" for row in [{"answers": "text", "model": "m"}, *lines]))
    assert ahead.load(conn, str(tmp_path / "answers"), 0.3) == (2, 3)
    assert conn.execute("select read, model from answers order by read").fetchall() == [("both", "m"), ("second", "m")]
