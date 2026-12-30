"""The rule that places Sindhi and Pashto news by names alone. All sentences are made up."""
import json

import pytest

from naaas import evidence, names, placement, run

SINDH, PUNJAB, KP, BALOCHISTAN, ISLAMABAD = "PAK.005", "PAK.004", "PAK.003", "PAK.001", "PAK.002"
KHAIRPUR, DADU, BAHAWALPUR, SUKKUR, LARKANA = "PAK.005.007.001", "PAK.005.001.002", "PAK.004.001.001", "PAK.005.007.003", "PAK.005.004.004"
KARACHI, KORANGI, KHYBER, NORTH, SOUTH, BANNU = "PAK.005.003", "PAK.005.003.003", "PAK.003.007.002", "PAK.003.001.003", "PAK.003.002.002", "PAK.003.001.001"
QUETTA, MARDAN = "PAK.001.004.003", "PAK.003.006.001"
HAZARA, LOWER_KOHISTAN = "PAK.003.003", "PAK.003.003.004"
FORMS = {
    "sd": {SINDH: "سنڌ", PUNJAB: "پنجاب", KP: "خيبر پختونخوا", BALOCHISTAN: "بلوچستان", ISLAMABAD: "اسلام آباد", KHAIRPUR: "خيرپور|خيرپور ميرس",
           DADU: "دادو|خيرپور ناٿن شاهه", BAHAWALPUR: "خيرپور ڊاهه|بهاولپور", SUKKUR: "سکر|روهڙي", LARKANA: "لاڙڪاڻو|لاڙڪاڻي",
           KARACHI: "ڪراچي|ڪراچيءَ", KORANGI: "لانڍي", "town": {LARKANA: "رستم"}, QUETTA: "ڪوئيٽا", LOWER_KOHISTAN: "لوئر ڪوهستان", "cue": {KHYBER: "باڙا", HAZARA: "ڪوهستان"}, "level": {KHYBER: "خيبر"}, "-": "جهلم|مري خان",
           "OUT": "ڀارت|دهلي|ايران"},
    "ps": {KP: "خېبر پښتونخوا|وزيرستان", BANNU: "بنو", NORTH: "شمالي وزيرستان", SOUTH: "جنوبي وزيرستان", MARDAN: "مردان", QUETTA: "کوئټه",
           BALOCHISTAN: "بلوچستان", ISLAMABAD: "اسلام آباد", "cue": {QUETTA: "کوټه"}, "level": {KHYBER: "خېبر"}, "-": "", "OUT": "کابل|افغانستان|خوست"},
}
UNITS = {area[:n]: {"level": level, "parent": area[:n - 4] if level > 1 else None}  # with the areas around those named above
         for area in (placement.LAHORE, SINDH, PUNJAB, KP, BALOCHISTAN, ISLAMABAD, KHAIRPUR, DADU, BAHAWALPUR, SUKKUR, LARKANA, KARACHI, KORANGI, KHYBER, NORTH,
                      SOUTH, BANNU, QUETTA, MARDAN, HAZARA, LOWER_KOHISTAN) for level, n in enumerate(range(7, len(area) + 1, 4), 1)}
AROUND_LAHORE = {area: UNITS[area] for area in ("PAK.004", "PAK.004.005", placement.LAHORE)}  # the settings name it, so every list needs it
ABOUT = {"sd": {"abroad": ["آمريڪي", "ڀارتي"], "home": ["پاڪستان~", "ڪشمير~", "رپين"], "general": ["تحقيق~"]},
         "ps": {}}


@pytest.fixture(scope="module")
def rules(tmp_path_factory):
    rules = {}
    for lang, forms in FORMS.items():
        listed = {}
        for area, text in forms.items():
            for use, some in ((area, text),) if isinstance(text, dict) else (("-" if area in ("-", "OUT") else "sure", {area: text}),):
                listed |= {names.key(lang, form): [a, use] for a, all_ in some.items() for form in all_.split("|") if form}
        path = tmp_path_factory.mktemp(lang) / "names.json"
        path.write_text(json.dumps({"lang": lang, **ABOUT[lang], "names": listed}))
        rules[lang] = names.Names(path, UNITS)
    return rules


