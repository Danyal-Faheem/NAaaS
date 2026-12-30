import json
from datetime import date, datetime, timezone

import numpy as np
import pytest

from naaas import events, feed, models, placement, run
from naaas.text import clean_title, model_input, read

UNITS = {"PAK.004": {"level": 1, "parent": None}, "PAK.004.005": {"level": 2, "parent": "PAK.004"},
         "PAK.004.005.002": {"level": 3, "parent": "PAK.004.005"},
         "PAK.004.005.002.001": {"level": 4, "parent": "PAK.004.005.002"}}


ALL, SUREST = {"which": "all", "cutoff": 0.8, "tested": True}, {"which": "surest", "cutoff": 0.8, "tested": False}


def shown_area(units, options, cutoff, lowest):
    rule = {"en": {"levels": {str(n): {**ALL, "cutoff": cutoff} for n in range(1, lowest + 1)}}}
    return placement.shown_area(units, options, placement.allowed(units, rule)["en"], held=False)


def sure(pid):
    return [(pid, 0.99), ("PAKISTAN_WIDE", 0.01)]


def test_tehsils_count_under_their_district_and_larger_areas_stay():
    assert shown_area(UNITS, sure("PAK.004.005.002.001"), 0.8, 3) == "PAK.004.005.002"
    assert shown_area(UNITS, sure("PAK.004.005"), 0.8, 3) == "PAK.004.005"
    assert shown_area(UNITS, [("UNPLACED", 0.4), ("PAK.004", 0.3), ("PAKISTAN_WIDE", 0.3)], 0.8, 3) == "UNPLACED"


@pytest.mark.parametrize("value", ["OUTSIDE_PAKISTAN", "PAKISTAN_WIDE"])
def test_a_third_each_is_no_answer(value):
    """A text that names no place leaves three special values to choose from, and news of Pakistan left the lists as foreign."""
    other = {"OUTSIDE_PAKISTAN": "PAKISTAN_WIDE", "PAKISTAN_WIDE": "OUTSIDE_PAKISTAN"}[value]
    assert shown_area(UNITS, [(value, 0.34), (other, 0.33), ("UNPLACED", 0.33)], 0.8, 3) == "UNPLACED"
    assert shown_area(UNITS, [(value, 0.5), (other, 0.3), ("UNPLACED", 0.2)], 0.8, 3) == value


def test_an_unsure_article_moves_up_until_the_area_is_likely_enough():
    options = [("PAK.004.005.002.001", 0.45), ("PAK.004.005.002", 0.1), ("PAK.004.005", 0.1), ("PAK.004", 0.2), ("UNPLACED", 0.15)]
    got = [shown_area(UNITS, options, cutoff, 3) for cutoff in (0.5, 0.6, 0.8, 0.9)]
    assert got == ["PAK.004.005.002", "PAK.004.005", "PAK.004", "UNPLACED"]


def test_probabilities_that_add_up_to_exactly_the_cutoff_are_enough():
    options = [("PAK.004.005.002", 0.7), ("PAK.004.005.002.001", 0.1), ("UNPLACED", 0.2)]  # 0.7 + 0.1 is 0.7999... in floats
    assert shown_area(UNITS, options, 0.8, 3) == "PAK.004.005.002"


def test_a_language_that_has_not_passed_stays_at_province_level():
    assert shown_area(UNITS, sure("PAK.004.005.002"), 0.8, 1) == "PAK.004"


def test_an_id_that_only_begins_the_same_is_not_inside_the_area():
    units = {**UNITS, "PAK.0041": {"level": 1, "parent": None}}
    assert shown_area(units, [("PAK.004", 0.6), ("PAK.0041", 0.4)], 0.8, 3) == "UNPLACED"


def test_indian_administered_kashmir_is_never_counted_as_an_area():
    assert shown_area(UNITS, sure("XJK.004"), 0.8, 3) == "INDIAN_ADMINISTERED_KASHMIR"


def test_model_input_drops_a_repeated_headline_and_then_the_dateline():
    title, body = model_input("the_news", "Two held in raid ", "Two held in raid\nISLAMABAD: Police held two men.\nMore.")
    assert (title, body) == ("Two held in raid", "Police held two men.\nMore.")


def test_model_input_keeps_a_body_that_is_only_the_headline():
    assert model_input("geo", "Two held in raid", "Two held in raid")[1] == "Two held in raid"


def test_datelines():
    assert model_input("app", "t", "LAHORE, Dec 28 (APP): The chief minister said.")[1] == "The chief minister said."
    assert model_input("dawn", "t", "QUETTA: A blast.\nPublished in Dawn, December 28th, 2026")[1] == "A blast."
    assert model_input("aaj", "t", "لاہور (نمائندہ خصوصی) پولیس نے کہا")[1] == "پولیس نے کہا"
    assert model_input("geo", "t", "Police said: nothing.")[1] == "Police said: nothing."


