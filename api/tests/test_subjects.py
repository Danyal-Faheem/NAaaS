"""Subjects: that their words can match at all, what they find, and that every endpoint follows. The headlines are made up."""
import base64
import re
from types import SimpleNamespace

import psycopg
import pytest

from app.filters import Filters
from app.subjects import OFFERED_IN, SUBJECTS
from test_api import LEFT_OUT, TALLY, URL, add_result, client, get, read_csv  # noqa: F401 (the first fixture of this file)

LISTS = [(subject, lang) for subject, queries in SUBJECTS.items() for lang in queries]
EXAMPLES = {  # what it finds, and what is near
    ("roads", "en"): (["Snow shuts Example Pass road for a third day", "Highway reopens after protesters leave"],
                      ["Two hurt in road accident near Example Town", "Parties at odds over trade routes blocked by war"]),
    ("roads", "ur"): (["دھند کے باعث موٹروے ایم 2 بند", "مثال پور روڈ دو روز بعد کھول دیا گیا، راستے بحال", "مثال پور میں پرانا پل بہہ گیا", "مثال پور کی شاہراہ سے برف ہٹانے کا کام شروع",
                       "مثال پور کے بازار میں ٹرکوں کے داخلے پر پابندی"],
                      ["مثال پور میں سڑک کی تعمیر کا افتتاح", "سڑک پر ٹرک کھڑا کرکے ٹریفک بلاک کرنے والا گرفتار", "پل کی دیوار ٹوٹ پھوٹ کا شکار", "مثال پور میں کار پل سے گر گئی"]),
    ("roads", "sd"): (["احتجاج ڪندڙن قومي شاهراهه بند ڪري ڇڏي"], ["روڊ حادثي ۾ ٻه ڄڻا زخمي"]),
    ("roads", "ps"): (["د واورې له امله لويه لار بنده شوه"], ["په سړک کې دوه کسان ټپیان شول"]),
    ("fog_snow", "en"): (["Thick fog grounds flights in Example City", "First snowfall of the year in the hills"],
                         ["Snow leopard seen near a village", "Smog worsens in the plains"]),
    ("fog_snow", "ur"): (["پہاڑوں پر برف باری کا سلسلہ جاری", "شدید دھند، پروازیں متاثر"], ["چائے کے نام پر دھندہ بے نقاب", "کھربوں روپے کا ٹیکس وصول"]),
    ("fog_snow", "sd"): (["ميداني علائقن ۾ سخت ڪوهيڙو"], ["شهر ۾ صفائي مهم شروع"]),
    ("fog_snow", "ps"): (["په غرونو کې درنه واوره"], ["په ښار کې د اوبو کمی"]),
    ("weather", "en"): (["Met Office sees a wet week in the north", "Heavy rain expected in Example Division from Friday"],
                        ["Rain floods streets of Example Town", "Gold price forecast for next year"]),
    ("weather", "ur"): (["کل سے بارش کا امکان", "محکمہ موسمیات نے نئی پیشگوئی کردی", "برفباری کہاں ہوگی؟ نئی فورکاسٹ دیکھیے", "دھند میں سفر سے گریز کریں، مثال پور پولیس کی اپیل"],
                        ["موسم سرما کی چھٹیوں کا امکان", "مہنگائی کا طوفان، الرٹ جاری", "بجلی کے آلات خریدتے وقت احتیاط ضروری", "مثال پور میں بارش، واسا الرٹ"]),
    ("weather", "sd"): (["سڀاڻي برسات جي اڳڪٿي"], ["برسات کانپوءِ گهٽين ۾ پاڻي"]),
    ("weather", "ps"): (["سبا د باران وړاندوینه شوې"], ["باران ته خلک خوشحاله شول"]),
    ("earthquakes", "en"): (["Quake of magnitude 4 felt in Example District", "Aftershocks keep villagers outdoors"],
                            ["Budget sends tremors through the market", "Minister sees a political earthquake"]),
    ("earthquakes", "ur"): (["مثال پور میں زلزلے کے جھٹکے", "زلزلہ متاثرین کیلئے خیمے"], ["عوام کو بجلی کا جھٹکا", "مثال پور میں مہنگائی کا سونامی"]),
    ("earthquakes", "sd"): (["زلزلي جا جهٽڪا محسوس ڪيا ويا"], ["شهر ۾ ڌماڪو"]),
    ("earthquakes", "ps"): (["په سوات کې زلزله وشوه"], ["په ښار کې چاودنه"]),
    ("power_gas", "en"): (["Load-shedding of ten hours angers Example Town", "Gas shortage returns with the cold", "CNG pumps of Example District shut for a week",
                           "Example Valley without power for nine days"],
                          ["Power theft: three meters removed", "Ministers discuss a power sharing deal", "Party promises relief once in power", "Tear gas used as protest turns violent",
                           "Power supply firms to be privatised by June"]),
    ("power_gas", "ur"): (["کل چھ گھنٹے بجلی بند رہے گی", "شہر میں گیس کی لوڈ شیڈنگ"], ["بجلی چوری پر مقدمہ درج", "گیس لیکیج سے دو افراد بے ہوش"]),
    ("power_gas", "sd"): (["شهر ۾ ڏهه ڪلاڪ لوڊشيڊنگ"], ["بجلي چوري خلاف مهم، ميٽر بند"]),
    ("power_gas", "ps"): (["په کلي کې برېښنا بنده ده"], ["د برېښنا نوې بیه اعلان شوه"]),
    ("prices", "en"): (["Flour gets dearer again", "Petrol down by Rs3 from Monday"], ["Growers want a higher price for sugarcane", "Gold price drops again"]),
    ("prices", "ur"): (["آٹا مزید مہنگا", "پیٹرول 3 روپے فی لیٹر سستا"], ["گنے کی قیمت مقرر", "سونا مہنگا ہوگیا"]),
    ("prices", "sd"): (["اٽو وري مهانگو"], ["سون سستو ٿي ويو"]),
    ("prices", "ps"): (["د اوړو بیه لوړه شوه"], ["د سرو زرو بیه لوړه شوه"]),
    ("schools", "en"): (["Schools to stay closed on Monday", "Matric exams postponed by a week", "Schools may hold winter camps, minister says", "Example Board to publish Class 9 results",
                         "Example University opens admissions for spring", "PPSC exam schedule is out"],
                        ["Students plant trees at a school", "Court announces its winter holidays", "PPSC publishes results of its written test", "Students sell crafts at a winter fair"]),
    ("schools", "ur"): (["سکولوں میں سردیوں کی چھٹیاں", "میٹرک کے امتحانات ملتوی", "نہم جماعت کے نتائج کل آئیں گے", "مثال پور کے سکولوں میں ونٹر کیمپ لگیں گے"],
                        ["ہائیکورٹ میں سرما کی تعطیلات", "سکول میں نئی لائبریری کا افتتاح", "پی پی ایس سی کے امتحان کے نتائج", "وزیر داخلہ کی مہم شروع"]),
    ("schools", "sd"): (["سنڌ جا اسڪول سومر تائين بند"], ["اسڪول ۾ وڻ پوکيا ويا"]),
    ("schools", "ps"): (["ښوونځي به سبا بند وي"], ["په ښوونځي کې نوی کتابتون"]),
    ("polio", "en"): (["Anti-polio drive starts in Example District", "Measles vaccine reaches remote villages", "Example District opens two EPI centres"],
                      ["Lawmaker keeps immunity from arrest", "Health teams begin a dengue campaign", "Measles spreads in Example District", "Farmers want vaccines for their cattle"]),
    ("polio", "ur"): (["انسداد پولیو مہم کل سے", "بچوں کو حفاظتی ٹیکے لگائے گئے", "مثال پور میں ای پی آئی مراکز کا دورہ"],
                      ["ملزم حفاظتی تحویل میں", "انسداد منشیات مہم شروع", "مثال پور میں خسرہ پھیلنے لگا", "مویشیوں کی ویکسینیشن شروع"]),
    ("polio", "sd"): (["پوليو مهم سڀاڻي کان"], ["منشيات خلاف مهم"]),
    ("polio", "ps"): (["د پولیو نوی کمپاین پیل شو"], ["د مخدره توکو پر ضد کمپاین"]),
}


