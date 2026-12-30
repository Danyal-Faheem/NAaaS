"""Worker: load new Articles, place each one, give it an Event type, and store the result. Newest day first."""
import datetime
import functools
import hashlib
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from importlib import resources

import numpy as np
import psycopg
from psycopg.types.json import Jsonb

from . import candidates, cases, events, evidence, feed, looser, names, placement
from .models import EVENT_LABELS, KINDS, NO_EVENT, REACH, MainPlaceModel, TextModel, sha256
from .resolve import Gazetteer
from .similar import Similar, group_all
from .text import read as split

DATA = os.environ.get("NAAAS_DATA", "/data")
COLLECTOR = os.environ.get("COLLECTOR_DATA", "/collector")
PROCESS_SINCE = os.environ.get("PROCESS_SINCE", "2026-12-15")  # the first day that is worked through
PROCESS_LATER = [m for m in os.environ.get("PROCESS_LATER", "").split(",") if m]  # months left out for now, as YYYY-MM
SHOWN_SINCE = os.environ.get("SHOWN_SINCE", PROCESS_SINCE)  # the first day on the site; earlier ones are prepared out of sight
STORIES = os.environ.get("STORIES") == "on"  # join the reports of one event, for nobody to see yet
CLAIM = int(os.environ.get("CLAIM", "24"))
# Articles worked on at the same time, each on MODEL_THREADS threads. Side by side on one thread each, the same cores get
# through more of them than with all threads on one Article, and the answers are the same.
POOL = ThreadPoolExecutor(int(os.environ.get("SIDE_BY_SIDE", "4")))
IDLE_SECONDS = 60
REREAD = 500  # texts read again in one step: about 3 seconds in Urdu and 5 in English
REREADING = 20  # seconds of such steps after every claim, which takes about 50 on one processor
PIPELINE = "3"  # raise when code changes what a result means, so every Article is processed again
# What the results of each news language are made with. A change in any of them processes that language's Articles again.
PLACES = {"place_model": "models/main-place.v3.onnx", "place_tokenizer": "models/main-place.v3.tokenizer.json",
          "gazetteer": "gazetteer/gazetteer.v8.json", "resolver_config": "gazetteer/resolver_config.v3.json"}
# Version 4 of the text model is better in the other languages. In English it is level, so English keeps version 3.
TEXT_V3, TEXT_V4 = ({"text_model": f"models/event-kind.{v}.onnx", "text_tokenizer": "models/event-kind.v3.tokenizer.json"} for v in ("v3", "v4"))
TEXT_READS = {TEXT_V3["text_model"]: ["links"], TEXT_V4["text_model"]: ["headline"]}  # what each learned to read, see models.TextModel
# No place model was tested on Sindhi and Pashto: names in the opening of an Article place it, or it stays only listed.
FILES = {"en": {**TEXT_V3, **PLACES}, "ur": {**TEXT_V4, **PLACES}, **{lang: {**TEXT_V4, "names": f"gazetteer/names.{lang}.{made}.json"} for lang, made in (("sd", "v3"), ("ps", "v2"))}}
# The map's areas: names, levels and parents, and in "retired" those that it had before, each with the area that it leads to. "pending":
# official areas that the map doesn't draw, each with the area whose page tells of it. Part of every run, because where an Article counts
# depends on this file.
AREAS = "boundaries/areas.v5.json"
TEHSIL_NAMES = "gazetteer/tehsil-names.v5.json"  # what can prove a tehsil, see evidence.py; the models don't use it
# For finding the same news from several Sources: the file for each language and the row in it. The models don't use it.
WORD_WEIGHTS = {"en": ("similar/word-weights.v1.npy", 0), "ur": ("similar/word-weights.v1.npy", 1),
                **{lang: (f"similar/word-weights.{lang}.v1.npy", 0) for lang in ("sd", "ps")}}