def test_filler_from_the_page_is_removed():
    assert clean_title("روزنامہ دنیا :- شہر کی دنیا:-لاش برآمد") == "لاش برآمد"
    assert clean_title("پولیس کا اعلان - Daily Ausaf") == "پولیس کا اعلان"
    assert clean_title("Fire &amp; rescue - an update") == "Fire & rescue - an update"
    assert model_input("roznama_dunya", "t", "خبر\nComments / رائے دیں\nShare your thoughts. Comments are reviewed.")[1] == "خبر"
    assert model_input("geo", "t", "Published December 15, 2026\nKARACHI: Rain fell.")[1] == "Rain fell."
    assert model_input("geo", "t", "Comments")[1] == "Comments"


def unlinked(source, body):
    return read(source, "t", body, links=False)[1]


@pytest.mark.parametrize("link", [
    "Also Read: Two held in Quetta", "READ MORE | Two held in Quetta", "Read also : Two held in Quetta", "\xa0یہ بھی پڑھیں:کوئٹہ میں دو گرفتار",
    "’’مزید پڑھیں۔کوئٹہ میں دو گرفتار", "یہ بھی دیکھیں؛ کوئٹہ میں دو گرفتار", "مزید پڑھئے : کوئٹہ میں دو گرفتار"])
def test_the_models_read_a_link_to_another_story_and_the_word_rules_do_not(link):
    text = f"KARACHI: Rain fell.\n{link}\nMore is due."
    assert model_input("geo", "t", text)[1] == f"Rain fell.\n{link}\nMore is due."
    assert unlinked("geo", text) == "Rain fell.\nMore is due."
    assert unlinked("geo", f"{link}\nRain fell.") == "Rain fell."
    assert unlinked("geo", link) == link.strip()  # nothing else is left


@pytest.mark.parametrize("line", [
    "Read more than a hundred pages a week: that was his advice.", "They also read: a poem closed the evening.",
    "یہ بھی پڑھیں کہ بارش کب ہوگی", "Also read: " + "rain fell in the hills and the road was shut. " * 6 + "End."])
def test_a_sentence_or_a_long_line_is_not_a_link(line):
    assert unlinked("geo", f"Rain fell.\n{line}") == f"Rain fell.\n{line}"


def test_a_list_of_the_latest_stories_ends_the_text():
    stories = "Read Next\n28/12/2026\n\t\nکوئٹہ میں دو گرفتار\n27/12/2026\nکراچی میں بارش"
    assert unlinked("chitral_express", f"بارش ہوئی۔\n{stories}") == "بارش ہوئی۔"
    assert "کوئٹہ" in unlinked("chitral_express", stories)  # better than nothing


def test_what_stood_before_the_text_is_kept_apart():
    assert read("geo", "Rain", "Rain\nAlso Read: Two held\nKARACHI: Rain fell.\nRead More: Two held\nMore is due.", "KARACHI", links=False) == \
        ("Rain", "Rain fell.\nMore is due.", "Rain\nKARACHI: ")
    assert read("geo", "Rain", "")[1:] == ("", "")


def test_long_text_is_cut_at_a_space():
    body = model_input("geo", "t", "word " * 3000)[1]
    assert len(body) <= 8000 and body.endswith("word")


ROW = {"url": "https://x.test/a", "source": "geo", "lang": "en", "title": "T", "published_at_utc": "2026-12-27T20:00:00Z",
       "published_source": "jsonld", "day_pkt": "2026-12-28", "dateline": None, "discovery": "poll",
       "fetched_at_utc": "2026-12-27T21:00:00Z", "body_sha1": "0" * 40, "body_text": "B", "gate": "ok"}


def row(**changes):
    got = feed.to_row({**ROW, **changes}, 0, 1, ["geo"])
    return got and dict(zip(feed.COLUMNS, got))


def test_feed_keeps_the_pakistan_day_and_skips_unusable_rows():
    assert row()["day"] == "2026-12-28"  # 20:00 UTC on the 27th is the 28th in Pakistan
    assert row()["time_known"]
    for bad in ({"gate": "empty"}, {"day_pkt": None}, {"source": "unknown"}, {"url": "https://x.test/photos-section/1"}):
        assert row(**bad) is None


def test_a_publication_time_in_the_future_becomes_the_fetch_time():
    r = row(published_at_utc="2026-12-28T20:00:00Z", day_pkt="2026-12-29")
    assert (r["published_at"].isoformat(), r["time_known"], r["day"]) == ("2026-12-27T21:00:00+00:00", False, "2026-12-28")


def test_a_date_without_a_time_is_not_shown_as_a_time():
    midnight = row(published_at_utc="2026-12-27T19:00:00Z")
    placeholder = row(published_at_utc="2026-12-27T07:00:00Z", published_source="url_path", day_pkt="2026-12-27")
    assert not midnight["time_known"] and not placeholder["time_known"]
    assert placeholder["published_at"].isoformat() == "2026-12-27T00:00:00+05:00"  # sorts after that day's timed Articles