@pytest.fixture(scope="module")
def cur(client):  # noqa: F811
    with psycopg.connect(URL, autocommit=True) as c, c.cursor() as cur:
        yield cur


@pytest.mark.parametrize("subject,lang", LISTS)
def test_every_word_is_as_the_index_has_it(cur, subject, lang):
    query = SUBJECTS[subject][lang]
    words = re.findall(r"'([^']*)'", query)
    folded = [w for w, in cur.execute("select public.fold_title(w) from unnest(%s::text[]) with ordinality u(w, n) order by n", (words,))]
    assert words == folded and all(words) and not any(" " in w for w in words)
    [(lexemes,)] = cur.execute("select %s::tsquery::text", (query,)).fetchall()  # valid, and nothing in it was ignored
    assert re.findall(r"'([^']*)'", lexemes) == words


def test_there_is_an_example_for_every_list():
    assert set(EXAMPLES) == set(LISTS)


@pytest.mark.parametrize("subject,lang", LISTS)
def test_a_subject_finds_its_headlines_and_not_the_near_ones(cur, subject, lang):
    found, near = EXAMPLES[subject, lang]
    rows = cur.execute("select t from unnest(%s::text[]) t where public.title_words(t) @@ %s::tsquery", (found + near, SUBJECTS[subject][lang])).fetchall()
    assert sorted(t for t, in rows) == sorted(found)


