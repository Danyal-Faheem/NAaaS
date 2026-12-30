"""Reports on a named case share their mark. The names, headlines and texts are invented."""
import itertools

import pytest
from test_copies import WITH_TEHSILS, worker, words  # noqa: F401 (worker is a fixture)
from test_feed_db import URL, conn, start  # noqa: F401 (two are fixtures)
from test_worker import ROW

from naaas import cases, run

pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL not set")
TOLD, AGAIN = "Court hears child in Shabnam Farzi murder case", "Lawyer: child saw all, Shabnam Farzi's murder trial told"  # with "child" marked by their words
COURT, FAMILY = "Judge calls police chief in Shabnam Farzi murder case", "Shabnam Farzi’s family meets minister"
OTHER = "Farzi hall opens with songs by Shabnam"


def report(day, title):
    """An Article of its own, on a day such as 12-20."""
    return {**ROW, "url": f"https://x.test/{day}", "title": title, "day_pkt": f"2026-{day}", "published_at_utc": f"2026-{day}T05:00:00+00:00",
            "fetched_at_utc": f"2026-{day}T06:00:00+00:00", "body_text": f"{title} {day}", "body_sha1": day.replace("-", "0") * 8}


def marked(worker):  # noqa: F811
    return {day for day, held in worker.conn.execute("select split_part(url, '/', 4), held from articles") if held}


def test_half_of_the_reports_mark_the_others_and_fewer_free_them(worker):  # noqa: F811
    worker.all(report("12-20", TOLD), report("12-21", OTHER), report("12-22", FAMILY))
    assert marked(worker) == {"12-20"}  # one headline alone may have any two words before "murder case"
    worker.all(report("12-23", COURT))
    assert marked(worker) == {"12-20"}  # one of three
    worker.all(report("12-24", AGAIN))
    assert marked(worker) == {"12-20", "12-22", "12-23", "12-24"}
    worker.all(report("12-25", COURT))
    assert marked(worker) == {"12-20", "12-24"}
    before = worker.versions()
    worker.restart(), worker.compare(), worker.process(), worker.load()
    assert worker.versions() == before


def test_a_name_written_as_one_word_is_the_same_name(worker):  # noqa: F811
    one = "ShabnamFarzi’s family meets minister"
    for rows in itertools.permutations([report("12-20", TOLD), report("12-21", AGAIN), report("12-22", one)]):
        worker.conn.execute("truncate articles restart identity cascade; truncate feed")
        worker.rows = []
        worker.all(*rows)
        assert marked(worker) == {"12-20", "12-21", "12-22"}
    assert cases.as_one("ali noor") == "alinoor" and cases.as_one("ali rao") is None  # as short as this it could be another word


def test_the_order_of_arrival_does_not_matter(worker):  # noqa: F811
    for order in itertools.permutations([report("12-20", TOLD), report("12-21", COURT), report("12-22", FAMILY), report("12-23", AGAIN)]):
        worker.conn.execute("truncate articles restart identity cascade; truncate feed")
        worker.rows = []
        for row in order:
            worker.load(row), worker.process()
        assert marked(worker) == {"12-20", "12-21", "12-22", "12-23"}


def test_no_mark_goes_to_another_case(worker, monkeypatch):  # noqa: F811
    """Not to one that shares reports with it, and not to one of the same name in another season."""
    monkeypatch.setattr(run, "PROCESS_SINCE", "2026-10-01")
    first = report("12-20", TOLD), report("12-21", AGAIN), report("12-22", COURT + ", Gulrez Naqli too"), report("12-23", FAMILY + " and Gulrez Naqli")
    second = report("12-24", "Gulrez Naqli murder case put off"), report("12-25", "Strike over Gulrez Naqli murder case")
    earlier = report("11-19", COURT), report("11-18", COURT)
    worker.all(*first, *second, *earlier)
    assert marked(worker) == {"12-20", "12-21", "12-22", "12-23"}


def test_a_report_is_never_free_while_new_words_are_on_the_way(worker, monkeypatch):  # noqa: F811
    worker.all(report("12-20", TOLD), report("12-21", COURT))
    words(monkeypatch, "2", "child")
    worker.restart()
    monkeypatch.setattr(run, "REREAD", 1)  # the newest first, whose own words tell nothing
    with open(worker.path, "rb") as texts:
        below = run.reread(worker.conn, WITH_TEHSILS, {"en": "r"}, texts)
        assert marked(worker) == {"12-21"}
        run.reread(worker.conn, WITH_TEHSILS, {"en": "r"}, texts, below)
    assert marked(worker) == {"12-20", "12-21"}


def test_what_an_earlier_version_took_for_a_name_is_forgotten_at_the_start(worker, monkeypatch):  # noqa: F811
    with monkeypatch.context() as earlier:
        earlier.setattr(cases, "NO_NAME", frozenset())
        worker.all(report("12-20", "Court hears child in TikToker Farzi murder case"), report("12-21", "Lawyer heard in TikToker Farzi murder case"),
                   report("12-22", TOLD), report("12-23", COURT))
    assert marked(worker) == {"12-20", "12-21", "12-22", "12-23"}
    worker.restart()
    assert marked(worker) == {"12-20", "12-22", "12-23"}
    assert worker.conn.execute("select distinct name from case_reports").fetchall() == [("shabnam farzi",)]


def test_what_is_a_name(conn):  # noqa: F811
    def name(headline):
        return cases.name_of(conn.execute("select public.fold_title(%s)", (headline,)).fetchone()[0])
    for headline in (COURT, AGAIN, "SHABNAM FARZI RAPE CASE: two held", "Shabnam Farzi gang-rape probe", "Shabnam Farzi death inquiry opens"):
        assert name(headline) == "shabnam farzi", headline
    for headline in ("شبنم فرضی قتل کیس، سماعت ملتوی", "شبنم فرضی کے قتل کیس میں پیشرفت", "شبنم فرضی زیادتی کیس", "شبنم فرضی ہراسانی کیس", "شبنم فرضي قتل ڪيس"):
        assert name(headline) == "شبنم فرضی", headline
    assert (name("فرضی خاتون قتل کیس"), name("طالب فرضی قتل کیس"), name("شہر فرضی قتل کیس")) == ("فرضی خاتون", "طالب فرضی", "شہر فرضی")
    for headline in ("Four accused in murder case", "Murder case opens", "Shabnam Farzi defamation case", "خاتون سے زیادتی کیس", "لاہور میں قتل کیس", "بچی کے قتل کیس",
                     "Police register murder case", "Two students murder case", "ٹک ٹاکر قتل کیس", "لاہور ہائیکورٹ قتل کیس", "طالب علم قتل کیس", "معصوم بچوں کے قتل کیس",
                     "حیدر آباد قتل کیس", "قائد شہر قتل کیس", "Quaid City murder case"):
        assert name(headline) is None, headline
    letters = "".join(sorted({c for c in cases.KIND + cases.CASE + "".join(cases.NO_NAME) if c.isalpha()}))
    assert conn.execute("select public.fold_title(%s)", (letters,)).fetchone()[0] == letters  # or they would never be found