STORY_PAIRS = "stories/pairs.v1.npz"  # what decides whether two Articles report one event; opened only with the switch STORIES
TRANSLATIONS = "translations/headlines.v2.jsonl"  # headlines for the languages without a Source: {url, lang, title, md5}
SOURCES = [("geo", "Geo News", "en"), ("tribune", "Express Tribune", "en"),
           ("the_news", "The News", "en"), ("business_recorder", "Business Recorder", "en"), ("app", "APP", "en"),
           ("pakistan_today", "Pakistan Today", "en"), ("the_nation", "The Nation", "en"), ("aaj", "Aaj", "ur"),
           ("bol", "Bol", "ur"), ("roznama_dunya", "Roznama Dunya", "ur"), ("ninety_two_urdu", "92 News", "ur"),
           ("khabrain", "Khabrain", "ur"), ("ausaf", "Ausaf", "ur"),
           ("jang", "Jang", "ur"), ("independent_urdu", "Independent Urdu", "ur"), ("express_urdu", "Express Urdu", "ur"),
           ("mashriq", "Mashriq", "ur"), ("naibaat", "Nai Baat", "ur"), ("ummat", "Ummat", "ur"),
           ("brecorder_urdu", "Business Recorder Urdu", "ur"), ("aaj_english", "Aaj English", "en"),
           ("ninety_two_en", "92 News English", "en"), ("urdupoint_en", "UrduPoint English", "en"),
           ("mm_news", "MM News", "en"), ("propakistani", "ProPakistani", "en"),
           ("the_news_pk", "The News Pakistan", "en"),
           ("awami_awaz", "Awami Awaz", "sd"), ("pahenji_akhbar", "Pahenji Akhbar", "sd"),
           ("sindh_voice", "Sindh Voice", "sd"), ("voice_of_sindh", "Voice of Sindh", "sd"),
           ("khyber_pashto", "Khyber News Pashto", "ps"),
           ("afintl_pashto", "Afghanistan International Pashto", "ps"),
           ("chitral_times", "Chitral Times", "ur"),
           ("chitral_times_en", "Chitral Times English", "en"),
           ("chitral_express", "Chitral Express", "ur"),
           ("chitral_post", "Chitral Post", "ur"),
           ("chitral_today", "Chitral Today", "en"),
           ("zama_swat", "Zama Swat", "ur"),
           ("daily_ittehad", "Daily Ittehad", "en"),
           ("aeen", "Daily Aeen", "ur"),
           ("qudrat", "Daily Qudrat", "ur"),
           ("mashriq_quetta", "Mashriq Quetta", "ur"),
           ("quetta_voice", "Quetta Voice", "en"),
           ("atemad", "Daily Atemad", "ur"),
           ("baakhabar", "Daily Baakhabar", "ur"),
           ("awam_quetta", "Daily Awam Quetta", "ur"),
           ("pamir_times", "Pamir Times", "en"),
           ("sada_e_chinar", "Daily Sada-e-Chinar", "ur"),
           ("daily_sindhyar", "Daily Sindhyar", "sd"),
           ("juraat", "Juraat", "ur"),
           ("daily_islam", "Daily Islam", "ur"),
           ("abbtakk", "Abb Takk", "en"),
           ("surathal", "Surat-e-Haal", "ur"),
           ("business_report", "Daily Business Report", "ur"),
           ("sabah_news", "Sabah News", "ur"),
           ("jhelum_updates", "Jhelum Updates", "ur"),
           ("swat_live", "Swat Live", "ur"),
           ("tnn_urdu", "TNN Urdu", "ur"),
           ("tnn_english", "TNN English", "en"),
           ("public_news", "Public News", "ur"),
           ("suno_news", "Suno News", "ur"),
           ("aftab", "Daily Aftab", "ur"),
           ("roze_news", "Roze News", "ur"),
           ("frontier_post", "The Frontier Post", "en"),
           ("k21_news", "K21 News", "ur"),
           ("urdupoint_ur", "UrduPoint", "ur"),
           ("daily_hayat", "Daily Hayat", "ur"),
           ("daily_6am", "Daily 6AM", "en"),
           ("daily_independent", "Daily Independent", "en"),
           ("balochistan_pulse", "Balochistan Pulse", "en"),
           ("k2_times", "K2 Times", "ur"),
           ("mithankot", "Mithankot", "ur"),
           ("sahiwal_news", "Sahiwal News", "en"),
           ("aagah_digital", "Aagah Digital", "ur"),
           ("banah_tv", "Banah Valley News", "ur"),
           ("shaal_news", "Shaal News", "ps")]
SOURCE_KEYS = [key for key, _, _ in SOURCES]

# First which Articles, from the index alone: when a whole year is done, none is found before all were looked at. Four times
# as many as one claim, for the other workers that may hold some.
WAITING = """
  from articles a
  where a.day between %(since)s and %(newest)s and a.lang = any(%(languages)s) and a.run_id is distinct from %(runs)s ->> a.lang
    and to_char(a.day, 'YYYY-MM') <> all(%(later)s)
    and a.id not in (select f.article_id from failures f join articles x on x.id = f.article_id
                     where f.run_id = %(runs)s ->> x.lang and f.text_offset = x.text_offset and f.failed_at > now() - interval '1 day')
  order by a.day desc, a.published_at desc, a.id desc"""
NEXT = f"""
with waiting as materialized (select a.id {WAITING} limit 4 * %(claim)s)
select a.id, a.url, a.source, a.lang, a.title, a.dateline, a.text_offset, a.text_length, a.text_sha1
from articles a join waiting using (id)
order by a.day desc, a.published_at desc, a.id desc
limit %(claim)s for update of a skip locked"""


def log(message):
    print(time.strftime("%F %T"), message, flush=True)


def slug(name):
    return re.sub(r"[^a-z]+", "-", name.lower()).strip("-")


def path(name):
    return os.path.join(DATA, name)


def configs():
    """For each news language, the id of its run and what that run is made with."""
    hashes = {name: sha256(path(name)) for files in (*FILES.values(), {"areas": AREAS}) for name in files.values()}
    out = {}
    for lang, files in FILES.items():
        config = {"pipeline": PIPELINE, "areas": hashes[AREAS], **{k: hashes[name] for k, name in files.items()}}
        if "names" in files:
            config["names_rule"], config["looser_rule"] = names.RULE, looser.RULE
        if lang in events.SHOOTOUT:
            config["events_rule"] = events.RULE
        if (reads := sorted(TEXT_READS[files["text_model"]])) != ["links"]:
            config["text_reads"] = reads
        out[lang] = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()[:12], config
    return out


LOCK_WAIT = "3s"  # the longest that readers wait behind a change of a table


def make_tables(cur):
    """The tables as schema.sql has them. Only when that file changed: an `alter table` waits for whoever is reading the
    table, and whoever comes later waits for it, so the whole site would stand still behind one slow reader."""
    sql = resources.files(__package__).joinpath("schema.sql").read_text()
    version = hashlib.sha256(sql.encode()).hexdigest()[:16]
    if cur.execute("select to_regclass('meta')").fetchone()[0]:
        if cur.execute("select value from meta where key = 'schema'").fetchone() == (version,):
            return
    cur.execute(f"set local lock_timeout = '{LOCK_WAIT}'")
    cur.execute(sql)
    cur.execute("insert into meta values ('schema', %s) on conflict (key) do update set value = excluded.value", (Jsonb(version),))


