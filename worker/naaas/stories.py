"""Join the reports of one event into a Story, across Sources and between English and Urdu.

Each Article is compared with the others of the days around it, and what a small classifier says about the pairs is kept. Stories
are always worked out from those stored scores and nothing else, so they come out the same whatever happened in which order.
Every turn looks for what differs from the last time instead of being told. Nobody sees Stories yet.
"""
import functools
import hashlib
import re
import sys
import time
import unicodedata
import zlib
from collections import OrderedDict, namedtuple
from datetime import date, timedelta

import numpy as np

from .feed import StaleText, read_body
from .placement import within
from .similar import SEEN, UNREADABLE, today
from .text import model_input
from .textnorm import fold_token

RULE = "2"  # raise when code changes a score, so that all pairs are scored again
NEAR = timedelta(days=2)  # an Article is compared with those published up to this far from it
SPAN = 3  # days between the first and the last Article of a Story
BEST = 15  # Articles that one is scored against, in each of the two languages
LEAST = .05  # how alike two texts must be to be scored at all
OPENING, BODY, FIGURES = 60, 400, 120  # words of the body that are read, for each purpose
FIRST = 10 ** 12  # Story numbers start here, so that none is an Entry's number: a Story's is this plus its lowest Article id
DAYS = 12  # kept in memory: those around today and yesterday, and around the older day that is being worked through
READ = 100  # texts read between two looks at the clock
CHANGES = 2000  # Articles whose Stories are worked out again in one turn because of a mark or an Entry
TALK = ("reaction", "opinion", "preview", "advisory")

# How a pair is described. In one language the first five go by words, and between two by names (see name_keys).
FEATURES = ["body", "title", "opening", "title_found", "title_found_less", "figures", "figures_differ", "title_figures", "places",
            "near", "far", "type", "type_differs", "days", "talk"]

# What Stories are made from. An Article takes part from its first result and comparison on: until then nobody knows whether it or a
# copy is sensitive. `free` is the rule of the API's free().
NOW = f"""select a.id, a.day, {SEEN} as text, %(version)s || ' ' || a.run_id as made, a.entry,
    a.held is false and (a.copy_group is null or a.copy_group not in
        (select copy_group from articles where copy_group is not null and held is not false)) as free
  from articles a where a.lang in ('en', 'ur') and a.day >= %(since)s and to_char(a.day, 'YYYY-MM') <> all(%(later)s)
    and a.run_id is not null and a.compared <> '{UNREADABLE}'"""
# What differs from what story_seen says, first whatever has to leave its Story, then the newest day.
CHANGED = f"""select coalesce(n.id, s.article_id), n.day, n.text, n.made, n.entry, n.free, n.text is not distinct from s.text as same_text,
    n.text is not null and (n.text, n.made) is distinct from (s.text, s.made) as to_score,
    s.article_id is not null and (n.text, n.entry, n.free) is distinct from (s.text, s.entry, s.free) as moves
  from ({NOW}) n full join story_seen s on s.article_id = n.id
  where (n.text, n.made, n.entry, n.free) is distinct from (s.text, s.made, s.entry, s.free)
  order by moves desc, n.day desc, n.id desc limit {CHANGES}"""
Change = namedtuple("Change", "id day text made entry free same_text to_score moves")
AROUND = f"select n.id, n.day, n.text, n.made from ({NOW} and a.day between %(first)s and %(last)s) n order by n.day desc, n.id desc"
RECORDS = """select a.id, a.source, a.lang, a.day, a.title, a.dateline, a.url, a.text_offset, a.text_length, a.text_sha1,
    e.main_id, e.event_type, e.kind, array(select m.place_id from mentions m where m.article_id = a.id and m.in_lead > 0),
    array(select m.place_id from mentions m where m.article_id = a.id)
  from articles a join extractions e on e.article_id = a.id where a.id = any(%s)"""
# Whoever has a score with these Articles or shared an Entry with them.
COMPANY = """select a from story_pairs where b = any(%(ids)s) union select b from story_pairs where a = any(%(ids)s) union
  select article_id from story_seen where entry in (select entry from story_seen where article_id = any(%(ids)s))"""
