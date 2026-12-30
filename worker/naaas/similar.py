"""Find Articles with nearly the same text, so that a list can show them as one entry.

Outlets often print the same press release or agency report, each under its own headline. Two Articles match when enough of
their wording is the same, counting a rare word for more than a common one. The place and Event type play no part, and no
count changes: an entry is only a way to list Articles.

One Source also publishes a report again at a new address, when it was updated or for the printed paper. Those are versions. But it
prints nearly the same words on purpose too, such as every day's prices or two arrests in one town, so its own Articles have to
agree in more than those of two Sources: see is_version().
"""
import hashlib
import re
import zlib
from collections import Counter, OrderedDict, namedtuple
from datetime import date, datetime, timedelta, timezone
from itertools import groupby

import numpy as np
from psycopg.types.json import Jsonb

from . import placement
from .feed import StaleText, read_body
from .text import model_input
from .textnorm import fold_phrase

# By news language. Raise one when code changes which of its Articles match, so that all of them are compared again.
RULE = {"en": "3", "ur": "4", "sd": "2", "ps": "3"}
MATCH = 0.75  # lowest score of a match: the body's (0 to 1), plus a share of the headline's
HEADLINE = 0.4
# What a body's score is divided by. Pashto's word weights come from few Articles, all of one Source in the dialect of Peshawar.
# Many everyday words of the others count as rare there, so the same report scores lower.
FULL = {"ps": 0.6}
WORTH_A_LOOK = 0.5  # of the same score: two Articles of one Source with less aren't looked at more closely
# Pashto reports write prices and dates in words, which nothing here reads. So one Source's prices of two days look like an update.
ONE_DAY = frozenset({"ps"})  # versions are only looked for within a day
SHORT = 80  # words. Two such reports can be about two events and differ in one name
MOST_WORDS = 400  # of the body; a longer report adds background that others leave out
FEWEST_WORDS = 20  # with fewer there is too little to go by
DAY = timedelta(days=1)  # Publication dates may be this far apart
RECENT = timedelta(days=2)  # today and the days this far back are compared at once, and older ones a day at a time
AT_ONCE = 1000  # Articles compared in one go, of the recent and of the older ones each
REMEMBERED = 24000  # signatures kept in memory, about 5 kB each: the recent days and an older one with their neighbours
HEH, DIGITS = dict.fromkeys("ھہەةۃ", "ه"), {chr(first + n): str(n) for first in (0x660, 0x6F0) for n in range(10)}
# Letters that Sources use for one another, beyond those that fold_phrase() makes the same. In Pashto the kind of yeh carries
# grammar, but even one Source writes one word in twenty now with this and now with that.
ALIKE = {"sd": str.maketrans(HEH | DIGITS | {"ـ": ""}), "ps": str.maketrans(HEH | DIGITS | dict.fromkeys("ېۍے", "ی") | {"ـ": ""})}
NUMBER = re.compile(r"\d+")
YEAR = re.compile(r"(?:19|20)\d\d")
WEEKDAYS = {"en": "monday tuesday wednesday thursday friday saturday sunday", "ur": "پیر منگل بدھ جمعرات جمعہ ہفتہ اتوار"}
MONTHS = {"en": "january february march april may june july august september october november december",
          "ur": "جنوری فروری مارچ اپریل مئی جون جولائی اگست ستمبر اکتوبر نومبر دسمبر"}

# words: how many the whole body has. numbers: of the headline and the words compared; figures: of the headline and the whole body.
# runs: every four words in a row, as sorted numbers. weekdays, dates: those that the headline or the body names.
Signature = namedtuple("Signature", "body title words numbers figures title_figures runs weekdays dates")
Compared = namedtuple("Compared", "source signature day time_known")