def test_jangs_minutes_are_not_shown():
    r = {**ROW, "source": "jang", "published_at_utc": "2026-12-27T19:12:00Z", "published_source": "feed_pubdate"}
    assert feed.publication(r) == (datetime(2026, 12, 27, 19, tzinfo=timezone.utc), False, "2026-12-28")
    assert feed.publication({**r, "source": "geo"})[1]


@pytest.mark.parametrize("title", ["(no title)", "(No Title)", "", " ", None])
def test_an_article_without_a_headline_gets_the_first_line_of_its_text(title):
    row = {**ROW, "title": title, "body_text": "\nخودکش دھماکہ، 27 افراد شہید\nنمازِ جنازہ کے شرکا کو نشانہ بنایا گیا"}
    assert feed.to_row(row, 0, 1, ["geo"])[3] == "خودکش دھماکہ، 27 افراد شہید"
    assert feed.to_row({**row, "title": "No title for Lahore"}, 0, 1, ["geo"])[3] == "No title for Lahore"


def test_a_caption_used_as_a_headline_is_cut():
    title = clean_title("word " * 100)
    assert len(title) <= 201 and title.endswith("word…")


def status(updated="2026-12-28T10:00:00Z", **sources):
    return {"updated_utc": updated, "sources": {k: {"db": {"kv": v} if v is not None else {"error": "locked"}}
                                                for k, v in sources.items()}}


NOW = 1798452300.0  # 2026-12-28T10:05:00Z


def test_source_states_say_why():
    until = {"blocked_until": str(NOW + 60)}
    s = status(a={**until, "blocked_reason": "challenge or block page at x (HTTP 403); not bypassed"},
               b={**until, "blocked_reason": "HTTP 429 (rate limited); gap floor now 15 s"},
               c={**until, "blocked_reason": "robots.txt unreachable: timeout"},
               d={"blocked_until": str(NOW - 60)}, e={}, f=None,
               g={**until, "blocked_reason": "HTTP 503 (busy); it said when to come back"},
               h={**until, "blocked_reason": "refused two requests in a row (HTTP 403); not bypassed"},
               i={**until, "blocked_reason": "challenge or block page at https://x.test/robots.txt (HTTP 503); not bypassed"},
               j={**until, "blocked_reason": "robots.txt HTTP 503, cannot verify"})
    got = feed.source_states(s, "abcdefghij", NOW)
    assert {k: v[0] for k, v in got.items()} == {
        "a": "blocked", "b": "limited", "c": "unreachable", "d": "ok", "e": "ok",  # f keeps its last state
        "g": "unreachable", "h": "blocked", "i": "blocked", "j": "blocked"}
    assert got["i"] == got["a"] == got["h"] != got["j"]  # a refusal isn't told as a busy site or a missing robots.txt


def test_a_full_disk_pauses_every_source_that_does_not_refuse_us():
    refused = {"blocked_until": str(NOW + 60), "blocked_reason": "refused two requests in a row (HTTP 403); not bypassed"}
    s = status(a={}, b=refused)
    for reason in ("free_floor", "data_cap"):
        got = feed.source_states({**s, "pause_reason": reason}, "ab", NOW)
        assert got["a"] == ("paused", "Paused, because our disk is nearly full") and got["b"][0] == "blocked"
    assert feed.source_states({**s, "pause_reason": None}, "ab", NOW)["a"] == ("ok", None)


def test_an_old_or_missing_status_means_the_collector_stopped():
    for s in (status("2026-12-18T10:00:00Z", a={}), {}):
        assert feed.source_states(s, ["a"], NOW)["a"][0] == "stopped"


def test_collection_days_show_missed_hours():
    def hours(day, *hs):
        return [json.dumps({"hour_pkt": f"{day} {h:02d}:00 PKT"}) for h in hs]
    lines = hours("2026-12-15", *range(18, 24)) + ["{broken"] + hours("2026-12-16", 0, 0, 1) + hours("2026-12-18", 8, 9)
    now = datetime(2026, 12, 18, 5, 30, tzinfo=timezone.utc)  # 10:30 in Pakistan
    assert [(d.day, h, p) for d, h, p in feed.collection_days(feed.Hours(lines), now)] == [(15, 6, 6), (16, 2, 24), (17, 0, 24), (18, 2, 10)]


def hourly(source, day, hours, **counters):
    return [json.dumps({"hour_pkt": f"{day} {h:02d}:00 PKT", "source": source,
                        "counters": {"polls_ok": 2, "poll_listed": 90, "poll_new": 4, **counters}}) for h in hours]


D15, D16, D17, D18 = (date(2026, 12, d) for d in (15, 16, 17, 18))
AT = datetime(2026, 12, 18, 5, 30, tzinfo=timezone.utc)


