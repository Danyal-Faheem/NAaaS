"""Answers worked out ahead of the worker, on a computer with time to spare. What the models would read goes
out as token numbers, tools/read_ahead.py answers it there, and the worker finds each answer by the fingerprint of what was read.

    python -m naaas.ahead inputs FOLDER --since DAY [--until DAY] [--models text,place] [--sources geo,aaj]
    python -m naaas.ahead load FILE [--slack 0.5]

Both can run from a new image beside an older worker: `inputs` changes nothing, `load` only fills the table `answers`."""
import argparse
import gzip
import itertools
import json
import os
import re
from importlib import resources
from pathlib import Path

import numpy as np
import psycopg
from psycopg.types.json import Jsonb

from . import feed, placement, run
from .events import TERRORISM
from .models import KINDS, TextModel, softmax

# Months kept for a test of the whole site. No setting lets them in here, because what a model has read once can't be unread.
KEPT = ("2026-02", "2026-03", "2026-06", "2026-07", "2026-09")
OF_A_DAY = """
  select a.url, a.source, a.lang, a.title, a.dateline, a.text_offset, a.text_length, a.text_sha1, e.place_read, e.text_read
  from articles a left join extractions e on e.article_id = a.id
  where a.day = %(day)s and a.lang = any(%(languages)s) and a.source = any(%(sources)s) and to_char(a.day, 'YYYY-MM') <> all(%(never)s)
    and a.run_id is distinct from %(runs)s ->> a.lang
  order by a.published_at desc, a.id desc"""
STEP = 5000


def inputs(conn, texts, folder, since, until, models=("text", "place"), sources=run.SOURCE_KEYS):
    """Write what the models would read for the Articles of these days that have no answer from them yet, the newest first: for each
    model file a file of the same name, with one line for each input. Returns how many inputs each has."""
    names = {(lang, what): Path(files[f"{what}_model"]).stem for lang, files in run.FILES.items() for what in models if f"{what}_model" in files}
    readers = {lang: run.Extractor(files, run=False) if (lang, "place") in names else
               argparse.Namespace(text=run.text_model(files["text_model"], files["text_tokenizer"], run=False)) for lang, files in run.FILES.items()}
    never = sorted({*KEPT, *run.PROCESS_LATER})
    which = {"since": since, "until": until, "languages": list(readers), "sources": list(sources), "never": never,
             "runs": Jsonb({lang: run_id for lang, (run_id, _) in run.configs().items()})}
    days = [day for day, in conn.execute("select distinct day from articles where day between %(since)s and %(until)s and "
                                         "to_char(day, 'YYYY-MM') <> all(%(never)s) order by day desc", which)]
    table = conn.execute("select to_regclass('answers')").fetchone()[0]
    out, count, seen = {}, dict.fromkeys(names.values(), 0), set()
    for (lang, what), name in names.items():
        if name not in out:
            out[name] = gzip.open(os.path.join(folder, f"{name}.part"), "wt", encoding="utf-8")
            out[name].write(json.dumps({"answers": what, "model": getattr(readers[lang], what).version[0]}) + "\n")
    for day in days:
        assert f"{day:%Y-%m}" not in never
        found, unread = [], 0
        for url, source, lang, title, dateline, offset, length, sha1, *had in conn.execute(OF_A_DAY, {**which, "day": day}).fetchall():
            try:
                body = feed.read_body(texts, offset, length, url, sha1)
            except Exception:
                unread += 1  # its place in the file changed; the worker will find it
                continue
            reader = readers[lang]
            if (lang, "place") in names:
                head, rest, _, options = reader.offered(source, title, body, dateline)
                if (read := run.fingerprint(reader.place, head, rest, options)) != had[0]:
                    found.append((names[lang, "place"], read, [i for i, _ in options], lambda x=(reader.place, head, rest, [label for _, label in options]): x[0].encode(*x[1:])))
            if (lang, "text") in names:
                *_, what, read = run.text_input(reader.text, source, title, body, dateline)
                if read != had[1]:
                    found.append((names[lang, "text"], read, None, lambda x=(reader.text, what): [x[0].tokenizer.encode(x[1])]))
        there = {read for read, in conn.execute("select read from answers where read = any(%s)", ([read for _, read, *_ in found],))} if table else set()
        for name, read, options, encode in found:
            if read not in seen and read not in there:
                seen.add(read)
                encoded = encode()
                line = {"read": read, "ids": [e.ids for e in encoded]}
                if options:
                    line |= {"types": [e.type_ids for e in encoded], "options": options}
                out[name].write(json.dumps(line, separators=(",", ":")) + "\n")
                count[name] += 1
        run.log(f"{day}: " + ", ".join(f"{name} {n}" for name, n in count.items()) + " so far" + f", {unread} texts not found" * bool(unread))
    for name, file in out.items():
        file.close()
        os.replace(file.name, os.path.join(folder, f"{name}.jsonl.gz"))
    return count