COLUMNS = "a.id, a.source, a.title, a.dateline, a.url, a.text_offset, a.text_length, a.text_sha1"
SEEN = "md5(concat_ws('|', a.text_sha1, a.day, a.dateline, a.title))"  # what an Article says
SEEN_AT = "md5(concat_ws('|', a.text_sha1, a.day, a.dateline, a.title, a.published_at, a.time_known))"  # what a comparison depends on
UNREADABLE = "unreadable"  # until its text moves, it is passed over
TO_COMPARE = """from articles a where a.day between %(first)s and %(last)s and to_char(a.day, 'YYYY-MM') <> all(%(later)s)
                and a.lang = any(%(languages)s)
                and a.compared is distinct from %(versions)s ->> a.lang and a.compared is distinct from %(unreadable)s"""
CHANGED = f"select a.lang, a.day, a.id {TO_COMPARE} order by a.day desc, a.lang, a.id desc limit %(limit)s"
WAITING = f"select a.lang, a.day {TO_COMPARE} group by a.lang, a.day order by a.day >= %(shown)s desc, count(*) desc, a.day desc limit 1"
NEARBY = f"select {COLUMNS}, a.day, a.time_known, {SEEN_AT} from articles a where a.lang = %(lang)s and a.day between %(first)s and %(last)s "\
         "and to_char(a.day, 'YYYY-MM') <> all(%(later)s)"
CONNECTED = """with recursive part(id) as (
    select unnest(%s::bigint[]) union
    select other from part cross join lateral (select b as other from similar_pairs where a = part.id union all
                                               select a from similar_pairs where b = part.id) as pairs)
    select p.a, p.b, p.score from part join similar_pairs p on p.a = part.id"""


def today():
    return datetime.now(timezone(timedelta(hours=5))).date()


def words(text, lang):
    if lang not in ALIKE:
        return fold_phrase(text).split()
    return fold_phrase(text.replace("\u200c", " ")).translate(ALIKE[lang]).split()  # some Sources write that for a space


def vector(words, weights):
    """Word slots and their weights, scaled so that a text scores 1 against itself."""
    counts = Counter(zlib.crc32(w.encode()) % len(weights) for w in words)
    slots = np.fromiter(counts, np.int64, len(counts))
    values = (1 + np.log(np.fromiter(counts.values(), np.float32, len(counts)))) * weights[slots]
    return slots, values / (np.sqrt((values ** 2).sum()) or 1)


def figures(words):
    return {n for n in NUMBER.findall(" ".join(words)) if not YEAR.fullmatch(n)}


WEEKDAYS = {lang: frozenset(words(names, lang)) for lang, names in WEEKDAYS.items()}
MONTHS = {lang: "|".join(words(names, lang)) for lang, names in MONTHS.items()}
DATES = {lang: re.compile(rf"\b(?:(\d\d?)(?:st|nd|rd|th)? ({names})|({names}) (\d\d?)(?:st|nd|rd|th)?)\b") for lang, names in MONTHS.items()}


def apart(words, lang):
    """The words, with a figure split from the letters it was written together with, as Urdu headlines do: "9نومبر"."""
    return words if lang == "en" else re.sub(r"(?<=\d)(?=[^\W\d_])|(?<=[^\W\d_])(?=\d)", " ", " ".join(words)).split()


def dates(words, lang):
    """The days that a text names, as (day, month): "28 December", "December 28th"."""
    found = DATES[lang].findall(" ".join(words)) if lang in DATES else []
    return {(int(day or later), month or earlier) for day, month, earlier, later in found}


def runs(words):
    """Every four words in a row, each as one number, without repeats."""
    one = np.fromiter((zlib.crc32(w.encode()) for w in words), np.uint32, len(words))
    if len(one) < 4:
        return one[:0]
    out = one[:-3].copy()
    for n in (1, 2, 3):
        out = out * np.uint32(0x9E3779B1) + one[n:len(one) - 3 + n]  # overflows on purpose
    return np.unique(out)


def signature(title, body, lang, weights):
    title, whole = words(title, lang), words(body, lang)
    body = whole[:MOST_WORDS]
    numbers, days = figures(title + body), apart(title + whole, lang)
    return Signature(vector(body, weights), vector(title, weights), len(whole), numbers,
                     numbers if len(whole) == len(body) else figures(title + whole), figures(title), runs(body),
                     WEEKDAYS.get(lang, frozenset()).intersection(days), dates(days, lang))