def test_a_day_is_in_doubt_only_for_a_known_cause():
    lines = [*hourly("geo", D15, range(18, 24)), "{broken", *hourly("geo", D16, range(24)), *hourly("geo", D17, range(24), poll_new=0),
             *hourly("aaj", D15, range(18, 24)), *hourly("aaj", D16, range(22)), *hourly("aaj", D17, range(21)),
             *hourly("app", D15, range(18, 24)), *hourly("app", D16, range(24), polls_ok=0), *hourly("app", D17, range(24), polls_ok=0),
             *hourly("geo", D18, range(3))]
    assert feed.doubtful_days(feed.Hours(lines), AT) == {
        "geo": {D15: False, D16: False, D17: True},   # its list showed nothing new
        "aaj": {D15: False, D16: False, D17: True},   # 3 hours without a reading; 2 are let pass
        "app": {D15: False, D16: True, D17: True}}    # it refused us, or we have it on hold. Today is never judged


def test_the_hourly_log_is_read_once_and_then_only_its_end(tmp_path):
    def said(log):
        return feed.collection_days(log, AT), feed.doubtful_days(log, AT)
    p, log = tmp_path / "hourly.jsonl", feed.Hours()
    lines = [*hourly("geo", D15, range(18, 24)), "{broken", *hourly("geo", D16, range(24)), *hourly("aaj", D16, range(12)), *hourly("geo", D17, range(9))]
    read, add = [], feed.Hours.add
    log.add = lambda line: read.append(line) or add(log, line)
    for upto in (20, 20, 21, len(lines)):
        half = "" if upto == len(lines) else lines[upto][:9]
        p.write_text("".join(line + "\n" for line in lines[:upto]) + half)
        log.follow(p)
        assert said(log) == said(feed.Hours(lines[:upto]))
    assert [line.decode().strip() for line in read] == lines
    p.write_text("".join(line + "\n" for line in lines[7:]))  # rebuilt
    log.follow(p)
    assert said(log) == said(feed.Hours(lines[7:]))


def test_a_source_added_later_has_no_doubtful_days_before_that():
    lines = [*hourly("geo", D15, range(24)), *hourly("geo", D16, range(24)), *hourly("geo", D17, range(24)),
             *hourly("jang", D15, range(1)), *hourly("jang", D17, range(12, 24))]  # tried once on the 15th, added on the 17th
    assert feed.doubtful_days(feed.Hours(lines), AT)["jang"] == {D17: False}
    assert "jang" not in feed.doubtful_days(feed.Hours(lines[:-12]), AT)  # back in the list, but its first hour isn't logged yet
    off = [*hourly("geo", D15, range(24)), *hourly("geo", D17, range(24))]  # nobody was read on the 16th: our collector was off
    assert feed.doubtful_days(feed.Hours(off), AT)["geo"] == {D15: False, D16: True, D17: False}


def test_a_doubtful_day_counts_as_missing_until_it_is_filled():
    days = {D15: False, D16: False, D17: True}
    held = {("geo", D15): 80, ("geo", D16): 100, ("geo", D17): 53}
    assert feed.missing_days({"geo": days}, held, {}) == [("geo", D17)]
    assert feed.missing_days({"geo": days}, {**held, ("geo", D17): 54}, {}) == []  # 60% of its usual 90
    read_since = {D15: (80, 0), D18: (9, 0)}  # its archive, read on the 18th
    assert feed.missing_days({"geo": days}, held, {"geo": {**read_since, D17: (53, 0)}}) == []  # there is no more than this
    assert feed.missing_days({"geo": days}, held, {"geo": {**read_since, D17: (99, 46)}}) == [("geo", D17)]
    assert feed.missing_days({"geo": days}, {}, {"geo": read_since}) == []  # it published nothing that day
    assert feed.missing_days({"geo": days}, held, {"geo": {D15: (80, 0), D17: (53, 0)}}) == [("geo", D17)]  # read that same day
    assert feed.missing_days({"app": {D16: True, D17: True}}, {}, {}) == [("app", D16), ("app", D17)]  # never seen a good day
    assert feed.missing_days({"app": {D16: False, D17: True}}, {}, {}) == [("app", D17)]  # its good days gave nothing we could use


def test_an_archive_counts_only_when_it_was_read_whole():
    def source(**state):
        return {"db": {"kv": {}, "archive_days": {"2026-12-17": [9, 0]}, **state}}
    s = {"sources": {"whole": source(archive_state="whole"), "reading": source(archive_state="reading"),
                     "failed": source(archive_state="failed"), "older_collector": source(),
                     "no_archive": {"db": {"kv": {}}}, "locked": {"db": {"error": "locked"}}}}
    archives, unread = feed.read_archives(s, [*s["sources"], "not_there"])
    assert archives == {"whole": {D17: [9, 0]}} and unread == {"reading", "older_collector", "locked", "not_there"}
    # A Source that refuses us will never finish its list, so nothing is left to wait for.
    archives, unread = feed.read_archives(s, s["sources"], refusing={"reading", "locked"})
    assert "reading" not in archives and unread == {"older_collector", "locked"}
    assert feed.read_archives({}, ["geo"]) == ({}, {"geo"})