def check_first_day():
    """Every month left out must lie before the first day on the site: its English and Urdu news never gets a result, so the
    site would show whole months of zeros, and its other news without having looked at it."""
    if PROCESS_LATER and SHOWN_SINCE[:7] <= (last := max(PROCESS_LATER)):
        raise SystemExit(f"SHOWN_SINCE is {SHOWN_SINCE}, but {last} is one of the months in PROCESS_LATER, whose news isn't read. "
                         f"Set SHOWN_SINCE to a day after {last}, or take the months from its own on out of PROCESS_LATER.")


def patiently(step, *args):
    """Do it, and again after a pause while a reader holds a table that it has to change."""
    while True:
        try:
            return step(*args)
        except psycopg.errors.LockNotAvailable:
            log("a reader holds a table that has to change; trying again")
            time.sleep(10)


def prepare(conn, units):
    """Create tables, load reference data and register the runs. Returns the run id of each news language. In steps: a changed
    table stays closed to every reader until its transaction ends, and the marks of a year take minutes. Until those are
    done, the marks before them count, so nothing may be processed before this returns."""
    runs = configs()
    boundaries = on_map()
    areas = sorted(boundaries["areas"], key=lambda a: a["level"])
    check_areas(units, areas, boundaries.get("retired", {}), boundaries.get("pending", []))
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("select pg_advisory_xact_lock(4800)")
        make_tables(cur)
    if grouped := group_all(conn):
        log(f"copy groups worked out from the stored pairs: {grouped} Articles")
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("select pg_advisory_xact_lock(4800)")
        cur.executemany("insert into sources (id, name, lang) values (%s, %s, %s) "
                        "on conflict (id) do update set name = excluded.name, lang = excluded.lang", SOURCES)
        cur.executemany("insert into event_types values (%s, %s, %s) on conflict (id) do nothing",
                        [(slug(n), n, i) for i, n in enumerate(EVENT_LABELS)])
        cur.executemany("insert into areas (id, level, name_en, name_ur, parent, names, counted) values (%s, %s, %s, %s, %s, %s, %s) "
                        "on conflict (id) do update set level = excluded.level, name_en = excluded.name_en, name_ur = excluded.name_ur, "
                        "parent = excluded.parent, names = excluded.names, counted = excluded.counted, leads_to = null",
                        [(a["id"], a["level"], a["name_en"], a["name_ur"], a["parent"], Jsonb(names_of(a)), a.get("counted", True)) for a in areas])
        retire(cur, [a["id"] for a in areas], boundaries.get("retired", {}))
        cur.executemany("insert into runs (id, config) values (%s, %s) on conflict (id) do nothing",
                        [(run_id, Jsonb(config)) for run_id, config in runs.values()])
        for key, value in (("boundary_version", boundaries["boundary_version"]), ("pending", boundaries.get("pending", [])),
                           ("runs", {lang: run_id for lang, (run_id, _) in runs.items()}),
                           ("shown_since", SHOWN_SINCE), ("placed_languages", placement.languages("all")),
                           ("surest_languages", placement.languages("surest"))):
            cur.execute("insert into meta values (%s, %s) on conflict (key) do update set value = excluded.value",
                        (key, Jsonb(value)))
    with conn.transaction():
        conn.execute("select pg_advisory_xact_lock(4800)")
        marks_count_by(conn, {lang: evidence.words_version(lang) for lang in runs})
        if cases.forget(conn):
            placement.settle(conn)
    return {lang: run_id for lang, (run_id, _) in runs.items()}


def on_map():
    with open(path(AREAS), encoding="utf-8") as f:
        return json.load(f)


def retire(cur, areas, retired):
    """Take the areas off the map that the file no longer has. One that the file says nothing about, such as a new area after a
    step back to an older map, leads to the area around it. Results that show one go along at once, or the site couldn't name
    their place; where its successor is a tehsil that isn't on offer, that one's district has them."""
    to = {}
    for area, parent in cur.execute("select id, parent from areas where id <> all(%s) order by level", (areas,)).fetchall():
        to[area] = retired.get(area) or to.get(parent, parent)  # the area around it can be gone as well
    if None in to.values():
        raise SystemExit("a province is gone from the map, and the areas file doesn't say where it leads")
    cur.executemany("update areas set leads_to = %s, shown = null where id = %s", [(successor, area) for area, successor in to.items()])
    cur.execute("update extractions e set shown_id = case when t.level < %s or t.shown is not null then t.id else t.parent end "
                "from areas a join areas t on t.id = a.leads_to where a.id = e.shown_id", (placement.TEHSIL,))
    placement.settle(cur)
    hidden = setting(cur, "hidden", [])
    if any(area in to for *_, area in hidden):
        keep(cur, "hidden", [[lang, level, to.get(area, area)] for lang, level, area in hidden])


def names_of(area):
    """The area's names by language, the Urdu one among them. English is the name that every area has."""
    names = {"ur": area["name_ur"], **area.get("names", {})}
    return {lang: name for lang, name in names.items() if name}


def check_areas(units, areas, retired={}, pending=()):
    """The map's areas and the place list must describe the same hierarchy, or Articles would land on areas that don't exist."""
    place = lambda area: (area["level"], area["parent"])
    listed = {i: place(unit) for i, unit in units.items() if i not in placement.KASHMIR_UNITS}
    drawn = {a["id"]: place(a) for a in areas}
    if wrong := sorted(i for i in listed.keys() | drawn.keys() if listed.get(i) != drawn.get(i)):
        raise SystemExit(f"{len(wrong)} areas differ from the place list, such as {wrong[0]}")
    if wrong := [i for i, (level, parent) in drawn.items() if (drawn[parent][0] if parent in drawn else 0) != level - 1]:
        raise SystemExit(f"{len(wrong)} areas don't lie in one of the next larger level, such as {wrong[0]}")
    if wrong := [i for i, successor in retired.items() if i in drawn or successor not in drawn]:
        raise SystemExit(f"{len(wrong)} areas are both retired and on the map, or lead to one that isn't, such as {wrong[0]}")
    if wrong := [p["id"] for p in pending if p["id"] in drawn or p["leads_to"] not in drawn]:
        raise SystemExit(f"{len(wrong)} Pending areas are on the map, or lead to an area that isn't, such as {wrong[0]}")