def numbers_differ(a, b):
    """Two price reports can share nearly every word and be about different days; their figures tell them apart."""
    fewer = min(len(a), len(b))
    return fewer >= 3 and len(a & b) < fewer / 2


def other_news(one, other):
    """Whether the figures or the days they name say that two Articles of one Source are two reports. A toll that rises during a day
    is an update. The next day's prices are other news, and so are two Articles without an hour, as of a printed paper, that
    disagree on a figure. A forecast has no figure, and a price that didn't move has the same one, but each names its own day."""
    a, b = one.signature, other.signature
    if one.day == other.day and one.time_known and other.time_known:
        return numbers_differ(a.figures, b.figures)
    if one.day != other.day and any(x - y and y - x for x, y in ((a.weekdays, b.weekdays), (a.dates, b.dates))):
        return True
    if a.title_figures - b.title_figures and b.title_figures - a.title_figures:
        return True
    return a.words <= b.words and bool(a.figures - b.figures) or b.words <= a.words and bool(b.figures - a.figures)


def is_version(one, other, body, headline):
    """Whether two Articles of one Source are versions of one report. body and headline say how alike those are, from 0 to 1. A
    wrong yes hides a report and a wrong no costs a line in a list, so in doubt it is no."""
    if headline < 0.3 or other_news(one, other):
        return False
    a, b = one.signature, other.signature
    shared = len(np.intersect1d(a.runs, b.runs, assume_unique=True)) / max(1, min(len(a.runs), len(b.runs)))  # of the shorter one's runs
    if shared >= 0.95 and body >= 0.95:
        return True  # one text under two headlines
    if headline < 0.5:
        return False
    if shared >= 0.9:
        return True  # one holds the other
    return min(a.words, b.words) >= SHORT and body >= 0.85 and shared >= (0.55 if one.day == other.day else 0.75)


class Shelf:
    """Many texts side by side, to score one text against all of them at once."""

    def __init__(self, vectors, size):
        self.count, self.row = len(vectors), np.zeros(size, np.float32)
        self.slots, self.values = (np.concatenate([v[i] for v in vectors]) for i in (0, 1))
        self.owner = np.repeat(np.arange(self.count), [len(slots) for slots, _ in vectors])

    def scores(self, vector):
        slots, values = vector
        self.row[slots] = values
        out = np.bincount(self.owner, self.row[self.slots] * self.values, self.count)
        self.row[slots] = 0
        return out


def matches(new, articles, size, full=1, one_day=False):
    """{(lower id, higher id): score} for each Article in `new` that matches one of `articles`, {id: Compared}. Two of one Source
    match when they are versions of one report, with `one_day` only if they are of one day. `full` is that of FULL."""
    known = [(i, a) for i, a in articles.items() if a.signature.words >= FEWEST_WORDS]
    if not known:
        return {}
    bodies, titles = Shelf([a.signature.body for _, a in known], size), Shelf([a.signature.title for _, a in known], size)
    sources = np.array([a.source for _, a in known])
    found = {}
    for article_id in new:
        one = articles[article_id]
        if one.signature.words < FEWEST_WORDS:
            continue
        body, title = bodies.scores(one.signature.body), titles.scores(one.signature.title)
        scores, own = body / full + HEADLINE * title, sources == one.source
        for at in np.flatnonzero(scores >= np.where(own, WORTH_A_LOOK, MATCH)):
            other_id, other = known[at]
            if other_id != article_id and ((one.day == other.day or not one_day) and is_version(one, other, body[at], title[at]) if own[at] else
                                           not numbers_differ(one.signature.numbers, other.signature.numbers)):
                found[min(article_id, other_id), max(article_id, other_id)] = float(scores[at])
    return found


def versions(pairs, sources, age):
    """{Article id: all versions of its report, the newest first} from pairs of ids. Each version matches the newest one, so that
    a page that changes all day can't grow into tomorrow's: the newest takes every older one that it matches, then the newest that
    is left does, and so on. age: {Article id: what sorts them by time}, never the same for two."""
    near = {}
    for a, b in pairs:
        if sources[a] == sources[b]:
            near.setdefault(a, set()).add(b)
            near.setdefault(b, set()).add(a)
    out = {}
    for x in sorted(near, key=age.get, reverse=True):
        if x not in out:
            report = [x, *sorted((y for y in near[x] if y not in out), key=age.get, reverse=True)]
            out.update(dict.fromkeys(report, report))
    return {x: report for x, report in out.items() if len(report) > 1}