def test_a_source_is_held_from_the_day_we_followed_it_or_its_lists_were_still_full():
    days = {D17: False, D18: False}
    held = {("jang", D15): 2, ("jang", D16): 40, ("jang", D17): 90, ("jang", D18): 90}
    assert feed.first_days({"jang": days}, held, {}) == {"jang": D17}  # stray older items in its feed
    assert feed.first_days({"jang": days}, {**held, ("jang", D16): 54}, {}) == {"jang": D16}  # 60% of its usual 90
    assert feed.first_days({"jang": days}, held, {"jang": {D15: (2, 0), D18: (90, 0)}}) == {"jang": D15}  # all there was
    assert feed.first_days({"jang": days}, held, {"jang": {D15: (9, 7), D16: (40, 0), D18: (90, 0)}}) == {"jang": D16}
    assert feed.first_days({"app": {D17: True}}, {("app", D15): 80}, {}) == {"app": D17}  # nothing says what is usual


@pytest.mark.parametrize("before, archive, first", [
    ({16: 90, 13: 90, 12: 90}, {}, 12),  # a weekend without news
    ({16: 90, 12: 90}, {}, 16),  # three days
    ({16: 90, 15: 8, 14: 8, 13: 8, 12: 5}, {12: (5, 0), 13: (30, 22), 14: (30, 22), 15: (30, 22), 16: (90, 0), 18: (90, 0)}, 16),  # still being fetched
    ({16: 9, 12: 5}, {12: (5, 0), 16: (9, 0), 18: (90, 0)}, 12),  # its archive has nothing for the days between
    ({12: 5, 11: 6}, {11: (6, 0), 12: (5, 0)}, 11),  # silent since the 12th
    ({12: 5, 11: 6}, {}, 17)])
def test_going_back_a_source_is_held_until_the_first_gap(before, archive, first):
    def day(n):
        return date(2026, 12, n)
    held = {("jang", day(n)): count for n, count in {**before, 17: 90, 18: 90}.items()}
    archives = {"jang": {day(n): counts for n, counts in archive.items()}} if archive else {}
    assert feed.first_days({"jang": {D17: False, D18: False}}, held, archives) == {"jang": day(first)}


def test_three_poor_days_of_a_small_source_are_no_gap_while_its_week_is_full():
    def day(n):
        return date(2026, 12, n)
    days = {day(n): False for n in range(17, 24)}
    small = {("k2", day(n)): count for n, count in enumerate([7, 10, 3, 6, 3, 3, 3, 9, 12, 11, 10, 9, 4, 9, 6, 9, 15, 8, 9, 7, 8, 9, 7], start=1)}
    assert feed.first_days({"k2": days}, small, {}) == {"k2": day(1)}
    joined = {key: n for key, n in small.items() if key[1] >= day(12)}  # nothing before: its first week can't hide that
    assert feed.first_days({"k2": days}, joined, {}) == {"k2": day(12)}


# ---- What each level shows ----
DISTRICT, TEHSIL, OTHER = "PAK.004.005.002", "PAK.004.005.002.001", "PAK.004.005.002.002"
TOWNS = {**UNITS, OTHER: {"level": 4, "parent": DISTRICT}, "PAK.004.005.003": {"level": 3, "parent": "PAK.004.005"},
         "PAK.004.005.003.001": {"level": 4, "parent": "PAK.004.005.003"}}
LEVELS = {"1": ALL, "2": ALL, "3": ALL}


def at(options, four, named=None, held=False, source="geo", hidden=(), run="r", proof="1", **more):
    rule = {"en": {"levels": {**LEVELS, "4": four}, **more}}
    return placement.shown_area(TOWNS, options, placement.allowed(TOWNS, rule, hidden, {"en": [run, proof]})["en"], source, named, held)


def test_an_untested_tehsil_is_shown_only_when_the_text_names_it():
    assert at(sure(TEHSIL), SUREST, named=TEHSIL) == TEHSIL
    assert at(sure(TEHSIL), SUREST, named=DISTRICT) == at(sure(TEHSIL), SUREST) == at(sure(TEHSIL), None, named=TEHSIL) == DISTRICT
    assert at(sure(TEHSIL), SUREST, named=OTHER) == DISTRICT  # the text and the model must mean the same one
    assert at(sure(TEHSIL), ALL) == TEHSIL


def test_a_level_can_ask_less_of_the_model_when_the_text_is_clear():
    low = {**SUREST, "cutoff": 0.2}
    assert at([(DISTRICT, 0.7), (TEHSIL, 0.3)], SUREST, named=TEHSIL) == DISTRICT
    assert at([(DISTRICT, 0.7), (TEHSIL, 0.3)], low, named=TEHSIL) == TEHSIL
    assert at([(DISTRICT, 0.9), (TEHSIL, 0.1)], low, named=TEHSIL) == DISTRICT
    assert at([(DISTRICT, 0.4), (TEHSIL, 0.25), (OTHER, 0.35)], low, named=TEHSIL) == TEHSIL  # the text decides which one
    assert at([(DISTRICT, 0.9), ("PAK.004", 0.1)], low, named=TEHSIL) == DISTRICT  # the model didn't think of it
    assert at([(DISTRICT, 0.8), (TEHSIL, 0.2)], low) == at([(OTHER, 0.9)], low, named=DISTRICT) == DISTRICT
    assert at([(TEHSIL, 0.9)], {**ALL, "cutoff": 0.8}, named=OTHER) == TEHSIL  # a level for all goes on by the model
    assert at([("PAK.004", 0.6), (TEHSIL, 0.4)], low, named=TEHSIL) == "PAK.004"  # a tehsil only divides its district's count