def areas_of(conn):
    """The areas on the map, as the database holds them. The place list's two others are never counted as areas."""
    return {i: {"level": level, "parent": parent, "counted": counted}
            for i, level, parent, counted in conn.execute("select id, level, parent, counted from areas where leads_to is null")}


def setting(conn, key, default):
    row = conn.execute("select value from meta where key = %s", (key,)).fetchone()
    return row[0] if row else default


def keep(conn, key, value):
    conn.execute("insert into meta values (%s, %s) on conflict (key) do update set value = excluded.value", (key, Jsonb(value)))


def marks_count_by(conn, words):
    """Which version of each language's sensitive words the search goes by. A mark that earlier words made says nothing until the
    text has been read again, so till then no search finds the Article."""
    if setting(conn, "words", None) != words:
        keep(conn, "words", words)
        conn.execute("update articles a set held = held_now(e, a) from extractions e where e.article_id = a.id "
                     "and a.held is distinct from held_now(e, a)")
        placement.settle(conn)


def in_force(conn):
    """{language: {area: its level's setting}}, as redisplay() left it on the areas. Whatever places an Article asks here."""
    shows = {}
    for area, langs in conn.execute("select id, shown from areas where shown is not null"):
        for lang, state in langs.items():
            shows.setdefault(lang, {})[area] = state
    return shows


def redisplay(conn, units, runs, display=placement.DISPLAY):
    """Put the rule for the shown area in force and work these runs' stored results out again, when anything it depends on
    changed. Returns how many moved, or None. Results of an earlier run stay as they were until the Article is processed
    again, unless their area is no longer shown: the rule was set for these runs' models, and the version before this one
    must find its own results unchanged if we go back to it."""
    with conn.transaction(), conn.cursor() as cur, conn.cursor(name="results") as results:
        for lock in (4800, 4801, 4802, 4803):  # waits for the claim being processed, which uses the rule before, and for the
            cur.execute("select pg_advisory_xact_lock(%s)", (lock,))  # loader, the comparison and Stories: they change the same Articles
        made = {lang: [run_id, evidence.version(lang)] for lang, run_id in runs.items()}
        for (lang,) in cur.execute("select distinct a.lang from extractions e join articles a on a.id = e.article_id where "
                                   "e.run_id = %s ->> a.lang and a.run_id is not null and (e.words is null or e.proof is distinct from "
                                   "%s ->> a.lang and not coalesce(e.proof = any(%s), false))",
                                   (Jsonb(runs), Jsonb({lang: evidence.version(lang) for lang in runs}), list(evidence.KEPT))).fetchall():
            made[lang][1] = None  # some texts are still to be read: half of them would look like a change in the news
        shows = placement.allowed(units, display, setting(conn, "hidden", []), made, setting(conn, "looser_off", []))
        outcome = hashlib.sha256(json.dumps(shows, sort_keys=True).encode()).hexdigest()[:12]
        rule = {"rule": placement.RULE, "runs": runs, "shows": outcome}
        if setting(conn, "display", None) == rule:
            return None
        moved = []
        results.itersize = 2000  # read in steps: a year of results doesn't fit in memory
        for article_id, source, lang, options, shown, processed, *found in results.execute(
                "select e.article_id, a.source, a.lang, e.place_options, e.shown_id, e.processed_at, e.named, "
                "e.held, e.reach from extractions e join articles a on a.id = e.article_id where e.run_id = %s ->> a.lang", (Jsonb(runs),)):
            if (new := placement.shown_area(units, options, shows.get(lang, {}), source, *found)) != shown:
                moved.append((new, article_id, processed))
        # A result stored since we read it already follows the new rule.
        cur.executemany("update extractions set shown_id = %s where article_id = %s and processed_at = %s", moved)
        n = len(moved)
        for lang in shows:  # earlier runs: up to the first area still shown
            for level in range(max(u["level"] for u in units.values()), 0, -1):  # from the smallest: one step may lead to another
                gone = [area for area, u in units.items() if u["level"] == level and area not in shows[lang]]
                cur.execute("update extractions e set shown_id = s.parent from articles a, areas s where a.id = e.article_id "
                            "and s.id = e.shown_id and a.lang = %s and e.shown_id = any(%s)", (lang, gone))
                n += cur.rowcount
        by_area = {}
        for lang, states in shows.items():
            for area, state in states.items():
                by_area.setdefault(area, {})[lang] = state
        cur.execute("update areas set shown = null where shown is not null")
        cur.executemany("update areas set shown = %s where id = %s", [(Jsonb(langs), area) for area, langs in by_area.items()])
        placement.settle(cur)
        keep(conn, "display", rule)
        return n


def switch(conn, units, runs, hidden, display=placement.DISPLAY):
    """Switch levels off by hand, or on again. hidden is the whole list, as placement.allowed() takes it. It outlasts
    restarts and new runs."""
    with conn.transaction():  # stopped halfway, the setting would say what the map doesn't do
        keep(conn, "hidden", hidden)
        return redisplay(conn, units, runs, display) or 0