# Areas of every level, where at least 0.8 speaks for them. What a language shows is this or an area around it.
FINEST = {"any": {"levels": dict.fromkeys("1234", {"which": "all", "cutoff": 0.8})}}


def steady(result, z, slack):
    """Whether the result stays when any one raw answer falls by this much, alone or while any other rises by as much."""
    now = result(z)
    for falls, rises in itertools.product(range(len(z)), repeat=2):
        other = z.copy()
        other[rises] += slack
        other[falls] -= slack if falls != rises else 2 * slack
        if result(other) != now:
            return False
    return True


def event_of(z):
    """The likeliest Event type, and the next one where that can change it (events.corrected)."""
    first, second = np.argsort(-z, kind="stable")[:2]
    return first, second if run.slug(TextModel.EVENTS[first]) == TERRORISM else None


def load(conn, path, slack=0.0):
    """Put a reader's answers in the table. Those that could come out differently on the worker's own processor are left to it.
    Returns (how many, how many are left)."""
    conn.execute(re.search(r"create table if not exists answers \(.*?\);", resources.files(__package__).joinpath("schema.sql").read_text(), re.S)[0])
    units = run.areas_of(conn)
    shows = placement.allowed(units, FINEST)["any"]
    taken = left = 0
    with (gzip.open if path.endswith(".gz") else open)(path, "rt", encoding="utf-8") as f:
        head = json.loads(next(f))
        while lines := list(itertools.islice(f, STEP)):
            rows = []
            for line in lines:
                if not line.endswith("\n"):  # a reader was stopped while it wrote this
                    break
                got = json.loads(line)
                z = np.array(got["logits"], np.float64)
                if head["answers"] == "place":
                    def shown(z, options=got["options"]):
                        likeliest = options[np.argmax(z)]
                        return (placement.shown_area(units, list(zip(options, softmax(z))), shows, held=False),
                                likeliest in units and likeliest not in placement.KASHMIR_UNITS)  # for the mark of a sensitive report
                    parts = [(shown, z)]
                else:
                    parts = [(event_of, z[:len(TextModel.EVENTS)]), (np.argmax, z[len(TextModel.EVENTS):][:len(KINDS)])]
                if not slack or all(steady(result, part, slack) for result, part in parts):
                    rows.append((got["read"], head["model"], got["logits"]))
                else:
                    left += 1
            with conn.transaction(), conn.cursor() as cur:
                cur.executemany("insert into answers (read, model, logits) values (%s, %s, %s) on conflict (read) do nothing", rows)
            taken += len(rows)
            run.log(f"{taken} loaded, {left} left to the worker")
    return taken, left


def main(args=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = p.add_subparsers(dest="command", required=True)
    c = commands.add_parser("inputs", help="write what the models would read")
    c.add_argument("folder")
    c.add_argument("--since", required=True, help="first day, as YYYY-MM-DD")
    c.add_argument("--until", default="9999-12-31", help="last day")
    c.add_argument("--models", default="text,place", help="text when only that model is new: the place answers of the last results still hold")
    c.add_argument("--sources", default=",".join(run.SOURCE_KEYS), help="only these Sources")
    c = commands.add_parser("load", help="put a reader's answers in the database")
    c.add_argument("file")
    c.add_argument("--slack", type=float, default=0.0, help="how far a raw answer may be off on another computer: an Article is left to the "
                   "worker's own model if that much, up or down, would change its area, or its Event type or kind")
    a = p.parse_args(args)
    with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as conn:
        if a.command == "load":
            return load(conn, a.file, a.slack)
        conn.execute("set default_transaction_read_only = on")
        if unknown := set(a.sources.split(",")) - set(run.SOURCE_KEYS):
            raise SystemExit(f"no such Source: {', '.join(sorted(unknown))}")
        with open(os.path.join(run.COLLECTOR, "text", "articles.jsonl"), "rb") as texts:
            return inputs(conn, texts, a.folder, a.since, a.until, a.models.split(","), a.sources.split(","))


if __name__ == "__main__":
    main()