HEADLINES = [  # Source, language, headline, whether it is of a sensitive kind
    ("geo", "en", "Snow shuts Example Pass road", False), ("dawn", "en", "Highway reopens near Example Town", False), ("aaj", "ur", "دھند کے باعث موٹروے بند", False),
    ("geo", "en", "Road accident near Example Town", False), ("geo", "en", "Road closed after a family dies", True), ("geo", "en", "Road closed, not checked yet", None),
    ("aaj", "ur", "Example Road closed", False)]  # an English headline of an Urdu Article: its list has no such word
ROADS = {title for _, _, title, _ in HEADLINES[:3]}


@pytest.fixture
def headlines(cur):
    cur.execute("insert into sources (id, name, lang) values ('awaz', 'Awaz', 'sd') on conflict do nothing")
    for i, (source, lang, title, held) in enumerate(HEADLINES):
        cur.execute("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1, text_offset, text_length)"
                    " values (%s, %s, %s, %s, '2026-12-28T08:00:00Z', '2026-12-28', 'poll', now(), '', 0, 0) returning id", (f"https://x.test/subject-{i}", source, lang, title))
        add_result(cur, cur.fetchone()[0], ["X1", "UNPLACED", "D1", "OUTSIDE_PAKISTAN"][i % 4], held=held)
    yield cur
    cur.execute("delete from articles where url like 'https://x.test/subject-%'; delete from sources where id = 'awaz'")


def titles(client, **params):  # noqa: F811
    return {a["title"] for i in get(client, "articles", limit=200, **params)["items"] for a in [i, *i["also"]]}


@pytest.mark.parametrize("params,expected", [
    ({}, 3), ({"lang": "en"}, 2), ({"lang": "ur"}, 1), ({"lang": "sd"}, 0), ({"q": "snow"}, 1), ({"q": "بند"}, 1), ({"area": "D1"}, 2), ({"within": "X1"}, 1),
    ({"source": "dawn"}, 1), ({"event": "crime"}, 3), ({"event": "health"}, 0), ({"events_only": "true"}, 3), ({"to": "2026-12-27"}, 0), (LEFT_OUT, 3)])