# Everything that sure pairs and Entries connect with them: whatever can change the Stories they are in. Whoever surely matches an
# Article that isn't free is left out: the one word that tells of a rape or of a child can stand in a single report of the event.
CONNECTED = """with recursive part(id) as (
    select article_id from story_seen where article_id = any(%(ids)s) and free union
    select s.article_id from part cross join lateral (
        select b as id from story_pairs where a = part.id and score >= %(sure)s::real union all
        select a from story_pairs where b = part.id and score >= %(sure)s::real union all
        select m.article_id from story_seen x join story_seen m on m.entry = x.entry where x.article_id = part.id) next
      join story_seen s on s.article_id = next.id and s.free)
  select s.article_id, s.entry, a.day from part join story_seen s on s.article_id = part.id join articles a on a.id = part.id
  where not exists (select 1 from story_pairs p join story_seen m on m.article_id = p.b where p.a = part.id and not m.free and p.score >= %(sure)s::real)
    and not exists (select 1 from story_pairs p join story_seen m on m.article_id = p.a where p.b = part.id and not m.free and p.score >= %(sure)s::real)"""


class Separators(dict):
    """For str.translate(): punctuation and symbols become spaces, as textnorm.word_spans() has it, but many times faster."""

    def __missing__(self, code):
        self[code] = " " if unicodedata.category(chr(code))[0] in "PS" else code
        return self[code]


SEPARATORS = Separators()
fold_word = functools.lru_cache(20000)(lambda word: fold_token(word).split())


def fold(text):
    """The words of textnorm.fold_phrase()."""
    return [w for word in text.translate(SEPARATORS).split() for w in fold_word(word)]


# One key for a name in Latin and in Urdu letters: its consonants. Dengue and ڈینگی are both "dng".
URDU = dict(zip("بپتٹثجچحخدڈذرڑزژسشصضطظغفقکگلمنںوہ", "bpttsjchkddzrrzzsSsztzgfkkglmnnvh"))
LATIN = [pair.split(":") for pair in "ssion:Sn sch:S tch:c sh:S ch:c kh:k gh:g ph:f th:t dh:d bh:b zh:z jh:j ck:k qu:k tion:Sn sion:Sn "
                                     "x:ks q:k w:v".split()]
DOUBLED = re.compile(r"(.)\1+")


def urdu_keys(word):
    key = "".join(URDU.get(c, "") for c in word)
    if word.endswith("ہ") and key.endswith("h"):
        key = key[:-1]
    keys = {DOUBLED.sub(r"\1", key), DOUBLED.sub(r"\1", DOUBLED.sub(r"\1", key).replace("v", ""))}  # و is also a vowel
    return sorted(k for k in keys if len(k) > 1)


def latin_keys(word):
    if not (word.isascii() and word.isalpha()):
        return []
    key = word
    for letters, sound in LATIN:
        key = key.replace(letters, sound)
    if "ch" not in word:
        key = re.sub(r"(?<!^)c", "k", re.sub(r"c(?=[eiy])", "s", key))
    if key.startswith("c") and not word.startswith("ch"):
        key = "k" + key[1:]
    key = re.sub(r"[aeiouy]", "", key)
    if len(key) > 2 and key.endswith("h"):
        key = key[:-1]
    key = DOUBLED.sub(r"\1", key)
    return [key] if len(key) > 1 else []


@functools.lru_cache(20000)
def name_keys(word, lang):
    return () if len(word) < 3 else tuple(latin_keys(word) if lang == "en" else urdu_keys(word))


NUMBER, YEAR = re.compile(r"\d+(?:\.\d+)?"), re.compile(r"(?:19|20)\d\d")


def figures(text):
    return {n for n in NUMBER.findall(text.replace(",", "")) if not YEAR.fullmatch(n)}


def bag(keys, weights):
    """The slots of these keys and what each counts for, scaled so that a bag scores 1 against itself."""
    slots, times = np.unique(np.fromiter((zlib.crc32(k.encode()) % len(weights) for k in keys), np.int32), return_counts=True)
    values = weights[slots] * (1 + np.log(times, dtype=np.float32))
    return slots, (values / (np.sqrt((values ** 2).sum()) or 1)).astype(np.float16)