def test_an_article_that_is_held_or_was_never_checked_stays_at_its_district():
    for four in (ALL, SUREST):
        assert at(sure(TEHSIL), four, named=TEHSIL, held=True) == at(sure(TEHSIL), four, named=TEHSIL, held=None) == DISTRICT


def test_a_source_can_be_left_at_the_district():
    four = {**SUREST, "not_from": ["geo"]}
    assert at(sure(TEHSIL), four, named=TEHSIL) == DISTRICT and at(sure(TEHSIL), four, named=TEHSIL, source="dawn") == TEHSIL


def test_the_only_tehsil_of_a_district_repeats_it():
    assert at(sure("PAK.004.005.003.001"), ALL) == "PAK.004.005.003"


def test_a_province_or_a_single_tehsil_can_differ():
    assert at(sure(TEHSIL), ALL, **{"in": {"PAK.004": {"4": None}}}) == DISTRICT
    assert at(sure(TEHSIL), None, **{"in": {"PAK.004": {"4": ALL}}}) == TEHSIL
    other = {"in": {"PAK.004": {"4": ALL}, OTHER: {"4": None}}}
    assert at(sure(TEHSIL), None, **other) == TEHSIL and at(sure(OTHER), None, **other) == DISTRICT


def test_what_is_switched_off_by_hand_is_off_whatever_the_setting_says():
    inside = {"in": {DISTRICT: {"4": ALL}}}
    for hidden in (["en", 4, None], ["all", 4, None], ["en", 4, "PAK.004"], ["all", 4, TEHSIL]):
        assert at(sure(TEHSIL), ALL, hidden=[hidden], **inside) == DISTRICT
    assert at(sure(TEHSIL), ALL, hidden=[["ur", 4, None]]) == TEHSIL
    assert at(sure(TEHSIL), ALL, hidden=[["en", 3, None]]) == "PAK.004.005"  # the smaller levels go with it


def test_other_models_or_another_check_of_the_text_switch_a_level_off_until_it_was_tested_with_them():
    four = {**ALL, "for": ["r", "1"]}
    assert at(sure(TEHSIL), four) == TEHSIL
    assert at(sure(TEHSIL), four, run="next") == at(sure(TEHSIL), four, proof="2") == at(sure(TEHSIL), four, proof=None) == DISTRICT


def test_a_tehsil_can_be_left_out_by_the_areas_file():
    kept = {**TOWNS, TEHSIL: {**TOWNS[TEHSIL], "counted": False}}
    shows = placement.allowed(kept, {"en": {"levels": {**LEVELS, "4": ALL}}})["en"]
    assert [placement.shown_area(kept, sure(t), shows, held=False) for t in (TEHSIL, OTHER)] == [DISTRICT, OTHER]


def test_no_level_is_shown_inside_one_that_is_not():
    assert set(placement.allowed(TOWNS, {"en": {"levels": {"1": ALL, "4": SUREST}}})["en"]) == {"PAK.004"}


def test_the_same_switch_lets_an_untested_language_in():
    shows = placement.allowed(TOWNS, {"en": {"levels": dict.fromkeys("123", SUREST)}})["en"]
    assert [placement.shown_area(TOWNS, sure(DISTRICT), shows, named=named) for named in (TEHSIL, DISTRICT, "PAK.004.005", "PAK.004", None)] == [
        DISTRICT, DISTRICT, "PAK.004.005", "PAK.004", None]  # not sure of any: listed, not counted
    abroad = [("OUTSIDE_PAKISTAN", 0.9), (DISTRICT, 0.1)]
    assert placement.shown_area(TOWNS, abroad, shows) is None
    assert placement.shown_area(TOWNS, abroad, shows, named="OUTSIDE_PAKISTAN") == "OUTSIDE_PAKISTAN"  # out of the lists, as the text says so
    assert placement.shown_area(TOWNS, abroad, {}, named="OUTSIDE_PAKISTAN") is None  # the language is switched off
    assert placement.shown_area(TOWNS, sure(DISTRICT), placement.allowed(TOWNS, {"en": {"levels": {}}})["en"], named=DISTRICT) is None


def answers(first, second):
    """What the model says for each type, with these two ahead."""
    return {"politics-and-governance": 0.05, second: 0.15, first: 0.8}