def test_every_endpoint_follows_a_subject_with_the_other_filters(client, headlines, params, expected):  # noqa: F811
    params = {"subject": "roads", **params}
    c, listed = get(client, "counts", **params), get(client, "articles", **params)
    assert listed["total"] == len(read_csv(client, **params)) == c["total"]["articles"] == expected and c["not_placed"] == 0
    assert sum(d["articles"] for d in get(client, "timeline", **params)["days"]) == expected
    for key in TALLY:
        assert sum(x[key] for x in c["parts"] + c["specials"]) + (c["not_specified"][key] if "area" not in params or c["parts"] else 0) == c["total"][key]
    old = base64.urlsafe_b64encode(b"2026-12-28|0|").decode()  # as if every Article had come after it
    assert get(client, "articles", new_since=old, **params)["total"] == expected


def test_a_subject_finds_no_article_of_a_sensitive_kind_unchecked_or_with_such_a_copy(client, headlines):  # noqa: F811
    assert titles(client, subject="roads") == ROADS
    headlines.execute("update articles set copy_group = 5 where title in ('Snow shuts Example Pass road', 'Road closed, not checked yet')")
    assert titles(client, subject="roads") == ROADS - {"Snow shuts Example Pass road"}


def test_a_language_that_no_subject_is_offered_in_is_still_found_among_all_languages(client, headlines):  # noqa: F811
    assert "sd" not in OFFERED_IN
    headlines.execute("update meta set value = value || '{\"sd\": \"1\"}' where key = 'words'")
    headlines.execute("insert into articles (url, source, lang, title, published_at, day, discovery, fetched_at, text_sha1, text_offset, text_length) values"
                      " ('https://x.test/subject-sd', 'awaz', 'sd', 'برف سبب مثال پور روڊ بند', '2026-12-28T08:00:00Z', '2026-12-28', 'poll', now(), '', 0, 0) returning id")
    add_result(headlines, headlines.fetchone()[0], held=False)
    try:
        assert titles(client, subject="roads") - ROADS == titles(client, subject="roads", lang="sd") == {"برف سبب مثال پور روڊ بند"}
    finally:
        headlines.execute("update meta set value = value - 'sd' where key = 'words'")


def test_a_translated_headline_is_found_through_the_publishers_own(client, headlines):  # noqa: F811
    headlines.execute("insert into translations (article_id, lang, title, title_md5)"
                      " select id, 'pnb', 'سڑک', md5(title) from articles where title in ('Snow shuts Example Pass road', 'Road accident near Example Town')")
    headlines.execute("""insert into meta values ('translated', '{"pnb": {"from": "2026-12-28", "to": "2026-12-28", "articles": 2}}')""")
    try:
        assert titles(client, subject="roads", lang="pnb") == {"Snow shuts Example Pass road"}
    finally:
        headlines.execute("delete from meta where key = 'translated'")


def test_an_unknown_subject_is_refused_and_meta_lists_the_known_with_the_languages_to_offer(client):  # noqa: F811
    for path in ("counts", "articles", "timeline", "articles.csv"):
        assert client.get(f"/api/{path}", params={"subject": "nope"}).status_code == 422
    assert get(client, "meta")["subjects"] == [{"id": subject, "languages": ["en", "ur"]} for subject in SUBJECTS]


def test_a_subject_uses_the_index_of_the_search(cur, headlines):
    cur.execute("set enable_seqscan = off")
    words, params = Filters(subject="roads").about(SimpleNamespace(translated={}), "a")
    plan = "\n".join(line for line, in cur.execute(f"explain select 1 from articles a where {words}", params))
    assert plan.count("Bitmap Index Scan on articles_title_words") == len(SUBJECTS["roads"])
