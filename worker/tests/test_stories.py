"""Reports of one event from several Sources and in two languages. The texts are invented: rows of made-up names."""
import hashlib
import itertools
import json
import sys
from datetime import date
from unittest import mock

import numpy as np
import psycopg
import pytest
from test_feed_db import URL, conn  # noqa: F401 (conn is a fixture)

from naaas import feed, run
from naaas.textnorm import fold_phrase

LETTERS = dict(zip("bdfglmnprst", "بدفگلمنپرست"))
NAMES = list(itertools.product(LETTERS, repeat=3))
DAY = "2026-12-{}".format
WORDS = {lang: np.ones(1 << 14, np.float32) for lang in ("en", "ur")}  # every word counts the same


def text(first, last, lang="en"):
    """The made-up names from number `first` to `last`, such as "badaf" or its Urdu spelling."""
    return " ".join("".join(LETTERS[c] for c in name) if lang == "ur" else "a".join(name) for name in NAMES[first:last])


def model(path, sure=.9):
    """A classifier that goes only by the openings: two that share 42 of 50 words are surely one event, 36 of 50 are a match."""
    from naaas import stories
    weigh = np.zeros(len(stories.FEATURES))
    weigh[stories.FEATURES.index("opening")] = 20
    one = np.array([np.zeros_like(weigh), np.ones_like(weigh), weigh])
    np.savez(path, features=stories.FEATURES, weights=np.ones(1 << 16, np.float16), same=one, mixed=one, constant=[-14, -14],
             sure=sure, match=.5, share=.8)
    return str(path)


def test_two_reports_match_by_their_words_or_across_languages_by_their_names(tmp_path):
    from naaas import stories
    ask = stories.Classifier(model(tmp_path / "m.npz"), WORDS)

    def score(one, two):
        shelf = stories.Shelf()
        shelf.add([ask.record(i, "geo", lang, 5, "x" * (i + 1), body, "UNPLACED", None, "report", []) for i, (lang, body) in enumerate((one, two))])
        assert ask.score(shelf.article(1), [shelf.article(0)]) == ask.score(shelf.article(0), [shelf.article(1)])
        return ask.score(shelf.article(0), [shelf.article(1)])[0]
    en, ur, other = ("en", text(0, 50)), ("ur", text(0, 50, "ur")), ("en", text(100, 150))
    assert score(en, en) > .9 and score(en, ur) > .9 and score(ur, ur) > .9
    assert score(en, other) < .1 and score(other, ur) < .1


def test_words_are_the_same_as_everywhere_else():
    from naaas import stories
    for t in ("Dr. O’Neil's 3.5% rise—“wow”", "ڈینگی کے ۱۲ مریض، ﷺ کراچی۔", "a\u200cb x\u0301y", "", " - "):
        assert stories.fold(t) == fold_phrase(t).split()


def test_the_strict_rule():
    from naaas.stories import FIRST, form
    alone = {i: (None, 5) for i in range(1, 6)}
    assert form(alone, {(1, 2): .95}, .9, .8) == {1: FIRST + 1, 2: FIRST + 1}
    assert form(alone, {(1, 2): .8}, .9, .8) == {}  # a match, but no sure one
    assert form(alone, {(1, 2): .95, (2, 3): .94}, .9, .8) == {1: FIRST + 1, 2: FIRST + 1}  # one sure match in two isn't enough
    assert set(form(alone, {(1, 2): .95, (2, 3): .94, (1, 3): .5}, .9, .8)) == {1, 2, 3}
    assert form({**alone, 2: (None, 9)}, {(1, 2): .95}, .9, .8) == {}  # four days apart
    entry = {**alone, 1: (1, 5), 2: (1, 5)}
    assert form(entry, {}, .9, .8) == {}  # one Entry is no Story
    assert set(form(entry, {(2, 3): .95}, .9, .8)) == {1, 2, 3}  # and it is never split


@pytest.mark.parametrize("matching, joins", [(12, True), (11, False)])
def test_eight_in_ten_is_the_same_from_either_side(matching, joins):
    from naaas.stories import form
    for one in (3, 5):  # so many Entries here and the rest of the eight there, each side surely together
        sides = range(1, one + 1), range(one + 1, 9)
        across = [(a, b) for a in sides[0] for b in sides[1]][:matching]
        pairs = {pair: .99 for side in sides for pair in itertools.combinations(side, 2)} | dict.fromkeys(across, .95)
        assert (len(set(form(dict.fromkeys(range(1, 9), (None, 5)), pairs, .9, .8).values())) == 1) is joins


@pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
class TestInTheDatabase:
    @pytest.fixture
    def world(self, conn, tmp_path):  # noqa: F811
        return World(conn, tmp_path)

    def test_reports_join_across_sources_and_languages(self, world):
        world.put("a", 0, 50)
        world.put("b", 2, 52)
        world.put("c", 1, 51, lang="ur")
        world.put("else", 100, 150)
        assert world.stories() == ["abc"]
        assert world.numbers() == {world.first + 1}

    def test_two_reports_of_one_source_are_not_compared(self, world):
        world.put("a", 0, 50, source="geo")
        world.put("b", 0, 50, source="geo")
        assert world.stories() == []
        world.put("c", 1, 51)
        assert len(world.stories()[0]) == 2  # it matches one of the two

    def test_the_order_of_arrival_does_not_matter(self, world):
        put = {"a": (0, 50, 26), "b": (8, 58, 27), "c": (17, 67, 28), "d": (5, 55, 28), "e": (3, 53, 27)}
        seen = set()
        for order in itertools.permutations(put):
            world.empty()
            for name in order:
                first, last, day = put[name]
                world.put(name, first, last, day=day)
                world.turn()
            seen.add(tuple(world.stories()))
        assert len(seen) == 1 and seen != {()}

    def test_a_late_article_merges_two_stories_under_the_older_number(self, world):
        for name, first in (("a", 0), ("b", 1), ("c", 11), ("d", 12)):
            world.put(name, first, first + 50)
        assert world.stories() == ["ab", "cd"]
        world.put("e", 6, 56)
        world.put("f", 7, 57)
        assert world.stories() == ["abcdef"] and world.numbers() == {world.first + 1}

    def test_a_corrected_text_leaves_its_story_at_once_and_joins_by_its_new_words(self, world):
        for name in "abc":
            world.put(name, 0, 50)
        world.put("x", 100, 150)
        assert world.stories() == ["abc"]
        world.put("a", 101, 151, result=False)  # the first of them, whose number it was, and its result is still to come
        assert world.stories() == ["bc"]
        world.put("a", 101, 151)
        assert world.stories() == ["ax", "bc"]

    def test_a_correction_and_its_result_between_two_rounds_are_noticed(self, world):
        for name in "abc":
            world.put(name, 0, 50)
        assert world.stories() == ["abc"]
        world.put("b", 100, 150)
        assert world.stories() == ["ac"]

    def test_a_new_result_for_the_same_text_is_compared_again(self, world):
        world.put("a", 0, 50)
        world.put("b", 0, 50)
        world.stories()
        assert world.turn() == 0
        world.conn.execute("insert into runs (id, config) values ('next', '{}')")
        world.put("b", 0, 50, run="next")
        assert world.turn() == 1 and world.stories() == ["ab"]

    def test_a_marked_article_its_copies_and_who_surely_matches_one_are_in_no_story(self, world):
        for name, first in (("a", 0), ("b", 1), ("c", 9), ("d", 12)):  # d surely matches c, and the others a little less
            world.put(name, first, first + 50)
        world.put("e", 100, 150)
        world.group("d", "e")  # copies can stand in different Entries
        assert world.stories() == ["abcd"]
        world.mark("e", True)
        assert world.stories() == ["ab"]
        world.mark("e", None)  # not checked yet
        assert world.stories() == ["ab"]
        world.mark("e", False)
        assert world.stories() == ["abcd"]
        world.put("m", 14, 64)
        world.mark("m", True)  # a new one can take out who stands in a Story already
        assert world.stories() == ["ab"]
        world.conn.execute("delete from articles where url = 'https://x.test/m'")
        assert world.stories() == ["abcd"]

    def test_a_copy_is_free_again_when_the_marked_article_goes(self, world):
        for name in "abc":
            world.put(name, 0, 50)
        world.group("a", "b")
        world.mark("a", True)
        assert world.stories() == []
        world.conn.execute("delete from articles where url = 'https://x.test/a'")
        assert world.stories() == ["bc"]  # b's group number is still a's

    def test_new_words_empty_the_stories_and_checked_articles_come_back_without_being_read(self, world, monkeypatch):
        for name in "abc":
            world.put(name, 0, 50)
        assert world.stories() == ["abc"]
        world.conn.execute("update articles set held = null")
        assert world.stories() == [] and world.numbers() == set()
        monkeypatch.setattr(feed, "read_body", None)
        for name in "cb":
            world.mark(name, False)
        assert world.stories(scratch=False) == []  # both surely match a, which could still be sensitive
        world.mark("a", False)
        assert world.stories(scratch=False) == ["abc"]

    def test_an_article_that_goes_leaves_no_trace(self, world):
        for name, first in (("a", 0), ("b", 5), ("c", 9)):
            world.put(name, first, first + 50)
        assert world.stories() == ["abc"]
        world.conn.execute("delete from articles where url = 'https://x.test/b'")  # what a and c had in common
        world.stories()
        assert world.conn.execute("select count(*) from story_seen").fetchone() == (2,)
        assert not world.conn.execute("select 1 from story_pairs where 2 in (a, b)").fetchall()

    def test_the_only_article_of_a_day_goes_and_nobody_is_compared_with_it(self, world):
        world.put("a", 0, 50, day=27)
        world.put("b", 100, 150)
        world.stories()
        world.conn.execute("delete from articles where url = 'https://x.test/a'")
        world.put("c", 0, 50)
        assert world.stories() == []

    def test_an_entry_is_never_split_and_a_regrouped_one_goes_with_its_new_company(self, world):
        world.put("a", 0, 50)
        world.put("b", 1, 51)
        world.put("c", 100, 150)
        world.put("d", 101, 151)
        world.entry("b", "c")
        assert world.stories() == ["abc"]  # d matches one of two Entries
        world.entry("c", "d")
        world.entry("b")
        assert world.stories() == ["ab"]  # c and d are one Entry, and that is no Story
        world.entry("d")
        assert world.stories() == ["ab", "cd"]

    def test_stopped_in_the_middle_nothing_is_half_done(self, world, monkeypatch):
        for name in "abc":
            world.put(name, 0, 50)
        assert world.stories() == ["abc"]
        world.put("d", 0, 50)
        world.put("a", 100, 150)
        before = world.dump()
        monkeypatch.setattr(world.finder, "regroup", mock.Mock(side_effect=KeyboardInterrupt))
        with pytest.raises(KeyboardInterrupt):
            world.turn()
        assert world.dump() == before
        world.restart()
        assert world.stories() == ["bcd"]

    def test_a_new_result_keeps_the_pairs_that_others_found(self, world, monkeypatch):
        from naaas import stories
        monkeypatch.setattr(stories, "BEST", 1)
        world.put("a", 4, 54)
        world.put("b", 0, 50)
        world.turn()
        world.put("c", 0, 50)  # closer to b than a is
        world.conn.execute("insert into runs (id, config) values ('next', '{}')")
        world.put("b", 0, 50, run="next")
        world.turn()
        assert world.conn.execute("select a, b from story_pairs order by 1, 2").fetchall() == [(1, 2), (2, 3)]

    def test_a_score_of_exactly_the_cut_off_is_enough_from_either_side(self, world):
        world.put("a", 0, 50)
        world.put("b", 0, 50)
        assert world.stories() == ["ab"]
        world.conn.execute("update story_pairs set score = .9")
        for one in (1, 2):
            world.conn.execute("update articles set story = null")
            assert world.finder.regroup(world.conn, [one]) == 2

    def test_short_turns_and_restarts_between_them_give_the_same_stories(self, world, monkeypatch):
        from naaas import stories
        monkeypatch.setattr(stories, "READ", 1)
        for n, name in enumerate("abcdefgh"):
            world.put(name, n % 4 * 100 + n, n % 4 * 100 + n + 50, day=25 + n % 4)
        want = world.stories()
        assert want == ["ae", "bf", "cg", "dh"]
        world.forget()
        turns = 0
        while world.turn(seconds=0):
            turns += 1
            assert turns < 200
            if turns % 10 == 0:
                world.restart()
        assert turns > 10 and world.stories() == want

    def test_the_newest_day_comes_first(self, world):
        for name, day in (("a", 20), ("b", 28), ("c", 24)):
            world.put(name, 0, 50, day=day)
        days = []
        while world.turn(seconds=0) or len(days) < 3:
            for (day,) in world.conn.execute("select extract(day from a.day)::int from story_seen join articles a on a.id = article_id"):
                if day not in days:
                    days.append(day)
        assert days == [28, 24, 20]

    def test_late_articles_do_not_keep_a_turn_from_the_older_days(self, world, monkeypatch):
        from naaas import stories
        monkeypatch.setattr(stories, "today", lambda: date(2026, 12, 28))

        def after_a_turn(**new):  # which has time for one Article
            for name, day in new.items():
                world.put(name, 0, 50, day=day)
            world.turn(seconds=0)
            return "".join(sorted(url[-1] for url, in world.conn.execute("select url from articles join story_seen on article_id = id")))
        assert len(after_a_turn(a=16, b=16, c=16)) == 1
        assert len(after_a_turn(x=22)) == 2
        assert after_a_turn(y=19) == "abc"
        assert after_a_turn(n=27, d=15) == "abcn"  # yesterday's news comes first
        assert after_a_turn() == "abcdn"
        assert after_a_turn() == "abcdnx"  # nothing is left below, so it starts from the top again
        assert after_a_turn() == "abcdnxy"

    def test_days_and_months_left_out_are_no_neighbours_either(self, world):
        world.put("a", 0, 50, day=15)
        world.put("b", 0, 50, day=14)
        assert world.stories(since=DAY(15)) == []
        assert world.stories(since=DAY(14)) == ["ab"]
        assert world.stories(since=DAY(15)) == []
        assert world.stories(since=DAY(14), later=["2026-12"]) == []

    def test_an_article_waits_until_its_copies_are_known(self, world):
        world.put("a", 0, 50)
        world.put("b", 0, 50, compared=None)
        assert world.stories() == []
        world.put("b", 0, 50)
        assert world.stories() == ["ab"]

    def test_a_text_we_cannot_read_does_not_hold_up_the_rest(self, world):
        for name in "abc":
            world.put(name, 0, 50)
        world.conn.execute("update articles set text_offset = text_offset + 1 where url = 'https://x.test/b'")
        assert world.turn() == 2 and world.stories() == ["ac"]
        world.conn.execute("update articles set text_offset = text_offset - 1 where url = 'https://x.test/b'")
        assert world.stories() == ["abc"]

    def test_a_new_file_scores_every_pair_again_and_stories_stand_until_then(self, world):
        for name, first in (("a", 0), ("b", 7)):
            world.put(name, first, first + 50)
        assert world.stories() == ["ab"]
        world.restart(sure=.89)
        assert world.turn(seconds=0) is True and world.stored() == ["ab"]
        assert world.stories() == ["ab"]
        world.restart(sure=.99)
        assert world.stories() == []
        world.restart()
        assert world.stories() == ["ab"]

    def test_an_area_lies_where_the_area_list_puts_it_and_not_where_its_id_does(self, world):
        from naaas import stories
        moved, now, before = "PAK.004.005.002.009", "PAK.004.005.003", "PAK.004.005.002"
        for area, level, parent in ((now, 3, "PAK.004.005"), (moved, 4, now)):
            world.conn.execute("insert into areas (id, level, name_en, parent) values (%s, %s, 'x', %s)", (area, level, parent))
        world.put("a", 0, 50)
        world.turn()
        ask = world.finder.ask

        def near_or_far(*areas):
            shelf = stories.Shelf()
            shelf.add([ask.record(i, "geo", "en", 5, "x", text(0, 50), area, None, "report", []) for i, area in enumerate(areas)])
            found = dict(zip(stories.FEATURES, ask.describe(shelf.article(0), shelf.article(1))))
            return found["near"], found["far"]
        for area, says in ((now, (1, False)), ("PAK.004", (1, False)), (before, (0, True))):
            assert near_or_far(moved, area) == near_or_far(area, moved) == says

    def test_a_second_worker_leaves_it_to_the_first(self, world):
        world.put("a", 0, 50)
        world.put("b", 0, 50)
        with psycopg.connect(URL) as other:
            other.execute("select pg_advisory_xact_lock(4803)")
            assert world.turn() == 0 and world.stored() == []
        assert world.stories() == ["ab"]


@pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
class TestTheSwitch:
    def test_off_nothing_is_opened(self, monkeypatch):
        monkeypatch.setattr(run, "STORIES", False)
        monkeypatch.setattr(run, "DATA", "/nowhere")
        monkeypatch.delitem(sys.modules, "naaas.stories", raising=False)
        assert run.open_stories(None) is None and "naaas.stories" not in sys.modules

    def test_on_without_its_file_the_worker_goes_on_without_it(self, monkeypatch, capsys):
        monkeypatch.setattr(run, "STORIES", True)
        monkeypatch.setattr(run, "DATA", "/nowhere")
        assert run.open_stories(mock.Mock(weights=WORDS)) is None and "FileNotFoundError" in capsys.readouterr().out

    def test_a_fault_does_not_stop_the_worker(self, conn, tmp_path, capsys):  # noqa: F811
        class Broken:
            def update(self, conn, *_):
                conn.execute("select 1 / 0")
        (tmp_path / "articles.jsonl").touch()
        assert run.join(conn, Broken(), tmp_path / "articles.jsonl") is False and "DivisionByZero" in capsys.readouterr().out
        assert conn.execute("select 1").fetchone() == (1,)


class World:
    """Articles as the steps before leave them: loaded, compared, and with a result."""

    def __init__(self, conn, folder):
        from naaas import stories
        self.conn, self.folder, self.first = conn, folder, stories.FIRST
        self.file = folder / "articles.jsonl"
        self.file.touch()
        conn.execute("insert into runs (id, config) values ('r', '{}')")
        self.restart()

    def restart(self, sure=.9):
        from naaas import stories
        self.sure = sure
        self.finder = stories.Stories(model(self.folder / "m.npz", sure), WORDS)

    def put(self, name, first, last, day=28, lang="en", source=None, entry=None, result=True, run="r", compared="1"):
        source, url, body = source or f"s{name}", f"https://x.test/{name}", text(first, last, lang)
        sha1, place = hashlib.sha1(body.encode()).hexdigest(), self.file.stat().st_size
        line = json.dumps({"url": url, "body_sha1": sha1, "body_text": body}).encode() + b"\n"
        with open(self.file, "ab") as f:
            f.write(line)
        self.conn.execute("insert into sources (id, name, lang) values (%s, %s, 'en') on conflict do nothing", (source, source))
        self.conn.execute(
            "insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1, text_offset, text_length) "
            "values (%s, %s, %s, %s, %s, %s, 'poll', now(), %s, %s, %s) on conflict (url) do update set text_sha1 = excluded.text_sha1, "
            "text_offset = excluded.text_offset, text_length = excluded.text_length",
            (url, source, lang, name, DAY(day), DAY(day), sha1, place, len(line)))
        self.conn.execute("update articles set compared = %s where url = %s", (compared, url))
        if result:
            self.conn.execute(
                "insert into extractions (article_id, run_id, text_sha1, title_md5, main_id, main_confidence, place_options, shown_id, "
                "event_confidence, event_options, kind) select id, %s, text_sha1, md5(title), 'UNPLACED', 1, '[]', 'UNPLACED', 1, '{}', 'report' "
                "from articles where url = %s on conflict (article_id) do update set run_id = excluded.run_id, text_sha1 = excluded.text_sha1",
                (run, url))
            self.mark(name, False)
        if entry:
            self.entry(name, entry)

    def mark(self, name, held):
        self.conn.execute("update articles set held = %s where url = %s", (held, f"https://x.test/{name}"))

    def entry(self, *names):
        """These share an Entry. One alone is in none."""
        ids = self.ids(names)
        self.conn.execute("update articles set entry = %s where id = any(%s)", (min(ids) if len(ids) > 1 else None, ids))

    def group(self, *names):
        ids = self.ids(names)
        self.conn.execute("update articles set copy_group = %s where id = any(%s)", (min(ids), ids))

    def ids(self, names):
        return [x for x, in self.conn.execute("select id from articles where url = any(%s)", ([f"https://x.test/{n}" for n in names],))]

    def turn(self, seconds=9, since=DAY(15), later=()):
        """One turn. Returns how many texts were scored when it finished, or True when more are waiting."""
        with open(self.file, "rb") as texts:
            more = self.finder.update(self.conn, texts, since, later, seconds)
        return True if more else self.finder.scored

    def stored(self):
        out = {}
        for url, story in self.conn.execute("select url, story from articles where story is not null order by url"):
            out.setdefault(story, []).append(url[-1])
        return sorted("".join(names) for names in out.values())

    def stories(self, scratch=True, **kw):
        """The Stories once nothing is left to do. They must be those that the stored scores give, and those of a new start."""
        while self.turn(**kw) is True:
            pass
        got, everyone = self.stored(), [x for x, in self.conn.execute("select id from articles")]
        assert self.finder.regroup(self.conn, everyone) == 0
        if scratch:
            before = self.dump()
            self.forget()
            while self.turn(**kw) is True:
                pass
            assert self.stored() == got and self.dump() == before
        return got

    def numbers(self):
        return {n for n, in self.conn.execute("select distinct story from articles where story is not null")}

    def dump(self):
        return [self.conn.execute(f"select * from {q}").fetchall() for q in (
            "story_seen order by 1", "story_pairs order by 1, 2", "(select id, story from articles) x order by 1")]

    def forget(self):
        self.conn.execute("truncate story_seen, story_pairs; update articles set story = null")
        self.restart(self.sure)

    def empty(self):
        self.forget()
        self.conn.execute("truncate articles restart identity cascade")