@pytest.fixture(scope="module")
def place(rules):
    return lambda title, body="", lang="sd", source="made_up": rules[lang].place(source, title, body)


def test_the_headline_names_where_it_happened(place):
    assert place("دادو ۾ فائرنگ، ٻه ڄڻا زخمي") == DADU
    assert place("دادو: چورن دڪان مان ٻه لک کنيا، پوليس ڪيس داخل") == DADU
    assert place("بنو کښې په پوليسو حمله، دوه کسان ژوبل شوي", lang="ps") == BANNU


def test_three_places_called_khairpur(place):
    assert place("خيرپور ۾ روڊ حادثو، ٻه ڄڻا فوت") == KHAIRPUR
    assert place("خيرپور ناٿن شاهه ۾ روڊ حادثو، ٻه ڄڻا فوت") == DADU
    assert place("خيرپور ڊاهه ۾ روڊ حادثو، ٻه ڄڻا فوت") == BAHAWALPUR


def test_khyber_alone_may_be_the_province_or_the_pass(place):
    assert place("خيبر پختونخوا ۾ ٻوڏ، ندين ۾ پاڻي وڌي ويو") == KP
    assert place("خيبر ۾ ٻوڏ، ندين ۾ پاڻي وڌي ويو") is None
    assert place("خيبر ضلعي ۾ ٻوڏ، ندين ۾ پاڻي وڌي ويو") == KHYBER
    assert place("خېبر کښې باران، رود کښې اوبه زياتې شوې", lang="ps") is None
    assert place("خېبر ضلع کښې باران، رود کښې اوبه زياتې شوې", lang="ps") == KHYBER


def test_waziristan_alone_is_two_districts(place):
    assert place("وزيرستان کښې چاودنه، درې کسان ژوبل", lang="ps") == KP
    assert place("شمالي وزيرستان کښې چاودنه، درې کسان ژوبل", lang="ps") == NORTH


def test_a_name_that_is_also_a_word_needs_a_cue(place):
    assert place("کوټه کښې زياتوالې شوې، د غنمو قيمت راکوز", lang="ps") is None  # a quota
    assert place("د بلوچستان ښار کوټه کښې چاودنه، دوه کسان ژوبل", lang="ps") == QUETTA


@pytest.mark.parametrize("title", [
    "سکر هاءِ ڪورٽ جو وڏو فيصلو، ٻه ملازم برطرف",  # a court for many districts
    "لاڙڪاڻو بورڊ جي نتيجن جو اعلان",
    "ڪمشنر سکر پاران اوچتو چاپو، ٽي دڪان سيل",  # a person
    "سنڌ ۽ پنجاب جي واپارين وچ ۾ نئون معاهدو",
    "شاگرد مري خان گولي لڳڻ سبب فوت",
    "اسلام آباد جي وزارت طرفان نئون شيڊول جاري",  # the government
    "دادو ۾ جلسي کي خطاب ڪندي اڳواڻ چيو ته چونڊون وقت تي ٿينديون",  # words
    "ملڪ ۾ امن ضروري آهي: سکر ۾ اڳواڻ جي ڳالهه ٻولهه",
])
def test_a_name_that_does_not_say_where_it_happened(place, title):
    assert place(title) is None


def test_islamabad_counts_only_where_something_happened(place):
    assert place("اسلام آباد ۾ فائرنگ، ٻه ڄڻا زخمي") == ISLAMABAD
    for title in ("اسلام آباد: ڪابينا پاران نئين پاليسي جي منظوري", "اسلام آباد ۾ ٻن ملڪن وچ ۾ نئون معاهدو"):
        assert place(title) is None
    title = "اسلام آباد کښې چاودنه، دوه کسان ژوبل"
    assert place(title, lang="ps") == ISLAMABAD and place(title, lang="ps", source="afintl_pashto") is None
    assert place("اسلام آباد باندې نيوکې زياتې شوې", lang="ps") is None


def test_kohistan_is_also_a_part_of_sindh(place):
    assert place("ڪوهستان ۾ فائرنگ، ٻه ڄڻا زخمي") is None
    assert place("لوئر ڪوهستان ۾ فائرنگ، ٻه ڄڻا زخمي") == LOWER_KOHISTAN
    assert place("ڪوهستان ضلعي ۾ فائرنگ، ٻه ڄڻا زخمي") == HAZARA