def common(one, other):
    """Where the slots of two bags that are the same stand in each."""
    return np.intersect1d(one[0], other[0], assume_unique=True, return_indices=True)[1:]


def alike(one, other):
    here, there = common(one, other)
    return float(one[1][here].astype(np.float32) @ other[1][there].astype(np.float32))


FIELDS = ("body", "title", "opening", "names", "title_names", "figures", "title_figures", "places")


class Shelf:
    """The Articles of one day and language side by side in a few arrays. As Python objects five days would take 230 MB."""

    def __init__(self):
        self.ids, self.sources, self.about = np.zeros(0, np.int64), np.zeros(0, np.int64), []
        self.fields = {name: (np.zeros(1, np.int64), np.zeros(0, np.int32), np.zeros(0, np.float16)) for name in FIELDS}

    def add(self, records):
        """records: [(id, Source, about, {field: bag})]"""
        self.ids = np.append(self.ids, [r[0] for r in records]).astype(np.int64)
        self.sources = np.append(self.sources, [zlib.crc32(r[1].encode()) for r in records]).astype(np.int64)
        self.about += [r[2] for r in records]
        for name, (starts, slots, values) in self.fields.items():
            bags = [r[3][name] for r in records]
            self.fields[name] = (np.append(starts, starts[-1] + np.cumsum([len(b[0]) for b in bags])),
                                 np.concatenate([slots, *(b[0] for b in bags)]), np.concatenate([values, *(b[1] for b in bags)]))

    def drop(self, gone):
        """Without the Articles with these ids."""
        stay = ~np.isin(self.ids, list(gone))
        self.ids, self.sources, self.about = self.ids[stay], self.sources[stay], [a for a, s in zip(self.about, stay) if s]
        for name, (starts, slots, values) in self.fields.items():
            sizes = np.diff(starts)
            each = np.repeat(stay, sizes)
            self.fields[name] = np.append(0, np.cumsum(sizes[stay])), slots[each], values[each]

    def article(self, at):
        """(about, {field: bag})"""
        return self.about[at], {name: (slots[starts[at]:starts[at + 1]], values[starts[at]:starts[at + 1]])
                                for name, (starts, slots, values) in self.fields.items()}

    def scores(self, name, bag, size):
        """How alike this bag is to that of each Article."""
        starts, slots, values = self.fields[name]
        row = np.zeros(size, np.float32)
        row[bag[0]] = bag[1]
        return np.add.reduceat(np.append(row.take(slots) * values, np.float32(0)), starts[:-1]) * (np.diff(starts) > 0)