@pytest.mark.parametrize("lang, title, body, event", [
    ("en", "Two robbers killed in police encounter", "The suspects opened fire on a patrol, police said.", "crime"),
    ("en", "CCD kills four wanted men", "They were wanted for murder.", "crime"),
    ("en", "Two killed in police encounter", "The men belonged to a banned group.", "terrorism-and-militancy"),
    ("en", "Constable shot dead at checkpost", "Unknown men opened fire and fled.", "terrorism-and-militancy"),
    ("en", "Constable shot dead at checkpost", "Robbers had fired at the post before.", "terrorism-and-militancy"),
    ("ur", "لاہور میں مبینہ پولیس مقابلہ، دو ملزمان ہلاک", "ملزمان نے پولیس پر فائرنگ کی۔", "crime"),
    ("ur", "فائرنگ سے دو ڈاکو زخمی", "پولیس نے انہیں گرفتار کر لیا۔", "crime"),
    ("ur", "بنوں میں پولیس مقابلہ، دو افراد ہلاک", "پولیس کے مطابق دونوں دہشت گرد تھے۔", "terrorism-and-militancy"),
    ("ur", "پولیس موبائل پر فائرنگ، اہلکار شہید", "نامعلوم افراد فرار ہو گئے۔", "terrorism-and-militancy"),
    ("sd", "پوليس مقابلي ۾ ڌاڙيل مارجي ويو", "", "terrorism-and-militancy"),
])
def test_a_police_shootout_with_robbers_is_crime(lang, title, body, event):
    assert events.corrected(answers("terrorism-and-militancy", "other"), lang, title, body) == event
    assert events.corrected(answers("accident", "crime"), lang, title, body) == "accident"


@pytest.mark.parametrize("lang, title, body, second, event", [
    ("en", "Two hurt as neighbours fire at each other", "They had quarrelled over a wall.", "crime", "crime"),
    ("en", "Two hurt as neighbours fire at each other", "They had quarrelled over a wall.", "other", "terrorism-and-militancy"),  # the model doubts something else
    ("en", "Two hurt as neighbours fire at each other", "Police spoke of terrorism.", "crime", "terrorism-and-militancy"),
    ("en", "Gunmen kill two brothers", "The motive isn't known.", "crime", "terrorism-and-militancy"),
    ("en", "Gunman opens fire at a mosque", "The motive isn't known.", "crime", "terrorism-and-militancy"),
    ("en", "Two vaccinators shot dead", "Gunmen fired at a polio team.", "crime", "terrorism-and-militancy"),
    ("en", "Three labourers shot dead", "The attackers had checked their identity cards.", "crime", "terrorism-and-militancy"),
    ("en", "Constable killed on his way home", "The motive isn't known.", "crime", "terrorism-and-militancy"),
    ("ur", "معمولی جھگڑے پر فائرنگ، ایک شخص قتل", "ملزم فرار ہو گیا۔", "crime", "crime"),
    ("ur", "معمولی جھگڑے پر فائرنگ، ایک شخص قتل", "علاقے میں بم دھماکہ بھی ہوا۔", "crime", "terrorism-and-militancy"),
    ("ur", "مسجد پر فائرنگ، ایک شخص جاں بحق", "ملزم گرفتار کر لیا گیا۔", "crime", "terrorism-and-militancy"),
    ("ur", "مسجد کے قریب جھگڑے پر فائرنگ، ایک شخص قتل", "ملزم فرار ہو گیا۔", "crime", "crime"),
    ("ur", "ٹیم پر فائرنگ، دو ورکرز جاں بحق", "دونوں پولیو کے قطرے پلا رہے تھے۔", "crime", "terrorism-and-militancy"),
    ("ur", "فائرنگ سے تین مزدور جاں بحق", "حملہ آوروں نے پہلے ان کے شناختی کارڈ دیکھے۔", "crime", "terrorism-and-militancy"),
    ("ur", "گھر پر مسلح افراد کا حملہ، ایک شخص قتل", "ملزمان فرار ہو گئے۔", "crime", "terrorism-and-militancy"),
])
def test_a_killing_without_a_word_for_terrorism_is_crime_when_the_model_wavers_towards_it(lang, title, body, second, event):
    assert events.corrected(answers("terrorism-and-militancy", second), lang, title, body) == event


def test_equal_answers_give_one_type_in_any_order():
    given = {"terrorism-and-militancy": 1.0, "other": 0.0, "crime": 0.0, "accident": 0.0}
    assert len({events.corrected(dict(order), "en", "Two hurt in a quarrel", "") for order in (given.items(), reversed(given.items()))}) == 1


@pytest.mark.parametrize("lang, title, answered, event", [
    ("en", "Fog shuts three motorways", "public-services", "natural-disaster-and-weather"),
    ("en", "Flights delayed after heavy snowfall", "public-services", "natural-disaster-and-weather"),
    ("en", "Railways complete the RAIN project", "public-services", "public-services"),
    ("en", "Railways end pettifogging over refunds", "public-services", "public-services"),
    ("en", "Two die in pile-up in dense fog", "accident", "accident"),
    ("ur", "دھند کے باعث موٹروے بند", "public-services", "natural-disaster-and-weather"),
    ("ur", "برفباری کے بعد سڑک بند", "public-services", "natural-disaster-and-weather"),
    ("ur", "بجلی کی بندش سے شہری پریشان", "public-services", "public-services"),
])
def test_fog_and_snow_that_stop_the_traffic_are_weather(lang, title, answered, event):
    assert events.corrected(answers(answered, "crime"), lang, title, "") == event