def test_a_list_counts_as_a_whole(place):
    assert place("دادو، سکر ۽ لاڙڪاڻو ۾ برسات، ٻه ڄڻا زخمي") == SINDH
    assert place("دادو، نامعلوم ۽ سکر ۾ برسات، ٻه ڄڻا زخمي") == SINDH
    assert place("سکر ۽ خيرپور ۾ برسات، ٻه ڄڻا زخمي", "سکر ۾ برسات پئي.") == "PAK.005.007"
    assert place("دادو، سکر ۽ لاڙڪاڻو جا آفيسر تبديل") is None
    assert place("سنڌ جي دادو ۽ بلوچستان جي ڪوئيٽا ۾ حملا") is None
    assert place("لانڍي ۽ ڪراچي جي ٻين علائقن ۾ بجلي بند") == KARACHI
    assert place("ڪراچي، لانڍي ۾ فائرنگ، ٻه ڄڻا زخمي") == KORANGI  # an address
    assert place("دادو سميت ڪيترن ئي ضلعن ۾ برسات") is None
    assert place("دادو سميت ٽن شهرن مان ڏهه چور گرفتار") is None  # from three cities, Dadu among them
    assert place("دادو، فائرنگ ۾ ٻه ڄڻا زخمي") == DADU


def test_a_division_named_after_its_district(place):
    assert place("سکر ڊويزن ۾ ٻوڏ") == "PAK.005.007"
    assert place("سکر ضلعي ۾ ٻوڏ") == SUKKUR


def test_what_is_only_announced(place):
    assert place("دادو ۾ 20 جنوري تي مارچ جو اعلان") is None
    assert place("سنڌ ۾ هڙتال جو اعلان") is None
    assert place("سنڌ ۾ اسڪولن جي موڪلن جو اعلان") == SINDH
    assert place("سنڌ حڪومت پاران پوليو مهم هلائڻ جو اعلان") == SINDH


def test_questions_and_comparisons(place):
    assert place("پنجاب ۾ غربت ڇو وڌي؟") is None
    assert place("پنجاب ۾ سڀ کان وڌيڪ غربت") is None
    assert place("ڌماڪو ڪيئن ٿيو؟ دادو ۾ ٻه ڄڻا گرفتار") == DADU


def test_the_text_speaks_against_the_headline(place):
    title = "سکر ڀرسان ٻن ڄڻن جا لاش هٿ"
    assert place(title, "سکر ڀرسان ٻن ڄڻن جا لاش هٿ آيا.") == SUKKUR
    assert place(title, "سنڌ جي دادو ضلعي جي سکر واري علائقي مان ٻه لاش مليا.") is None
    assert place(title, "سکر، دادو ۽ لاڙڪاڻو جي وارثن کي اطلاع ڏنو ويو.") is None
    assert place(title, "سنڌ ۾ ٻه لاش مليا.") is None


def test_weather_places_nothing_unless_it_hurt_somebody(place):
    assert place("دادو ۾ برسات جي اڳڪٿي") is None
    assert place("سنڌ ۾ گرمي جي لهر، دادو ۾ پارو 45 ڊگري") is None
    assert place("پنجاب ۽ دادو ۾ برساتون") is None
    assert place("دادو ۾ ٻوڏ جو خطرو", "موسميات کاتي موجب دادو ۾ پاڻي وڌندو.") is None
    assert place("دادو ۾ برسات، ڇت ڪرڻ سبب ٽي ڄڻا فوت") == DADU


def test_a_province_as_the_scene_beside_a_smaller_one(place):
    assert place("سنڌ ۾ ڌماڪو، دادو ۾ فائرنگ") is None
    assert place("پنجاب ۽ دادو ۾ فائرنگ") is None
    assert place("سنڌ جي شهر دادو ۾ فائرنگ") == DADU


def test_a_headline_s_province_is_not_made_more_exact(place):
    assert place("سنڌ ۾ فائرنگ جا واقعا، ٻه ڄڻا زخمي", "دادو ۾ فائرنگ ٿي.") == SINDH