def look(article_id, *text):
    """What the text itself says. A fault here costs the Article its tehsil, not its place."""
    try:
        return evidence.read(*text)
    except Exception as e:
        log(f"article {article_id}: text not checked: {type(e).__name__}")
        return None, None


START = ("infinity", "infinity", 0)  # above every Article, in the order of the lists


def reread(conn, units, runs, texts, below=START, unread=None):
    """Look again at texts that were read with another version of the check or its words, the newest day first: until then no
    search finds them, and the days on the site are the newest. No model runs, and an Article moves at once if it must. Returns
    the place in the order to go on below, or None when all are done. A text that can't be read
    now is left for another time, and its Article's id added to `unread`. An Article that changed since its result has no
    run_id: it gets a new result anyway, and the old one must not carry what the new headline says."""
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("select pg_advisory_xact_lock_shared(4800)")
        shows = in_force(conn)
        rows = cur.execute(
            "select e.article_id, a.url, a.source, a.lang, a.title, a.dateline, a.text_offset, a.text_length, a.text_sha1, "
            "e.place_options, e.event_type, e.reach, a.day, a.published_at from extractions e join articles a on a.id = e.article_id where "
            "e.run_id = %(runs)s ->> a.lang and a.run_id is not null "
            "and (e.proof is distinct from %(proof)s ->> a.lang or e.words is distinct from %(words)s ->> a.lang) "
            "and (a.day, a.published_at, a.id) < (%(day)s::date, %(published)s::timestamptz, %(id)s) "
            "order by a.day desc, a.published_at desc, a.id desc limit %(step)s for update of e",
            {"runs": Jsonb(runs), "proof": Jsonb({lang: evidence.version(lang) for lang in runs}),
             "words": Jsonb({lang: evidence.words_version(lang) for lang in runs}),
             **dict(zip(("day", "published", "id"), below)), "step": REREAD}).fetchall()
        changed, left = [], []
        for article_id, url, source, lang, title, dateline, offset, length, text_sha1, options, event_type, reach, *_ in rows:
            try:
                body = feed.read_body(texts, offset, length, url, text_sha1)
            except Exception as e:
                if not isinstance(e, feed.StaleText) or not feed.loaded(conn, texts, SOURCE_KEYS):  # it may be elsewhere in a new file
                    left.append(article_id)
                    continue
                log(f"article {article_id}: its text is gone")  # for good, and its language's tehsils can't wait for it
                found = None, None
            else:
                found = look(article_id, source, lang, title, body, dateline, options, event_type)
            changed.append((placement.shown_area(units, options, shows.get(lang, {}), source, *found, reach), *found,
                            evidence.version(lang), evidence.words_version(lang), article_id))
        cur.executemany("update extractions set shown_id = %s, named = %s, held = %s, proof = %s, words = %s "
                        "where article_id = %s", changed)
        cases.note(cur, [article_id for *_, article_id in changed])
        placement.settle(cur)
    if left:
        log(f"{len(left)} texts not read, to be tried again")
        if unread is not None:
            unread += left
    return (*rows[-1][-2:], rows[-1][0]) if rows else None


@functools.cache
def text_model(*files, run=True):
    """Loaded once, whichever languages use it."""
    return TextModel(*map(path, files), reads=TEXT_READS[files[0]], run=run)


@functools.cache
def places(gazetteer, config, *model, run=True):
    """The place list, its settings and the place model. Loaded once too: English and Urdu have different text models, but these in common."""
    cfg = json.load(open(path(config), encoding="utf-8"))
    return Gazetteer(path(gazetteer), cfg), cfg, MainPlaceModel(*map(path, model), run=run)


# A model's answers, each with a fingerprint of what the model read. A new run asks a model again only when it would read
# something else. So a new place list costs the models only the Articles in which it changes the options. Answers that were
# worked out ahead of the worker (ahead.py) are found by the same fingerprint, and the result says that it holds one.
PLACE_ANSWER = ("main_id", "main_confidence", "place_options", "place_read", "place_ahead")
TEXT_ANSWER = ("event_type", "event_confidence", "event_options", "kind", "reach", "text_read", "text_ahead")


def fingerprint(model, *read):
    return hashlib.sha1(json.dumps([PIPELINE, model.version, *read], ensure_ascii=False).encode()).hexdigest()


def text_input(text, source, title, body, dateline):
    """(headline, body, what of them the text model reads, the fingerprint of that)"""
    title, body, _ = split(source, title, body, dateline, links="links" in text.reads)
    parts = (title, body) if "headline" in text.reads else (body,)
    return title, body, "\n".join(parts), fingerprint(text, *parts)


def finder(conn):
    """A function that gives the raw answer worked out ahead for a fingerprint, or None. Where there is none the model is asked."""
    def find(read):
        row = conn.execute("select logits from answers where read = %s", (read,)).fetchone()
        return row and np.array(row[0], np.float32).astype(np.float64)  # just as the model itself hands them on
    return find


def forget(conn, runs):
    """Drop the answers of models that these runs don't have, but not the latest: those may be for the worker's next version."""
    if n := conn.execute("delete from answers where loaded_at < now() - interval '14 days' and model not in "
                         "(select file.value from runs r, jsonb_each_text(r.config) file where r.id = any(%s))", (list(runs.values()),)).rowcount:
        log(f"dropped {n} answers of models that are gone")


def asked(model, read, ahead, *what):
    """(the model's answer, whether it was worked out ahead)"""
    z = ahead and ahead(read)
    return (model(*what), False) if z is None else (model.answers(z), True)


