"""The looser rule for Sindhi and Pashto Articles that names.py leaves without a place. All sentences are made up."""
import pytest

from naaas import looser
from test_names import BANNU, DADU, SINDH, SUKKUR, rules  # noqa: F401 (rules is a fixture)

PAKISTAN = looser.NATIONAL


@pytest.fixture(scope="module")
def place(rules):  # noqa: F811
    both = {lang: looser.Looser(names) for lang, names in rules.items()}
    return lambda title, body="", lang="sd", event="politics-and-governance": both[lang].place("made_up", title, body, event)


def test_the_area_that_most_of_the_text_speaks_of(place):
    assert place("دادو جي ماڻهن جو مطالبو", "دادو جي ماڻهن پاڻي گهريو آهي.") == DADU
    assert place("ماڻهن جو مطالبو", "سکر جي ماڻهن پاڻي گهريو آهي. سکر جي آفيسرن ٻڌو.") == SUKKUR
    assert place("سکر ۽ لاڙڪاڻو جي ماڻهن جو مطالبو", "سکر ۽ لاڙڪاڻو جا ماڻهو گڏ ٿيا.") == SINDH


def test_whose_decision_applies_to_the_whole_country(place):
    assert place("وفاقي ڪابينا جو فيصلو", "اسلام آباد (رپورٽر) ڪابينا نئون قانون منظور ڪيو.") == PAKISTAN
    assert place("پيٽرول مهانگو ٿي ويو", "ڪراچي (رپورٽر) نئين قيمت جو اعلان ٿيو.", event="economy-and-development") == PAKISTAN
    assert place("وفاقي کابينې نوے قانون منظور کړو", lang="ps", event="education") == PAKISTAN


def test_only_event_types_that_are_mostly_national_give_the_whole_country(place):
    decided = "وفاقي ڪابينا جو فيصلو", "ماڻهن ٻڌو."
    assert place(*decided, event="courts-and-accountability") == PAKISTAN and place(*decided, event="crime") is None
    assert place("وفاقي کابينې نوے قانون منظور کړو", lang="ps") is None  # politics in Pashto


def test_a_dateline_alone_tells_the_area_only_of_news_that_a_bureau_reports_from_its_province(place):
    karachi, islamabad = "ڪراچي (رپورٽر) ماڻهن ڳالهايو.", "اسلام آباد (رپورٽر) ماڻهن ڳالهايو."
    assert place("ماڻهن جو مطالبو", karachi, event="crime") == SINDH and place("ماڻهن جو مطالبو", karachi, event="other") is None
    assert place("ماڻهن جو مطالبو", islamabad, event="crime") == looser.ISLAMABAD and place("ماڻهن جو مطالبو", islamabad) == PAKISTAN


def test_in_pashto_a_dateline_alone_tells_no_area(place):
    said = "خلقو مطالبه کړې", "اسلام آباد: خلقو خبرې وکړې."
    assert all(place(*said, lang="ps", event=event) is None for event in ("politics-and-governance", "crime", "protest-and-unrest", "courts-and-accountability"))
    assert place(*said, lang="ps", event="public-services") == PAKISTAN  # a kind of its own, which Pashto doesn't show
    assert place("خلقو مطالبه کړې", "پېښور: په بنو کښې خلقو خبرې وکړې.", lang="ps") == BANNU  # a place that is named still does


def test_a_province_s_government_and_court_stand_for_the_province(place):
    assert place("سنڌ حڪومت جو نئون فيصلو", "ڪراچي (رپورٽر) ڪابينا جو اجلاس ٿيو.") == SINDH
    assert place("استادن جي ڀرتي جو فيصلو", "ڪراچي (رپورٽر) سنڌ حڪومت استادن جي ڀرتي ڪندي.") == SINDH
    assert place("ڪراچي: سنڌ هاءِ ڪورٽ جو حڪم", "ڪراچي (رپورٽر) عدالت آفيسر کي گهرايو.") == SINDH  # its seat


def test_a_place_concerned_goes_before_who_speaks_of_it(place):
    assert place("وزيراعظم جو دادو لاءِ اعلان", "اسلام آباد (رپورٽر) وزيراعظم دادو لاءِ رقم ڏني.") == DADU
    assert place("تحريک انصاف احتجاج وکړو", "په بنو کښې کارکنان راټول شول.", lang="ps") == BANNU


def test_other_countries_give_nothing_even_where_pakistan_takes_part(place):
    assert place("ايران ۾ ڳالهيون", "وزيراعظم ايران پهتو.") is None
    assert place("پاڪستان ۽ ايران جو معاهدو", "اسلام آباد (رپورٽر) ٻنهي ملڪن معاهدو ڪيو.") is None
    assert place("د افغانستان حکومت سره خبرې", "وزيراعظم خبرې وکړې.", lang="ps") is None


def test_four_is_not_chinese_and_a_number_ends_no_sentence():
    assert looser.plain("چئني صوبن ۾\n 1.5 ارب") == "4 صوبن ۾ 15 ارب"


def test_never_smaller_than_a_district_and_nothing_without_a_name(rules, place):  # noqa: F811
    units = {**rules["sd"].units, DADU + ".001": {"level": 4, "parent": DADU}}
    assert looser.Looser(rules["sd"]).district(DADU) == DADU
    strict = rules["sd"].units
    try:
        rules["sd"].units = units
        assert looser.Looser(rules["sd"]).district(DADU + ".001") == DADU
    finally:
        rules["sd"].units = strict
    assert place("ماڻهن جو مطالبو", "ماڻهن پاڻي گهريو.") is None