def test_one_of_various_areas_is_an_example(place):
    assert place("ڪراچي ۾ فائرنگ، ٻه ڄڻا زخمي", "لانڍي ۾ فائرنگ ٿي.") == KORANGI
    assert place("ڪراچي جي مختلف علائقن ۾ فائرنگ، ٻه ڄڻا زخمي", "لانڍي ۾ فائرنگ ٿي.") == KARACHI
    assert place("ڪراچي ۾ فائرنگ، ٻه ڄڻا زخمي", "شهر جي مختلف علائقن ۾ فائرنگ ٿي. لانڍي ۾ هڪ ڄڻو زخمي ٿيو.") == KARACHI
    assert place("فائرنگ ۾ ٻه ڄڻا زخمي", "مختلف علائقن ۾ فائرنگ ٿي. لانڍي ۾ هڪ ڄڻو زخمي ٿيو.") is None


def test_a_home_is_no_scene(place):
    assert place("ڪراچي ۾ هڪ ڄڻو زخمي", "لانڍي جي رهواسي کي اسپتال آندو ويو.") == KARACHI
    assert place("دادو واسي نوجوان فائرنگ ۾ زخمي") is None
    assert place("فائرنگ ۾ نوجوان زخمي", "لانڍي ۾ رهندڙ نوجوان زخمي ٿيو.") is None


def test_where_somebody_went_missing_is_no_scene_but_an_abduction_is(place):
    assert place("دادو مان گم ٿيل نوجوان جو لاش هٿ") is None
    assert place("دادو مان اغوا ڪيل ٻار بازياب") is None
    assert place("دادو مان ٻه ڄڻا اغوا") == DADU


@pytest.mark.parametrize("title, body", [
    ("دادو مان آيل نياپو", ""),
    ("’دادو ۾ ٿيل حملو دشمنن ڪرايو هو‘", ""),
    ("دادو حادثي ۾ فوت ٿيلن جي تدفين", ""),
    ("سنڌ ۾ باهه وسائڻ جو نسخو", "ليکڪ: هڪ ڄڻو. سنڌ ۾ باهه لڳل آهي."),
    ("دادو واقعي جا جوابدار گرفتار، سکر ۾ مظاهرو", ""),
])
def test_words_ceremonies_and_two_scenes(place, title, body):
    assert place(title, body) is None


def test_a_court_s_dateline_is_not_the_scene(place):
    assert place("دڪان ۾ چوري، چور گرفتار", "دادو (رپورٽر) پوليس چور کي پڪڙيو.") == DADU
    assert place("عدالت جي حڪم تي آفيسر گرفتار", "دادو (رپورٽر) جج سخت ڪاوڙ ڪئي.") is None


def test_pashto_keeps_the_rule_that_passed_its_reading(place):
    assert place("بنو کښې چاودنه ولې وشوه؟", lang="ps") == BANNU


def test_two_districts_give_the_area_that_holds_both_or_nothing(place):
    assert place("دادو ۽ سکر ۾ فائرنگ، ٽي ڄڻا زخمي") == SINDH
    assert place("دادو ۽ بهاولپور ۾ فائرنگ، ٽي ڄڻا زخمي") is None


def test_the_smallest_area_that_the_text_names_inside_the_headlines(place):
    title = "ڪراچي ۾ ڪار جي ٽڪر سبب پورهيت زخمي"
    assert place(title) == KARACHI
    assert place(title, "ڪراچي جي علائقي لانڍي ۾ تيز رفتار ڪار پورهيت کي ٽڪر هنئي.") == KORANGI
    assert place(title, "دادو ۾ تيز رفتار ڪار پورهيت کي ٽڪر هنئي.") is None  # they differ


def test_the_paper_s_own_city_places_nothing(place):
    title, body = "ٽرڪ جي ٽڪر ۾ ٻه ڀائر فوت", "ڪراچي (رپورٽر) ٽرڪ جي ٽڪر ۾ ٻه ڀائر فوت ٿي ويا."
    assert place(title, body) is None
    assert place(title, body.replace("ڪراچي", "دادو", 1)) == DADU  # its own reporter in a town
    assert place("ڪراچي: ڪابينا پاران نئين پاليسي جي منظوري") is None