class Classifier:
    """How probable it is that two Articles report one event. The file holds everything that was learned: what a name, figure or
    place counts for by its slot, the weights of the features within one language and between two, and the cut-offs."""
    areas = None  # {area: {"parent": the one it lies in}}, for placement.within(). To be set before describe() is asked

    def __init__(self, path, words):
        """words: {language: what a word counts for by its slot, as in similar.py}"""
        with np.load(path) as f:
            if list(f["features"]) != FEATURES:
                raise ValueError(f"{path} was made for other features")
            self.names, self.words = f["weights"].astype(np.float32), {lang: words[lang] for lang in ("en", "ur")}
            self.fitted = {mixed: (*f[key], f["constant"][mixed]) for mixed, key in enumerate(("same", "mixed"))}
            self.sure, self.match, self.share = (float(f[key]) for key in ("sure", "match", "share"))
        with open(path, "rb") as f:
            self.version = hashlib.sha256(f.read() + b"".join(self.words[lang].tobytes() for lang in ("en", "ur"))).hexdigest()[:12]

    def record(self, article_id, source, lang, day, title, body, main_id, event_type, kind, places):
        """What is kept of an Article, for Shelf.add()"""
        heading, body_words = fold(title), fold(body)[:BODY]
        opening, start = heading + body_words[:OPENING], " ".join(body.split()[:FIGURES])
        bags = {"body": (body_words, self.words[lang]), "title": (heading, self.words[lang]), "opening": (opening, self.words[lang]),
                "names": ([k for w in opening for k in name_keys(w, lang)], self.names),
                "title_names": ([k for w in heading for k in name_keys(w, lang)], self.names),
                "figures": ({"#" + n for n in figures(f"{title} {start}")}, self.names),
                "title_figures": ({"#" + n for n in figures(title)}, self.names), "places": ({"@" + p for p in places}, self.names)}
        about = lang, day, sys.intern(main_id), event_type and sys.intern(event_type), kind in TALK
        return article_id, source, about, {name: bag(*of) for name, of in bags.items()}

    def describe(self, one, other):
        """The FEATURES of two Articles, each as Shelf.article() gives it."""
        ((lang, day, area, event, talk), x), ((lang2, day2, area2, event2, talk2), y) = one, other
        body, title, opening, weights = ("body", "title", "opening", self.words[lang]) if lang == lang2 else \
                                        ("names", "title_names", "names", self.names)

        def found(heading, text):  # the share of the headline that the other's opening has too
            whole = weights[heading[0]].sum()
            return weights[heading[0][common(heading, text)[0]]].sum() / whole if whole else 0

        def shared(name):  # of the Article that has fewer
            least = min(self.names[x[name][0]].sum(), self.names[y[name][0]].sum())
            return self.names[x[name][0][common(x[name], y[name])[0]]].sum() / least if least else 0

        def differ(name):
            return len(x[name][0]) > 0 and len(y[name][0]) > 0 and not len(common(x[name], y[name])[0])
        here, there = found(x[title], y[opening]), found(y[title], x[opening])
        inside, inside2 = (a.startswith(("PAK.", "XJK.")) for a in (area, area2))
        near = area == area2 or inside and inside2 and (within(self.areas, area, area2) or within(self.areas, area2, area))
        return [alike(x[body], y[body]), alike(x[title], y[title]), alike(x[opening], y[opening]), max(here, there), min(here, there),
                shared("figures"), differ("figures"), (len(common(x["title_figures"], y["title_figures"])[0]) > 0) - differ("title_figures"),
                shared("places"), near * (1 if inside else .3), inside and inside2 and not near,
                event is not None and event == event2, event is not None and event2 is not None and event != event2,
                min(abs(day - day2), 5), talk != talk2]

    def score(self, one, others):
        """The probability for each of the others."""
        mean, scale, weights, constant = (np.array([self.fitted[one[0][0] != o[0][0]][i] for o in others]) for i in range(4))
        described = np.array([self.describe(one, other) for other in others], np.float64)
        return (1 / (1 + np.exp(-(((described - mean) / scale * weights).sum(1) + constant)))).round(3)


def nearest(ask, one, source, shelves):
    """[(shelf, place on it)] of the Articles most like this one, of other Sources: the BEST of its language, by their words, and
    the BEST of the other one, by names, places and figures."""
    (lang, *_), bags = one
    out = []
    for same in (True, False):
        found = []
        for shelf in shelves:
            if not len(shelf.ids) or (shelf.about[0][0] == lang) != same:
                continue
            if same:
                size = len(ask.words[lang])
                scores = shelf.scores("body", bags["body"], size) + .4 * shelf.scores("title", bags["title"], size)
            else:
                scores = shelf.scores("names", bags["names"], len(ask.names)) + .3 * (
                    shelf.scores("places", bags["places"], len(ask.names)) + shelf.scores("figures", bags["figures"], len(ask.names)))
            scores[shelf.sources == source] = 0
            least = max(LEAST, np.partition(scores, -BEST)[-BEST]) if len(scores) > BEST else LEAST
            found += [(-scores[at], shelf.ids[at], shelf, at) for at in np.flatnonzero(scores >= least)]
        out += [(shelf, at) for _, _, shelf, at in sorted(found, key=lambda f: f[:2])[:BEST]]
    return out


