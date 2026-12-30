"""One filter for every endpoint, so counts, lists and exports can't disagree."""
import re
from dataclasses import dataclass
from datetime import date
from typing import Annotated

from fastapi import HTTPException, Query

from .reference import TEHSIL
from .subjects import SUBJECTS

OUTSIDE = "OUTSIDE_PAKISTAN"
SPECIALS = {"PAKISTAN_WIDE": "Pakistan-wide", "OUTSIDE_PAKISTAN": "Outside Pakistan",
            "INDIAN_ADMINISTERED_KASHMIR": "Indian-administered Kashmir", "UNPLACED": "Unplaced"}
NO_EVENT = "NO_EVENT"  # stands among the Event types for the Articles that report none, and for those that are only listed
NOTHING = "none"  # as the only Event type or Source asked for: a reader who has ticked none of them sees no Article
# Articles with a result, and those in a language where not every Article gets a place: they are listed with or without a result.
LISTED = "articles {0} where ({0}.processed or {0}.lang <> all(%(placed)s))"
MOST_WORDS = 6
NEWEST_FIRST = "order by a.day desc, a.published_at desc, a.id desc"


def headline_query(conn, text):
    """What a reader typed as a query: each word begins a word of the headline, and two may be written there as one. A
    single letter or digit is a word of its own: "2" in "5.2" isn't 2026."""
    folded = conn.execute("select public.fold_title(%s) as words", (text.replace("\0", " "),)).fetchone()["words"]
    words = [word[:100] for word in folded.split()]  # one sign can stand for a whole phrase, and a word has a limit
    if len("".join(words)) < 2 or len(words) > MOST_WORDS:
        raise HTTPException(422, f"'q' needs two letters or digits, and has at most {MOST_WORDS} words")
    query = " & ".join(f"'{word}'" + (":*" if len(word) > 1 else "") for word in words)  # nothing but letters and digits
    return f"{query} | '{''.join(words)}':*" if len(words) == 2 else query


def newer(a):
    """SQL condition: a list with this mark could not have held the Article. Late arrivals from yesterday are news after
    midnight too; what we fetch from archives isn't."""
    return (f" and {a}.day >= %(n_day)s::date - 1 and {a}.discovery <> 'archive'"
            f" and ({a}.id > %(n_last)s or {a}.id = any(%(n_waiting)s::bigint[]))")


def first_seen(a, others):
    """SQL condition, beside newer(): none of the Source's other versions of the same report could be in the list with this mark, and
    of versions that are all new only the newest counts. So an update doesn't make a report new again for a reader who saw it, also
    when the older version is the one that comes late. others: what an Article named v must be to be in that list."""
    return (f" and ({a}.entry is null or not exists (select 1 from {LISTED.format('v')} and v.entry = {a}.entry and v.source = {a}.source"
            f" and v.id <> {a}.id and {others} and (v.id <= %(n_last)s and v.id <> all(%(n_waiting)s::bigint[])"
            f" or (v.day, v.published_at, v.id) > ({a}.day, {a}.published_at, {a}.id){newer('v')})))")


def counted(a):
    """SQL condition: the Article reports an event, and is in the counts with it. What is only listed shows none."""
    return f"{a}.event_type is not null and {a}.shown_id is not null"


def of_types(a, name, values):
    """SQL condition, true or false and never null: the Article is under one of these Event types. Each Article is under exactly
    one, if NO_EVENT is one of them."""
    under = f"{counted(a)} and {a}.event_type = any(%({name})s)"
    return f"({under} or not ({counted(a)}))" if NO_EVENT in values else f"({under})"


def free(a):
    """SQL condition: the Article was checked and no sensitive word was found in it, and the same holds for every copy of it in
    another Source, every other version in its own, and for their copies. A copy can leave out the word that told, so an Article
    that was not compared with the others yet isn't free either. An entry isn't enough to go by: it holds only reports that all
    match each other, one from each Source, so a copy can be in another one."""
    return (f"{a}.held is false and {a}.compared is not null and {a}.compared <> 'unreadable'"  # as placement.settle has it
            f" and ({a}.copy_group is null or {a}.copy_group not in"
            " (select copy_group from articles where copy_group is not null and held is not false))")