def test_news_from_abroad_gives_nothing(place):
    assert place("دهلي ۾ فائرنگ، ٻه ڄڻا زخمي", "دهلي ۾ فائرنگ ٿي. زخمين مان هڪ اڳ خيرپور ۾ رهندو هو.") is None
    assert place("خوست کښې چاودنه، دوه کسان ژوبل", "دا پېښه د بنو سره نزدې وشوه.", lang="ps") is None
    title, body = "چاودنه کښې درې کسان ژوبل شوي", "په مردان کښې چاودنه وشوه."
    assert place(title, body, lang="ps") == MARDAN
    assert place(title, body, lang="ps", source="afintl_pashto") is None  # there only a headline counts


def test_a_province_counts_when_the_headline_says_it_happened_there_or_its_government_decided(place):
    assert place("سنڌ ۾ اسڪولن جون موڪلون وڌايون ويون") == SINDH
    assert place("سنڌ حڪومت آبادگارن لاءِ رقم جاري ڪئي") == SINDH
    assert place("سنڌ جي ماڻهن جي نالي خط") is None


def test_a_person_from_one_place_found_in_another(place):
    assert place("سکر جي نوجوان جو لاش ڪراچي مان هٿ") == KARACHI


def test_what_follows_a_colon_may_be_a_report(place):
    body = "دادو ۾ پوليس ڪارروائي ڪئي."
    assert place("دادو ۾ ڇاپو: 27 ڄڻا گرفتار: ٿاڻي حوالي", body) == DADU
    assert place("دادو ۾ ڇاپو: پوليس بي قصور آهي: وڏو آفيسر", body) is None  # his words
    assert place("دادو ۾ ڇاپو: 27 ڄڻا گرفتار: ٿاڻي حوالي", "سکر ۾ پوليس ڪارروائي ڪئي.") is None


def test_a_name_without_in_counts_when_the_text_says_there(place):
    title = "سکر اسپتال ۾ مريض فوت، احتجاج"
    assert place(title, "سکر ۾ مريض جي وارثن احتجاج ڪيو.") == SUKKUR
    assert place(title, "دادو ۾ مريض جي وارثن احتجاج ڪيو.") is place(title) is None


def test_a_small_town_counts_with_its_own_dateline(place):
    title, body = "رستم ۾ فائرنگ، ٻه ڄڻا زخمي", "ٻن ڌرين ۾ جهيڙو ٿيو."
    assert place(title, body) is None  # also somebody's name
    assert place(title, "رستم (رپورٽر) " + body) == LARKANA
    assert place(title, "رستم خان (رپورٽر) " + body) is None


def test_a_match_is_where_the_town_s_own_reporter_says(place):
    title, body = "دادو ۾ ڪرڪيٽ ٽورنامينٽ جو فائنل", "دادو ۾ ٽورنامينٽ پورو ٿيو."
    assert place(title, "دادو (رپورٽر) " + body) == DADU
    assert place(title, body) is None
    assert place(title.replace("دادو", "ڪراچي"), "ڪراچي (رپورٽر) " + body.replace("دادو", "ڪراچي")) is None


def test_a_man_of_a_town_killed_in_a_province(place):
    title = "بلوچستان ۾ فائرنگ، دادو واسي نوجوان قتل"
    assert place(title) == place(title, "دادو ۾ نوجوان جي جنازي نماز ٿي.") == BALOCHISTAN


def test_a_town_named_beside_the_province_it_is_in(place):
    assert place("دادو جي واقعي خلاف سنڌ ۾ احتجاج") == SINDH
    assert place("دادو جي چونڊن بابت سنڌ ۾ راءِ") is None  # reports no occurrence


LONG = " هي خبر پرڏيهي ادارن ڏني آهي." * 10