def form(articles, pairs, sure, share):
    """{Article id: Story number} from {Article id: (entry, day as a number)} and {(a, b): score}, for those in a Story. The closest
    pairs come first. A sure one joins what its two Entries belong to when enough of all the Entries on both sides match, so a Story
    can't drift from one event to the next. An Entry is never split, and one alone is no Story."""
    entries, matches, group = {}, {}, {}
    for x, (entry, day) in articles.items():
        entries.setdefault(entry or x, []).append((x, day))
    for (a, b), score in pairs.items():
        two = tuple(sorted(articles[x][0] or x for x in (a, b)))
        matches[two] = max(score, matches.get(two, 0))
    for (a, b), score in sorted(matches.items(), key=lambda m: (-m[1], m[0])):
        one, other = group.get(a, [a]), group.get(b, [b])
        days = [day for entry in one + other for _, day in entries[entry]]
        # The last figure is for rounding: .8 * 3 * 5 comes out a little over 12.
        if score >= sure and one is not other and a != b and max(days) - min(days) <= SPAN and \
                sum((min(x, y), max(x, y)) in matches for x in one for y in other) >= share * len(one) * len(other) - 1e-9:
            group.update(dict.fromkeys(one + other, one + other))
    return {x: FIRST + min(y for e in members for y, _ in entries[e]) for entry, members in group.items() for x, _ in entries[entry]}