def reaching(province, country, none=0.0):
    return {"district": round(1 - province - country - none, 5), "province": province, "country": country, "none": none}


@pytest.mark.parametrize("reach, area", [
    (reaching(0.7, 0.1), "PAK.004"),  # 0.7 + 0.1 reaches 0.8
    (reaching(0.1, 0.7), DISTRICT),  # that step failed its reading
    (reaching(0.4, 0.4), "PAK.004"),  # the smaller of two that are as likely
    (reaching(0.7, 0.09), DISTRICT),
    (reaching(0.0, 0.1, none=0.9), DISTRICT),  # "none" moves nothing
    (None, DISTRICT),  # a model that doesn't say
])
def test_a_text_about_more_than_one_district_moves_up(reach, area):
    shows = placement.allowed(TOWNS, {"en": {"levels": {**LEVELS, "3": {**ALL, "reach": 0.8}, "4": ALL}}})["en"]
    place = lambda at, shows: placement.shown_area(TOWNS, sure(at), shows, held=False, reach=reach)
    assert place(DISTRICT, shows) == area
    assert place(TEHSIL, shows) == (TEHSIL if area == DISTRICT else area)
    without = placement.allowed(TOWNS, {"en": {"levels": {**LEVELS, "4": ALL}}})["en"]
    assert (place(DISTRICT, without), place(TEHSIL, without)) == (DISTRICT, TEHSIL)  # no bar is set
    for larger in ("PAK.004.005", "PAK.004", "OUTSIDE_PAKISTAN", "UNPLACED", "PAKISTAN_WIDE"):
        assert place(larger, shows) == larger


def test_the_only_district_of_a_territory_keeps_its_news():
    """Islamabad: a text about a whole province means another one than the place model chose."""
    capital = {"PAK.002": {"level": 1, "parent": None}, "PAK.002.001": {"level": 2, "parent": "PAK.002"}, "PAK.002.001.001": {"level": 3, "parent": "PAK.002.001"}}
    shows = placement.allowed(capital, {"en": {"levels": {**LEVELS, "3": {**ALL, "reach": 0.8}}}})["en"]
    got = [placement.shown_area(capital, sure("PAK.002.001.001"), shows, reach=reach) for reach in (reaching(0.9, 0.0), reaching(0.0, 0.9))]
    assert got == ["PAK.002.001.001"] * 2


def test_only_urdu_news_from_lahore_moves_to_its_province():
    """The one place and language where the step passed its reading."""
    units = {"PAK.004": {"level": 1, "parent": None}, "PAK.004.005": {"level": 2, "parent": "PAK.004"}, "PAK.004.005.001": {"level": 3, "parent": "PAK.004.005"},
             placement.LAHORE: {"level": 3, "parent": "PAK.004.005"}}
    shows = placement.allowed(units)
    place = lambda lang, at, reach: placement.shown_area(units, sure(at), shows[lang], reach=reach)
    assert place("ur", placement.LAHORE, reaching(0.96, 0.02)) == "PAK.004"
    assert place("ur", placement.LAHORE, reaching(0.90, 0.02)) == place("ur", placement.LAHORE, reaching(0.02, 0.96)) == placement.LAHORE
    assert place("ur", "PAK.004.005.001", reaching(1.0, 0.0)) == "PAK.004.005.001"
    assert place("en", placement.LAHORE, reaching(1.0, 0.0)) == placement.LAHORE


def test_a_text_model_reads_what_it_learned_to_read(monkeypatch):
    seen = []

    def model(reads, outputs):
        text = object.__new__(models.TextModel)
        text.reads, text.version = frozenset(reads), ["1"]
        text.tokenizer = type("T", (), {"encode": staticmethod(lambda read: seen.append(read) or read)})
        text.logits = lambda _: np.arange(float(outputs))
        return text
    body = "Rain fell.\nRead more: Snow in Murree\nRoads are open."
    ask = lambda text, last={}: run.text_answer(text, "geo", "en", "Rain", body, None, last)
    three = ask(model(["links"], 23))
    assert seen.pop() == body and three["reach"] is None
    four = ask(model([], 27))
    assert seen.pop() == "Rain fell.\nRoads are open." and max(four["reach"], key=four["reach"].get) == "none"
    assert abs(sum(four["reach"].values()) - 1) < 1e-4 and four["event_options"] == three["event_options"] and four["kind"] == three["kind"]
    ask(model(["headline"], 27))
    assert seen.pop() == "Rain\nRain fell.\nRoads are open."
    again = ask(model([], 27), four)
    assert again == four and not seen  # the stored answer, the reach with it