def entries(pairs, sources, age):
    """{Article id: entry id} from {(a, b): score}. An entry has one report of each Source, in all its versions, and every two of
    these reports have versions that match, so it can't drift from one event to the next. The closest pairs join first. Its id is its
    lowest Article id. Nothing else depends on the ids, which say in what order the Articles arrived. age: as in versions()."""
    report = versions(pairs, sources, age)
    entry = {}  # Article id: the reports of its entry, one list shared by all their Articles
    for a, b in sorted(pairs, key=lambda pair: (-pairs[pair], sorted(map(age.get, pair)))):
        one, other = (entry.get(x) or [report.get(x, [x])] for x in (a, b))
        if {sources[r[0]] for r in one}.isdisjoint(sources[r[0]] for r in other) and \
                all(any((min(x, y), max(x, y)) in pairs for x in r for y in s) for r in one for s in other):
            entry.update(dict.fromkeys((x for r in one + other for x in r), one + other))
    listed = {x: [r] for x, r in report.items()} | entry
    return {x: min(y for r in reports for y in r) for x, reports in listed.items()}


def copy_groups(pairs):
    """{Article id: group id} from pairs of ids: everything that the pairs connect, also through other Articles. An entry is
    stricter, so a report whose copy is sensitive can stand in another entry than the copy. The id is the group's lowest."""
    group = {}  # as in entries()
    for a, b in pairs:
        one, other = group.get(a, [a]), group.get(b, [b])
        if one is not other:
            group.update(dict.fromkeys(one + other, one + other))
    return {x: min(members) for x, members in group.items()}


def group_all(conn):
    """Give every Article its copy group from the stored pairs. Once for those compared before there were groups, and again
    after an older worker ran in between. Returns how many changed: normally none, in well under a second."""
    with conn.transaction(), conn.cursor() as cur:
        for lock in (4801, 4802):  # waits for the loader and for the comparison: they change the pairs
            cur.execute("select pg_advisory_xact_lock(%s)", (lock,))
        now = copy_groups(cur.execute("select a, b from similar_pairs").fetchall())
        stored = dict(cur.execute("select id, copy_group from articles where copy_group is not null").fetchall())
        changed = [x for x in now.keys() | stored.keys() if now.get(x) != stored.get(x)]
        cur.execute("update articles a set copy_group = n.copy_group from unnest(%s::bigint[], %s::bigint[]) as n (id, copy_group) "
                    "where a.id = n.id", (changed, [now.get(x) for x in changed]))
        placement.settle(cur)
        return len(changed)