def text_answer(text, source, lang, title, body, dateline, last, ahead=None):
    title, body, what, read = text_input(text, source, title, body, dateline)
    if last.get("text_read") == read:
        answer = {k: last[k] for k in TEXT_ANSWER}
    else:
        (p_event, p_kind, p_reach), was_ahead = asked(text, read, ahead, what)
        answer = {"text_read": read, "text_ahead": was_ahead, "event_confidence": float(p_event.max()), "kind": KINDS[int(np.argmax(p_kind))],
                  "event_options": {slug(n): round(float(p), 5) for n, p in zip(TextModel.EVENTS, p_event)},
                  "reach": None if p_reach is None else {n: round(float(p), 5) for n, p in zip(REACH, p_reach)}}
    # Always from the model's own answer: the last result may hold what an earlier rule made of it.
    event = events.corrected(answer["event_options"], lang, title, body)
    return {**answer, "event_type": None if event == slug(NO_EVENT) else event}


class Extractor:
    """run=False: without the models themselves, only for what they would read."""
    ahead = None  # looks up an answer that was worked out ahead, by fingerprint

    def __init__(self, files, ahead=None, run=True):
        self.gaz, self.cfg, self.place = places(*(files[k] for k in ("gazetteer", "resolver_config", "place_model", "place_tokenizer")), run=run)
        self.text = text_model(files["text_model"], files["text_tokenizer"], run=run)
        self.ahead = ahead

    def __call__(self, source, lang, title, body, dateline, last):
        answer = text_answer(self.text, source, lang, title, body, dateline, last, self.ahead)
        title, body, ranked, options = self.offered(source, title, body, dateline)
        return {**self.main_place(title, body, options, last), **answer,
                "mentions": [(p["id"], p["lead"], p["body"]) for p in ranked]}

    def offered(self, source, title, body, dateline):
        """(headline, body, the places in them, the options that the place model chooses from)"""
        title, body, cut_off = split(source, title, body, dateline)
        ranked = candidates.rank(self.gaz, candidates.mentions(self.gaz, self.cfg, title, body, f"{dateline or ''}\n{cut_off}"))
        return title, body, ranked, candidates.options(self.gaz, ranked)

    def main_place(self, title, body, options, last):
        read = fingerprint(self.place, title, body, options)
        if last.get("place_read") == read:
            return {k: last[k] for k in PLACE_ANSWER}
        p_place, was_ahead = asked(self.place, read, self.ahead, title, body, [label for _, label in options])
        return {"place_read": read, "place_ahead": was_ahead, "main_id": options[int(np.argmax(p_place))][0], "main_confidence": float(p_place.max()),
                "place_options": [[pid, round(float(p), 5)] for (pid, _), p in zip(options, p_place)]}


class NamesExtractor:
    """For a language without a place model: the one place that the opening names beyond doubt, "OUTSIDE_PAKISTAN" for an Article
    that is only about events abroad, a looser answer for one that reports an event and has neither, or none."""
    ahead = None

    def __init__(self, files, ahead=None):
        self.ahead = ahead
        self.names = names.Names(path(files["names"]), {a["id"]: a for a in on_map()["areas"]})
        self.looser = looser.Looser(self.names)
        self.text = text_model(files["text_model"], files["text_tokenizer"])

    def __call__(self, source, lang, title, body, dateline, last):
        told = text_answer(self.text, source, lang, title, body, dateline, last, self.ahead)
        area, sure = self.names.place(source, title, body) or ("OUTSIDE_PAKISTAN" if self.names.abroad(source, title, body) else "UNPLACED"), 1.0
        event = told["event_type"]  # without one it isn't counted anyway
        if area == "UNPLACED" and event and (guess := self.looser.place(source, title, body, event)):
            area, sure = guess, placement.LOOSER
        return {"main_id": area, "main_confidence": sure, "place_options": [[area, sure]], "place_read": None, "place_ahead": False, **told, "mentions": []}


def store(cur, article_id, lang, run_id, text_sha1, title, r, found):
    cur.execute(
        "insert into extractions (article_id, run_id, text_sha1, title_md5, main_id, main_confidence, place_options, "
        "shown_id, event_type, event_confidence, event_options, kind, named, held, proof, words, place_read, text_read, reach, place_ahead, text_ahead) "
        "values (%s, %s, %s, md5(%s), %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) on conflict (article_id) do update set "
        "run_id = excluded.run_id, text_sha1 = excluded.text_sha1, title_md5 = excluded.title_md5, main_id = excluded.main_id, "
        "main_confidence = excluded.main_confidence, place_options = excluded.place_options, "
        "shown_id = excluded.shown_id, event_type = excluded.event_type, "
        "event_confidence = excluded.event_confidence, event_options = excluded.event_options, kind = excluded.kind, "
        "named = excluded.named, held = excluded.held, proof = excluded.proof, words = excluded.words, "
        "place_read = excluded.place_read, text_read = excluded.text_read, reach = excluded.reach, "
        "place_ahead = excluded.place_ahead, text_ahead = excluded.text_ahead, "
        "processed_at = now()",
        (article_id, run_id, text_sha1, title, r["main_id"], r["main_confidence"], Jsonb(r["place_options"]), r["shown_id"],
         r["event_type"], r["event_confidence"], Jsonb(r["event_options"]), r["kind"], *found, evidence.version(lang),
         evidence.words_version(lang), r["place_read"], r["text_read"], r["reach"] and Jsonb(r["reach"]),
         r.get("place_ahead", False), r.get("text_ahead", False)))
    cur.execute("delete from mentions where article_id = %s", (article_id,))
    cur.executemany("insert into mentions values (%s, %s, %s, %s)", [(article_id, *m) for m in r["mentions"]])