@pytest.mark.parametrize("title, body, only", [
    ("دهلي ۾ ڌماڪو، ٻه ڄڻا فوت", "پوليس جاچ شروع ڪئي." + LONG, True),
    ("نئين فلم جو اعلان", "دهلي (ويب ڊيسڪ) اداڪار فلم ٺاهيندو." + LONG, True),
    ("نئون قانون منظور", "آمريڪي سينيٽ قانون منظور ڪيو." + LONG, True),
    ("نئون قانون منظور", "سينيٽ قانون منظور ڪيو." + LONG, False),  # where?
    ("دهلي ۾ ڌماڪو، ٻه ڄڻا فوت", "پوليس جاچ شروع ڪئي." + LONG + " پاڪستانين کي مدد ملي.", False),
    ("دهلي ۾ ڌماڪو، ٻه ڄڻا فوت", "پوليس جاچ شروع ڪئي." + LONG + " هڪ ڄڻو دادو جو هو.", False),
    ("ڀارتي فوج جي فائرنگ", "ڪشمير ۾ ٻه ڄڻا فوت ٿيا." + LONG, False),
    ("دهلي ۾ ڌماڪو، ٻه ڄڻا فوت", "پوليس جاچ شروع ڪئي.", False),  # too short to tell
    ("ننڊ بابت نئين تحقيق", "دهلي (ويب ڊيسڪ) ڊاڪٽرن تحقيق ڪئي." + LONG, False),  # concerns everybody
    ("دهلي ۾ دونهون … مري خان", "شهر ۾ دونهون آهي." + LONG, False),  # a signed column
    ("سکر ۾ آمريڪي شهري زخمي", "سکر ۾ ٽڪر ٿيو." + LONG, False),
])
def test_an_article_only_about_events_abroad(rules, title, body, only):
    assert rules["sd"].abroad("made_up", title, body) is only


def test_pashto_leaves_nothing_out_since_its_names_file_has_no_such_words(rules):
    assert not rules["ps"].abroad("made_up", "کابل کښې چاودنه، دوه کسان ژوبل", "پوليسو وئيلي چې پلټنې روانې دي. " * 10)


def test_spellings(place):
    for form in ("لاڙڪاڻي", "لاڙڪاڻی", "لاڙكاڻي", "لاڙڪاڻئ"):
        assert place(f"{form} ۾ فائرنگ، ٻه ڄڻا زخمي") == LARKANA, form
    assert place("خير پور ۾ فائرنگ، ٻه ڄڻا زخمي") is None  # too short to be read as one name
    assert place("بنوں کښې فائرنګ، دوه کسان ژوبل", lang="ps") is None


def test_an_article_without_a_sure_place_is_only_listed(place):
    units = {SINDH: {"level": 1, "parent": None}, "PAK.005.001": {"level": 2, "parent": SINDH}, DADU: {"level": 3, "parent": "PAK.005.001"}, **AROUND_LAHORE}
    shows = placement.allowed(units)
    surest = placement.languages("surest")
    assert set(placement.languages("all")) == {"en", "ur"} and set(surest) == {"sd", "ps"}
    for lang in surest:
        for area, shown in ((DADU, DADU), ("UNPLACED", None), ("OUTSIDE_PAKISTAN", "OUTSIDE_PAKISTAN")):
            found = evidence.read("made_up", lang, "", "", None, [[area, 1.0]], "crime")
            assert placement.shown_area(units, [[area, 1.0]], shows[lang], None, *found) == shown
    assert evidence.read("made_up", "ur", "", "", None, [[DADU, 1.0]], None)[0] is None


def test_only_the_looser_kinds_that_passed_their_reading_are_on():
    units = {SINDH: {"level": 1, "parent": None}, **AROUND_LAHORE}
    assert {lang: shows[SINDH].get("looser", []) for lang, shows in placement.allowed(units).items()} == {"en": [], "ur": [], "sd": ["area", "country"], "ps": ["area"]}