class Similar:
    """Keeps `similar_pairs`, `articles.entry` and `articles.copy_group` up to date with the Articles we hold."""

    def __init__(self, files):
        """`files` has the languages to compare: {language: (path of a file of word weights, its row there)}."""
        self.weights, self.versions = {}, {}
        for lang, (path, row) in files.items():
            self.weights[lang] = np.load(path)[row]
            with open(path, "rb") as f:
                self.versions[lang] = f"{RULE[lang]}-{hashlib.sha256(f.read()).hexdigest()[:12]}"
        self.remembered = OrderedDict()

    def signature(self, texts, lang, row):
        article_id, source, title, dateline, url, offset, length, text_sha1, *_ = row
        got = self.remembered.pop(article_id, None)
        if not got or got[0] != (text_sha1, title, dateline):
            body = read_body(texts, offset, length, url, text_sha1)
            got = (text_sha1, title, dateline), signature(*model_input(source, title, body, dateline), lang, self.weights[lang])
        self.remembered[article_id] = got  # last used, last to go
        return got[1]

    def update(self, conn, texts, since, later=(), shown=None, limit=AT_ONCE):
        """Compare Articles that are new or changed. Returns how many were compared.

        Each is compared with everything of its language from three days. History arrives for many days at once, so of the
        older days only one in one language is done each time: first those from `shown` on, which are on the site, and of
        them the one where the most are waiting. Otherwise the texts of weeks would be read again every minute. The months in
        `later`, as YYYY-MM, and the days before `since` are left out, also as neighbours: nobody looks at those texts for a
        sensitive subject, so a copy there would keep an Article out of the search for good. They are compared when their
        month is."""
        with conn.transaction():
            if not conn.execute("select pg_try_advisory_xact_lock(4802)").fetchone()[0]:
                return 0  # another worker is comparing
            params = {"versions": Jsonb(self.versions), "unreadable": UNREADABLE, "limit": limit, "later": list(later), "shown": shown or since,
                      "languages": list(self.weights)}
            since, recent = date.fromisoformat(since), today() - RECENT
            changed = conn.execute(CHANGED, {**params, "first": max(since, recent), "last": date.max}).fetchall()
            if older := conn.execute(WAITING, {**params, "first": since, "last": recent - DAY}).fetchone():
                lang, day = older
                changed += conn.execute(CHANGED, {**params, "languages": [lang], "first": day, "last": day}).fetchall()
            done, unreadable, pairs = {}, [], {}  # done: the language of each Article, and what it was when we compared it
            for (lang, day), rows in groupby(sorted(changed), key=lambda row: row[:2]):
                asked, articles, seen = [article_id for _, _, article_id in rows], {}, {}
                for *row, now in conn.execute(NEARBY, {"lang": lang, "first": max(since, day - DAY), "last": day + DAY, "later": params["later"]}):
                    try:
                        articles[row[0]], seen[row[0]] = Compared(row[1], self.signature(texts, lang, row), *row[-2:]), now
                    except StaleText:
                        pass  # the file was rebuilt; it is loaded again within a minute
                new = [article_id for article_id in asked if article_id in articles]
                pairs |= matches(new, articles, len(self.weights[lang]), FULL.get(lang, 1), lang in ONE_DAY)
                done |= {article_id: (lang, seen[article_id]) for article_id in new}
                unreadable += [article_id for article_id in asked if article_id not in articles]
            while len(self.remembered) > REMEMBERED:
                self.remembered.popitem(last=False)
            self.store(conn, list(done), pairs)
            with conn.cursor() as cur:
                cur.executemany(f"update articles a set compared = %s where a.id = %s and {SEEN_AT} = %s",
                                [(self.versions[lang], article_id, seen) for article_id, (lang, seen) in done.items()])
            conn.execute("update articles set compared = %s where id = any(%s)", (UNREADABLE, unreadable))
            placement.settle(conn)
        return len(done)

    def store(self, conn, done, pairs):
        """Replace the pairs of these Articles, then work out every entry and copy group they could affect. A group can fall
        apart when a pair goes, so all that is left of it is worked out again, from both ends of the pair."""
        before = conn.execute("delete from similar_pairs where a = any(%s) or b = any(%s) returning a, b", (done, done)).fetchall()
        with conn.cursor() as cur:
            cur.executemany("insert into similar_pairs (a, b, score) values (%s, %s, %s)", [(*p, s) for p, s in pairs.items()])
        touched = set(done).union(*before)
        connected = {(a, b): score for a, b, score in conn.execute(CONNECTED, (list(touched),))}
        touched = list(touched.union(*connected))
        rows = conn.execute("select id, source, day, published_at, url from articles where id = any(%s)", (touched,)).fetchall()
        sources, age = {x: source for x, source, *_ in rows}, {x: when for x, _, *when in rows}  # by address where only the day is known
        entry, group = entries(connected, sources, age), copy_groups(connected)
        with conn.cursor() as cur:
            cur.executemany("update articles set entry = %(entry)s, copy_group = %(group)s where id = %(id)s "
                            "and (entry, copy_group) is distinct from (%(entry)s::bigint, %(group)s::bigint)",
                            [{"id": x, "entry": entry.get(x), "group": group.get(x)} for x in touched])