class Stories:
    """Keeps `articles.story`, `story_pairs` and `story_seen` up to date with the Articles we hold."""

    def __init__(self, path, words):
        self.ask = Classifier(path, words)
        self.version = f"{RULE}-{self.ask.version}"
        self.days = OrderedDict()  # day: ({Article id: what it was made from}, {language: Shelf}), last used last
        self.reached = date.max  # the older day that the last turn came to
        self.scored = 0  # texts scored in the last turn

    def update(self, conn, texts, since, later=(), seconds=7):
        """One turn of about this many seconds. Returns whether there is more to do. All or nothing of it is stored."""
        until, self.scored = time.monotonic() + seconds, 0
        with conn.transaction():
            if not conn.execute("select pg_try_advisory_xact_lock(4803)").fetchone()[0]:
                return False  # another worker does it
            self.ask.areas = {area: {"parent": parent} for area, parent in conn.execute("select id, parent from areas")}
            params = {"version": self.version, "since": since, "later": list(later)}
            changed = [Change(*row) for row in conn.execute(CHANGED, params)]
            if not changed:
                return False
            done, pairs, in_time = self.score(conn, texts, params, [c for c in changed if c.to_score], until)
            self.store(conn, changed, done, pairs)
            self.scored = len(done)
        return not in_time or len(changed) == CHANGES

    def score(self, conn, texts, params, waiting, until):
        """(ids of the Articles scored, {(a, b): score} from the cut-off for a match up, whether there was time for all)"""
        done, pairs, window, known = [], {}, None, {}
        # News of today and yesterday first. Then it goes on from the day that the last turn came to, and starts from the top when
        # nothing is left there. Late Articles keep arriving on all the days above. From the top each time, it would read those days
        # again and again and never come to the others.
        new = today() - timedelta(days=1)
        waiting = sorted(waiting, key=lambda c: (c.day < new, c.day > self.reached, -c.day.toordinal(), -c.id))
        for a, b in conn.execute("select a, b from story_pairs where a = any(%(ids)s) or b = any(%(ids)s)", {"ids": [c.id for c in waiting]}):
            known.setdefault(a, []).append(b)
            known.setdefault(b, []).append(a)
        for article_id, day in ((c.id, c.day) for c in waiting):
            if done and time.monotonic() > until:
                return done, pairs, False
            if window != day:
                if day < new:
                    self.reached = day
                if not self.load(conn, texts, params, day, until):  # with half of the days another start would find other pairs
                    return done, pairs, False
                window = day
                shelves = [shelf for d, (_, by_lang) in self.days.items() if abs(d - day) <= NEAR for shelf in by_lang.values()]
                places = {int(x): (shelf, at) for shelf in shelves for at, x in enumerate(shelf.ids)}
            if article_id not in places:
                continue  # its text can't be read now
            shelf, at = places[article_id]
            one, source = shelf.article(at), shelf.sources[at]
            others = {int(s.ids[i]): (s, i) for s, i in nearest(self.ask, one, source, shelves)}
            others |= {x: places[x] for x in known.get(article_id, ()) if x in places}
            if others:
                for other, score in zip(others, self.ask.score(one, [s.article(i) for s, i in others.values()])):
                    if score >= self.ask.match:
                        pairs[min(article_id, other), max(article_id, other)] = float(score)
            done.append(article_id)
        return done, pairs, True

    def load(self, conn, texts, params, day, until):
        """Bring the days around this one into memory. Returns whether there was time for all."""
        now = {}
        for article_id, of, *made in conn.execute(AROUND, {**params, "first": day - NEAR, "last": day + NEAR}):
            now.setdefault(of, {})[article_id] = hash(tuple(made))
        missing = []
        for of in (day + timedelta(days=n) for n in range(-NEAR.days, NEAR.days + 1)):
            articles = now.get(of, {})
            known, shelves = self.days.setdefault(of, ({}, {}))
            self.days.move_to_end(of)
            if gone := [x for x, made in known.items() if articles.get(x) != made]:
                for x in gone:
                    del known[x]
                for shelf in shelves.values():
                    shelf.drop(gone)
            missing += [x for x in articles if x not in known]
        while len(self.days) > DAYS:
            self.days.popitem(last=False)
        for start in range(0, len(missing), READ):
            if start and time.monotonic() > until:
                return False
            records = {}
            for article_id, source, lang, of, title, dateline, url, offset, length, sha1, *result, lead, places in \
                    conn.execute(RECORDS, (missing[start:start + READ],)):
                try:
                    title, body = model_input(source, title, read_body(texts, offset, length, url, sha1), dateline)
                except StaleText:
                    continue  # the file was rebuilt; it is loaded again within a minute
                records.setdefault((of, lang), []).append(
                    self.ask.record(article_id, source, lang, of.toordinal(), title, body[:4000], *result, lead or places))
            for (of, lang), some in records.items():
                known, shelves = self.days[of]
                shelves.setdefault(lang, Shelf()).add(some)
                known.update((r[0], now[of][r[0]]) for r in some)
        return True

    def store(self, conn, changed, done, pairs):
        """Keep what was found, and work out again every Story that it could affect."""
        done = set(done)
        ids = [c.id for c in changed if c.moves or c.id in done]
        touched = {x for x, in conn.execute(COMPANY, {"ids": ids})}.union(ids)
        # A text that changed says nothing until it is scored. With another result or classifier the old scores hold until then.
        left = [c.id for c in changed if c.moves and not c.same_text and c.id not in done]
        conn.execute("delete from story_seen where article_id = any(%s)", (left,))
        conn.execute("delete from story_pairs where a = any(%(ids)s) or b = any(%(ids)s)", {"ids": left + list(done)})
        with conn.cursor() as cur:
            cur.executemany("insert into story_pairs (a, b, score) values (%s, %s, %s)", [(*pair, score) for pair, score in pairs.items()])
            cur.executemany("insert into story_seen (article_id, text, made, entry, free) values (%s, %s, %s, %s, %s) on conflict (article_id) "
                            "do update set text = excluded.text, made = excluded.made, entry = excluded.entry, free = excluded.free",
                            [(c.id, c.text, c.made, c.entry, c.free) for c in changed if c.id in done])
            cur.executemany("update story_seen set entry = %s, free = %s where article_id = %s",
                            [(c.entry, c.free, c.id) for c in changed if c.moves and c.same_text and c.id not in done])
        self.regroup(conn, list(touched.union(*pairs)))

    def regroup(self, conn, ids):
        """Work out the Stories of these Articles and of all that are connected with them. Returns how many Articles moved."""
        articles = {x: (entry, day.toordinal()) for x, entry, day in conn.execute(CONNECTED, {"ids": ids, "sure": self.ask.sure})}
        pairs = {(a, b): score for a, b, score in conn.execute(
            "select a, b, score from story_pairs where a = any(%(ids)s) and b = any(%(ids)s)", {"ids": list(articles)})}
        story = form(articles, pairs, self.ask.sure, self.ask.share)
        ids = list(articles.keys() | set(ids))
        return conn.execute("update articles a set story = n.story from unnest(%s::bigint[], %s::bigint[]) as n (id, story) "
                            "where a.id = n.id and a.story is distinct from n.story", (ids, [story.get(x) for x in ids])).rowcount