def read_status():
    try:
        with open(os.path.join(COLLECTOR, "status.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        log(f"collector status not read: {type(e).__name__}")
        return {}


def update_sources(conn, status):
    states = feed.source_states(status, SOURCE_KEYS, time.time())
    with conn.transaction(), conn.cursor() as cur:
        cur.executemany("update sources set state = %s, note = %s where id = %s",
                        [(state, note, key) for key, (state, note) in states.items()])
        cur.execute("update sources s set last_collected_at = "
                    "(select max(fetched_at) from articles a where a.source = s.id)")
        followed = [key for key, (state, _) in states.items() if state == "ok"]  # one just added isn't quiet yet
        cur.execute("update sources s set state = 'quiet', note = 'We reach it, but found nothing new for 24 hours' "
                    "where id = any(%s) and not exists (select 1 from articles a where a.source = s.id "
                    "and a.day >= (now() at time zone 'Asia/Karachi')::date - 1 "
                    "and (a.published_at > now() - interval '24 hours' or not a.time_known))", (followed,))


HOURS = feed.Hours()


def update_collection_days(conn, status):
    now = datetime.datetime.now(datetime.timezone.utc)
    try:
        HOURS.follow(os.path.join(COLLECTOR, "coverage", "coverage_hourly.jsonl"))
    except OSError as e:
        log(f"collector hours not read: {type(e).__name__}")
        return
    states = feed.source_states(status, SOURCE_KEYS, time.time())
    archives, unread = feed.read_archives(status, SOURCE_KEYS, {key for key, (state, _) in states.items() if state == "blocked"})
    since = datetime.date.fromisoformat(SHOWN_SINCE)
    doubtful = {source: {day: doubt for day, doubt in days.items() if day >= since}
                for source, days in feed.doubtful_days(HOURS, now).items() if source in SOURCE_KEYS and source not in unread}
    with conn.transaction(), conn.cursor() as cur:
        cur.executemany("insert into collection_days values (%s, %s, %s) on conflict (day) do update set "
                        "hours = excluded.hours, possible = excluded.possible", feed.collection_days(HOURS, now))
        held = {(source, day): n for source, day, n in cur.execute(
            "select source, day, count(*) from articles where day >= %s::date - 21 group by 1, 2", (SHOWN_SINCE,))}
        cur.execute("delete from missing_days where source <> all(%s)", (list(unread),))
        cur.executemany("insert into missing_days values (%s, %s)", feed.missing_days(doubtful, held, archives))
        cur.executemany("update sources set first_day = %s where id = %s",
                        [(max(day, since), source) for source, day in feed.first_days(doubtful, held, archives).items()])


def load_translations(conn):
    """Put the translated headlines in the database when their file is new. Only those whose Article still has the headline
    that was translated are ever shown, and the summary for the web app counts only those."""
    version = sha256(path(TRANSLATIONS)) if os.path.exists(path(TRANSLATIONS)) else None
    with conn.transaction(), conn.cursor() as cur:
        cur.execute("select pg_advisory_xact_lock(4800)")
        got = cur.execute("select value from meta where key = 'translations'").fetchone()
        if got and got[0] == version:
            return None
        cur.execute("delete from translations")
        if version:
            with open(path(TRANSLATIONS), encoding="utf-8") as f:
                rows = [json.loads(line) for line in f]
            cur.executemany("insert into translations (article_id, lang, title, title_md5) "
                            "select id, %(lang)s, %(title)s, %(md5)s from articles where url = %(url)s", rows)
        summary = {lang: {"from": first.isoformat(), "to": last.isoformat(), "articles": n} for lang, first, last, n in cur.execute(
            "select t.lang, min(a.day), max(a.day), count(*) from translations t join articles a on a.id = t.article_id "
            "where t.title_md5 = md5(a.title) group by t.lang")}
        for key, value in (("translations", version), ("translated", summary)):
            cur.execute("insert into meta values (%s, %s) on conflict (key) do update set value = excluded.value", (key, Jsonb(value)))
    return summary


def waiting(runs, newest=datetime.date.max):
    """Which Articles still have to be read, for WAITING and NEXT."""
    return {"since": PROCESS_SINCE, "newest": newest, "later": PROCESS_LATER, "runs": Jsonb(runs), "languages": list(runs)}


def newest_waiting(conn, runs):
    """The latest day with an Article to read, or None. A claim that starts there needn't pass everything already read."""
    return (conn.execute(f"select a.day {WAITING} limit 1", waiting(runs)).fetchone() or (None,))[0]


def process(conn, extractors, units, runs, texts, newest=datetime.date.max):
    """Handle one claim of Articles. Returns (done, failed). A bad Article is recorded and passed over."""
    failed, answers, stored = 0, PLACE_ANSWER + TEXT_ANSWER, []

    def work(row, body):
        """(result, what the text itself says), or (what went wrong, None)"""
        article_id, _, source, lang, title, dateline, *_ = row
        try:
            if isinstance(body, Exception):
                raise body
            result = extractors[lang](source, lang, title, body, dateline, last.get(article_id, {}))
        except Exception as e:
            return e, None
        return result, look(article_id, source, lang, title, body, dateline, result["place_options"], result["event_type"])

    with conn.transaction(), conn.cursor() as cur:
        cur.execute("select pg_advisory_xact_lock_shared(4800)")  # the rule can't change before this claim is stored
        shows = in_force(conn)
        rows = cur.execute(NEXT, {**waiting(runs, newest), "claim": CLAIM}).fetchall()
        bodies = [body_of(texts, *row) for row in rows]
        last = {article_id: dict(zip(answers, given)) for article_id, *given in cur.execute(
            f"select article_id, {', '.join(answers)} from extractions where article_id = any(%s)", ([row[0] for row in rows],))}
        for row, (result, found) in zip(rows, POOL.map(work, rows, bodies)):
            article_id, _, source, lang, title, _, offset, _, text_sha1 = row
            if isinstance(e := result, Exception):
                failed += 1
                log(f"article {article_id} failed: {type(e).__name__}")
                cur.execute("insert into failures (article_id, run_id, text_offset, error) values (%s, %s, %s, %s) "
                            "on conflict (article_id) do update set run_id = excluded.run_id, "
                            "text_offset = excluded.text_offset, error = excluded.error, failed_at = now()",
                            (article_id, runs[lang], offset, f"{type(e).__name__}: {e}"[:500]))
                continue
            result["shown_id"] = placement.shown_area(units, result["place_options"], shows.get(lang, {}), source, *found, result["reach"])
            store(cur, article_id, lang, runs[lang], text_sha1, title, result, found)
            cur.execute("delete from failures where article_id = %s", (article_id,))
            stored.append(article_id)
        cases.note(cur, stored)
        placement.settle(cur)
    return len(rows) - failed, failed


def body_of(texts, article_id, url, source, lang, title, dateline, offset, length, text_sha1):
    """The Article's text, or what went wrong in reading it."""
    try:
        return feed.read_body(texts, offset, length, url, text_sha1)
    except Exception as e:
        return e


def compare(conn, similar, text_path):
    """Find Articles with nearly the same text. Lists can do without it, so a fault here must not stop the rest."""
    try:
        with open(text_path, "rb") as texts:
            return similar.update(conn, texts, PROCESS_SINCE, PROCESS_LATER, SHOWN_SINCE)
    except Exception as e:
        log(f"similar news not compared: {type(e).__name__}: {str(e)[:200]}")
        return 0


def open_stories(similar):
    """The step that joins reports of one event, or None while it is switched off: then nothing of it is loaded, and its file
    needn't be there. The news can do without it, so a bad file only leaves it out."""
    if STORIES:
        try:
            from .stories import Stories
            return Stories(path(STORY_PAIRS), similar.weights)
        except Exception as e:
            log(f"stories left out: {type(e).__name__}: {str(e)[:200]}")


def join(conn, stories, text_path):
    """One turn of joining the reports of one event. Returns whether there is more to do. A fault here must not stop the rest."""
    try:
        with open(text_path, "rb") as texts:
            return stories.update(conn, texts, SHOWN_SINCE, PROCESS_LATER)
    except Exception as e:
        log(f"stories not formed: {type(e).__name__}: {str(e)[:200]}")
        return False


def main():
    check_first_day()
    conn = psycopg.connect(os.environ["DATABASE_URL"], autocommit=True)
    # Before the database changes, so a bad model file leaves the last version's results in place.
    loaded_files, similar = {}, Similar({lang: (path(name), row) for lang, (name, row) in WORD_WEIGHTS.items()})
    stories = open_stories(similar)
    for files in FILES.values():  # languages share in memory what they have in common, see text_model and places
        if (key := tuple(files.values())) not in loaded_files:
            loaded_files[key] = (NamesExtractor if "names" in files else Extractor)(files, finder(conn))
    extractors = {lang: loaded_files[tuple(files.values())] for lang, files in FILES.items()}
    evidence.load(extractors["en"].gaz, extractors["en"].cfg, path(TEHSIL_NAMES))
    runs = patiently(prepare, conn, extractors["en"].gaz.units)
    units = areas_of(conn)
    if (moved := redisplay(conn, units, runs)) is not None:
        log(f"new display rule: {moved} Articles moved")
    forget(conn, runs)
    log(f"ready runs={runs} since={PROCESS_SINCE} later={','.join(PROCESS_LATER) or 'none'} shown={SHOWN_SINCE}")
    text_path = os.path.join(COLLECTOR, "text", "articles.jsonl")
    done, failed, started, checked, joined, translated = 0, 0, time.time(), 0.0, 0.0, False
    reading, below, unread = True, START, []
    while True:
        if time.time() - checked > IDLE_SECONDS:
            loaded = skipped = 0
            while (batch := feed.ingest(conn, text_path, SOURCE_KEYS)) != (0, 0):
                loaded, skipped = loaded + batch[0], skipped + batch[1]
            if loaded >= feed.BATCH:  # until the database counts again, it plans its queries for the table as it was
                conn.execute("analyze articles, extractions")
            if not translated:  # after the first load, because a headline needs its Article
                translated = True
                if (summary := load_translations(conn)) is not None:
                    log(f"translated headlines: {summary}")
            status = read_status()
            update_sources(conn, status)
            update_collection_days(conn, status)
            compared = compare(conn, similar, text_path)
            if unread:  # the file has been loaded since
                reading, below, unread = True, START, []
            newest = newest_waiting(conn, runs)
            checked = time.time()
            log(f"loaded={loaded} skipped={skipped} compared={compared} done={done} failed={failed} "
                f"per_article={(checked - started) / max(done, 1):.2f}s")
        with open(text_path, "rb") as texts:
            n, bad = process(conn, extractors, units, runs, texts, newest) if newest else (0, 0)
            until = time.time() + REREADING
            while reading:  # beside the news, which may be waiting for days: no model runs for this
                reading = (below := reread(conn, units, runs, texts, below, unread)) is not None
                if not reading and (moved := redisplay(conn, units, runs)) is not None:
                    log(f"all texts read with the present check: {moved} Articles moved")
                if time.time() >= until:
                    break
        busy, joining = n + bad > 0 or reading, False
        if stories is not None and (not busy or time.time() - joined > IDLE_SECONDS):  # each turn looks through all Articles
            joining, joined = join(conn, stories, text_path), time.time()
        done, failed = done + n, failed + bad
        if not busy and not joining:
            time.sleep(IDLE_SECONDS)


if __name__ == "__main__":
    main()