@dataclass
class Filters:
    from_: Annotated[date | None, Query(alias="from")] = None
    to: Annotated[date | None, Query()] = None
    event: Annotated[list[str], Query()] = ()
    not_event: Annotated[list[str], Query()] = ()
    source: Annotated[list[str], Query()] = ()
    not_source: Annotated[list[str], Query()] = ()
    lang: Annotated[str | None, Query()] = None
    area: Annotated[str | None, Query()] = None
    within: Annotated[list[str], Query()] = ()
    mentioned: Annotated[str | None, Query()] = None
    events_only: Annotated[bool, Query()] = False
    q: Annotated[str | None, Query(max_length=100)] = None
    subject: Annotated[str | None, Query()] = None
    exclude_outside_pakistan: Annotated[bool, Query()] = False

    def check(self, reference):
        for name, values, known in (("event", self.event, {**reference.event_types, NO_EVENT: None, NOTHING: None}),
                                    ("not_event", self.not_event, {**reference.event_types, NO_EVENT: None}),
                                    ("source", self.source, {**reference.sources, NOTHING: None}),
                                    ("not_source", self.not_source, reference.sources),
                                    ("lang", [self.lang] if self.lang else [], reference.languages),
                                    ("area", [self.area] if self.area else [], {**reference.areas, **SPECIALS}),
                                    ("within", self.within, reference.areas),
                                    ("subject", [self.subject] if self.subject else [], SUBJECTS),
                                    ("mentioned", [self.mentioned] if self.mentioned else [], reference.areas)):
            for v in values:
                if v not in known:
                    raise HTTPException(422, f"Unknown {name}: {v}")
        if self.from_ and self.to and self.from_ > self.to:
            raise HTTPException(422, "'from' is after 'to'")

    @property
    def counted_only(self):
        """Whether an Article that reports no event, or is only listed, is left out because of that."""
        return bool(self.events_only or NO_EVENT in self.not_event or self.event and NO_EVENT not in self.event)

    def in_language(self, reference, a):
        """Written in the language, or with a headline translated into it that is still the Article's headline."""
        if self.lang not in reference.translated:
            return f"{a}.lang = %(lang)s"
        return (f"({a}.lang = %(lang)s or {a}.id in (select t.article_id from translations t join articles x on x.id = t.article_id"
                f" where t.lang = %(lang)s and t.title_md5 = md5(x.title)))")

    def about(self, reference, a):
        """The headline has the words that the Subject has for the language it is written in. In a language without any, none has."""
        queries = SUBJECTS[self.subject]
        if self.lang and self.lang not in reference.translated:
            queries = {lang: query for lang, query in queries.items() if lang == self.lang}
        arms = [f"{a}.lang = '{lang}' and public.title_words({a}.title) @@ %(subject_{lang})s::tsquery" for lang in queries]
        return f"({' or '.join(arms) or 'false'})", {f"subject_{lang}": query for lang, query in queries.items()}

    def order(self, reference):
        """Newest first. Hardly any headline has a word in letters that its language isn't written in, or words in both kinds. The
        database expects some soon, and would look for them from the newest Article back through a whole year. No index has the
        second order, so that it finds the words first. For other words that takes longer."""
        latin, others = re.search("[a-z]", self.q or ""), not (self.q or "").isascii()
        if not self.lang or self.lang in reference.translated:  # translated headlines are found by the words of the original
            rare = latin and others
        else:
            rare = others if self.lang == "en" else latin
        return NEWEST_FIRST.replace("a.day", "a.day + 0") if rare else NEWEST_FIRST

    def where(self, reference, a="a"):
        """(SQL condition, parameters) over the articles, under the name a. An Article that is only listed passes unless an
        area, `q` or `subject` is chosen, or only Articles that report an event (`counted_only`)."""
        parts, params = [f"{a}.day >= %(since)s"], {"since": reference.meta["shown_since"]}
        for sql, key, value in ((f"{a}.day >= %(from)s", "from", self.from_), (f"{a}.day <= %(to)s", "to", self.to),
                                (of_types(a, "event", self.event), "event", list(self.event)),
                                (f"not {of_types(a, 'not_event', self.not_event)}", "not_event", list(self.not_event)),
                                (f"{a}.source = any(%(source)s)", "source", list(self.source)),
                                (f"{a}.source <> all(%(not_source)s)", "not_source", list(self.not_source)),
                                (self.in_language(reference, a), "lang", self.lang)):
            if value:
                parts.append(sql)
                params[key] = value
        if self.events_only:
            parts.append(counted(a))
        if self.q:  # it would be a way to find people in reports of the sensitive kinds, so none that is marked is found
            parts.append(f"public.title_words({a}.title) @@ %(q)s::tsquery and {free(a)}")
            params["q"] = self.q
        if self.subject:  # a Subject is a search that we wrote, so the same holds for it
            words, queries = self.about(reference, a)
            parts.append(f"{words} and {free(a)}")
            params |= queries
        if self.within:
            parts.append(f"{a}.shown_id = any(%(within)s)")
            params["within"] = sorted({inner for area in self.within for inner in reference.inside(area)})
        if self.mentioned:  # the Article names a place in the area, or the area itself, but isn't counted there
            # "is false" and not "<> all": for that the database expects hardly any row, and reads all mentions again for each.
            parts.append(f"({a}.shown_id = any(%(mentioned)s)) is false and {a}.id in (select article_id from mentions where place_id in"
                         f" (select id from areas where id = any(%(mentioned)s) or parent = any(%(mentioned)s)))")
            params["mentioned"] = reference.inside(self.mentioned)
            if reference.areas[self.mentioned]["level"] == TEHSIL:  # or this list would undo what keeps them at the district
                parts.append(free(a))
        if self.area:
            parts.append(f"{a}.shown_id = any(%(area)s)")
            params["area"] = reference.inside(self.area)
        elif self.exclude_outside_pakistan:  # choosing an area already says which Articles are wanted
            parts.append(f"{a}.shown_id is distinct from %(outside)s")
            params["outside"] = OUTSIDE
        return " and ".join(parts), params