def test_a_looser_answer_is_shown_by_its_own_setting_and_never_counts_as_beyond_doubt():
    units = {SINDH: {"level": 1, "parent": None}, "PAK.005.001": {"level": 2, "parent": SINDH}, DADU: {"level": 3, "parent": "PAK.005.001"},
             DADU + ".001": {"level": 4, "parent": DADU}, **AROUND_LAHORE}
    display = {"sd": {"levels": dict.fromkeys("123", {**placement.NAMED, "looser": ["area", "country"]})}, "ur": placement.DISPLAY["ur"]}
    def shown(area, sure=placement.LOOSER, lang="sd", **off):
        found = evidence.read("made_up", lang, "", "", None, [[area, sure]], "crime")
        assert lang != "sd" or found[0] == (area if sure == 1 else None)
        return placement.shown_area(units, [[area, sure]], placement.allowed(units, display, **off)[lang], None, *found)
    assert [shown(area) for area in (DADU, SINDH, DADU + ".001", "PAKISTAN_WIDE", "OUTSIDE_PAKISTAN", "UNPLACED")] == [DADU, SINDH, DADU, "PAKISTAN_WIDE", None, None]
    assert [shown(area, looser_off=[["sd", "area"]]) for area in (DADU, "PAKISTAN_WIDE")] == [None, "PAKISTAN_WIDE"]
    assert [shown(area, looser_off=[["all", "country"]]) for area in (DADU, "PAKISTAN_WIDE")] == [DADU, None]
    assert shown(DADU, looser_off=[["ps", "area"]]) == DADU and shown(DADU, 1.0, looser_off=[["sd", "area"]]) == DADU
    assert shown(DADU, hidden=[["sd", 3, None]]) == "PAK.005.001" and shown("PAKISTAN_WIDE", hidden=[["sd", 1, None]]) is None
    assert shown(DADU, lang="ur") == "UNPLACED"  # only where the setting has it
    for on in ([], ["area"], ["country"]):
        display["sd"]["levels"] = dict.fromkeys("123", {**placement.NAMED, "looser": on})
        assert [bool(shown(area)) for area in (DADU, "PAKISTAN_WIDE")] == [what in on for what in ("area", "country")]
        assert shown(DADU, 1.0) == DADU


def test_the_languages_share_one_event_type_model(monkeypatch):
    loaded = []
    monkeypatch.setattr(run, "TextModel", lambda *files, reads, run: loaded.append((files, reads)) or object())
    monkeypatch.setattr(run.names, "Names", lambda file, areas: None)
    monkeypatch.setattr(run.looser, "Looser", lambda names: None)
    monkeypatch.setattr(run, "on_map", lambda: {"areas": []})
    run.text_model.cache_clear()
    try:
        assert run.NamesExtractor(run.FILES["sd"]).text is run.NamesExtractor(run.FILES["ps"]).text and len(loaded) == 1
        assert {k: run.FILES["ur"][k] for k in run.TEXT_V4} == run.TEXT_V4 == {k: run.FILES["sd"][k] for k in run.TEXT_V4}
        assert {k: run.FILES["en"][k] for k in run.TEXT_V3} == run.TEXT_V3
    finally:
        run.text_model.cache_clear()


def test_english_and_urdu_load_the_place_model_once_though_their_text_models_differ(monkeypatch, tmp_path):
    (tmp_path / "empty.json").write_text("{}")
    loaded = []
    monkeypatch.setattr(run, "path", lambda name: str(tmp_path / "empty.json"))
    monkeypatch.setattr(run, "Gazetteer", lambda file, cfg: object())
    monkeypatch.setattr(run, "MainPlaceModel", lambda *files, run: loaded.append(files) or object())
    monkeypatch.setattr(run, "TextModel", lambda *files, reads, run: object())
    run.places.cache_clear(), run.text_model.cache_clear()
    try:
        english, urdu = (run.Extractor(run.FILES[lang]) for lang in ("en", "ur"))
        assert english.place is urdu.place and english.gaz is urdu.gaz and len(loaded) == 1
        assert english.text is not urdu.text
    finally:
        run.places.cache_clear(), run.text_model.cache_clear()


def test_a_run_of_names_says_so_and_the_others_stay_as_they_were(monkeypatch):
    monkeypatch.setattr(run, "sha256", lambda p: "0" * 64)
    made = run.configs()
    assert set(made["en"][1]) == {"pipeline", "areas", "events_rule", *run.PLACES, *run.TEXT_V3}
    assert set(made["ur"][1]) == {*made["en"][1], "text_reads"} and made["ur"][0] != made["en"][0]
    assert set(made["sd"][1]) == {"pipeline", "areas", *run.TEXT_V4, "text_reads", "names", "names_rule", "looser_rule"}
