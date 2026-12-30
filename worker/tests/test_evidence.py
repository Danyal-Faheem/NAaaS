"""What the text of an English or Urdu Article proves: a tehsil, else its district; and which reports stay at their district, also
in Sindhi and Pashto. All sentences are made up."""
import json

import pytest

from naaas import evidence, placement
from naaas.resolve import Gazetteer
from naaas.tehsils import LANGUAGES, Article
from naaas.textnorm import fold_phrase

KOHAT, HANGU, CHINIOT, FAISALABAD = "PAK.003.004.003", "PAK.003.004.001", "PAK.004.003.001", "PAK.004.003.002"
CHAKWAL, DERA_GHAZI_KHAN, PESHAWAR = "PAK.004.007.002", "PAK.004.002.001", "PAK.003.007.005"
KOHAT_TEHSIL, LACHI, HASSAN_KHEL, THALL = KOHAT + ".001", KOHAT + ".002", KOHAT + ".005", HANGU + ".002"
BHAWANA, CITY, TALAGANG, TAUNSA = CHINIOT + ".001", FAISALABAD + ".002", CHAKWAL + ".004", DERA_GHAZI_KHAN + ".004"
UNITS = {"PAK.002": "Islamabad", "PAK.003": "Khyber Pakhtunkhwa", "PAK.003.004": "Kohat", KOHAT: "Kohat", KOHAT_TEHSIL: "Kohat", LACHI: "Lachi",
         HASSAN_KHEL: "Hassan Khel", HANGU: "Hangu", THALL: "Thall", "PAK.003.007": "Peshawar", PESHAWAR: "Peshawar",
         "PAK.004": "Punjab", "PAK.004.003": "Faisalabad", CHINIOT: "Chiniot", BHAWANA: "Bhawana", FAISALABAD: "Faisalabad",
         CITY: "Faisalabad City", "PAK.004.007": "Rawalpindi", CHAKWAL: "Chakwal", TALAGANG: "Talagang",
         "PAK.004.002": "Dera Ghazi Khan", DERA_GHAZI_KHAN: "Dera Ghazi Khan", TAUNSA: "Taunsa"}
URDU = {LACHI: "لاچی", HASSAN_KHEL: "حسن خیل", HANGU: "ہنگو", THALL: "ٹل", CHINIOT: "چنیوٹ", BHAWANA: "بھوانہ", TALAGANG: "تلہ گنگ",
        TAUNSA: "تونسہ", CHAKWAL: "چکوال", CITY: "فیصل آباد سٹی", **dict.fromkeys(("PAK.003.004", KOHAT, KOHAT_TEHSIL), "کوہاٹ"),
        **dict.fromkeys(("PAK.003.007", PESHAWAR), "پشاور"), **dict.fromkeys(("PAK.004.003", FAISALABAD), "فیصل آباد")}
PLACES = [("Kohat district", KOHAT, "admin"), ("ضلع کوہاٹ", KOHAT, "admin"), ("Kohat tehsil", KOHAT_TEHSIL, "admin"),
          ("تحصیل کوہاٹ", KOHAT_TEHSIL, "admin"), ("D G Khan", DERA_GHAZI_KHAN, "admin"), ("Usterzai", KOHAT_TEHSIL, "pk_town"),
          ("استرزئی", KOHAT_TEHSIL, "pk_town"), ("Dubai", "OUTSIDE:DUBAI", "foreign"), ("Baloch", BHAWANA, "pk_village"),
          ("Togh", KOHAT_TEHSIL, "pk_village"),
          ("Talagang", CHAKWAL, "admin"), ("تلہ گنگ", CHAKWAL, "admin")]  # it still has the new district under the old one
# What a tehsil's own name needs beside it, and what shares it.
NEEDS = {LACHI: ("district", "village"), HASSAN_KHEL: ("district", "village"), THALL: ("district", "town"), BHAWANA: ("no other district", ""),
         KOHAT_TEHSIL: ("tehsil", "town"), CITY: ("tehsil", "town"), TALAGANG: ("district", "town", "same"), TAUNSA: ("tehsil", "village", "larger")}
OTHER_NAMES = [("Nawan Shehr", LACHI, {}), ("Nawan Shehr", BHAWANA, {}), ("نواں شہر", LACHI, {}), ("نواں شہر", BHAWANA, {}),
               ("Shahpur", LACHI, {}), ("Shahpur", HASSAN_KHEL, {}), ("شاہ پور", LACHI, {}), ("شاہ پور", HASSAN_KHEL, {}),
               ("Kohaat", KOHAT_TEHSIL, {"needs": "tehsil"}), ("کوہات", KOHAT_TEHSIL, {"needs": "tehsil"}),
               ("Jati", LACHI, {"unsure": True, "word": True}), ("جاتی", LACHI, {"unsure": True, "word": True}),
               ("Khar", BHAWANA, {"shared": "town", "unsure": True, "word": True}), ("حویلی", BHAWANA, {"needs": "tehsil", "word": True}),
               *((name, area, {"needs": "", "shared": "", "unconfirmed": True}) for name, area in (
                   ("Lachee", LACHI), ("لاچھی", LACHI), ("Bhawna", BHAWANA), ("بھوانا", BHAWANA)))]


@pytest.fixture(autouse=True)
def checks(tmp_path, monkeypatch):
    units = {area: {"level": area.count("."), "name_en": name, "parent": area.rpartition(".")[0] if "." in area[4:] else None}
             for area, name in UNITS.items()}
    places, names = {}, {"en": {}, "ur": {}}
    for name, area, kind in [*((name, area, "admin") for some in (UNITS, URDU) for area, name in some.items()), *PLACES]:
        entry = places.setdefault(fold_phrase(name), {"ambiguous": False, "candidates": []})
        entry["candidates"].append({"id": area, "kind": kind, "level": units[area]["level"] if area in units else 0})
    for area, (needs, shared, *became) in NEEDS.items():
        for lang, some in (("en", UNITS), ("ur", URDU)):
            names[lang][fold_phrase(some[area])] = [{"tehsil": area, "needs": needs, "shared": shared, **{"became": b for b in became}}]
    for name, area, more in OTHER_NAMES:
        names["en" if name.isascii() else "ur"].setdefault(fold_phrase(name), []).append(
            {"tehsil": area, "needs": "district", "shared": "village", **more})
    (tmp_path / "places.json").write_text(json.dumps({"keys": places, "units": units, "pending": {}, "special_ids": {}}))
    (tmp_path / "names.json").write_text(json.dumps({
        "names": names, "districts": {"kohaat": KOHAT, fold_phrase("کوہات"): KOHAT}, "moved_to": {HASSAN_KHEL: PESHAWAR}}))
    cfg = {"resolution": {"place_cue_words": ["district", "tehsil", "village", "ضلع", "تحصیل"], "qualifier_foreign_words": [], "org_suffix_words": ["road", "روڈ", "مین روڈ", "چوک"]}}
    monkeypatch.setattr(evidence, "checks", {})
    evidence.load(Gazetteer(tmp_path / "places.json", cfg), cfg, tmp_path / "names.json")


def tehsil(lang, body, title="", dateline=""):
    """The tehsil that the text proves, or None."""
    return evidence.checks["tehsil"].proven(lang, title, body, dateline)


def read(lang, body, area, title="", dateline=None):
    """What is stored for an Article that the model places in the area."""
    return evidence.read("made_up", lang, title, body, dateline, [["UNPLACED", 0.1], [area, 0.9]], None)


@pytest.mark.parametrize("lang, body", [
    ("en", "Two shops burnt down in Lachi on Monday."),
    ("en", "Two shops burnt down in the town of Lachi."),
    ("en", "Two shops burnt down in Lachi Kohat."),
    ("en", "A search went on in the Lachi area until Monday."),
    ("en", "Yesterday Lachi's only library opened again."),
    ("en", "A training centre opened in Lachi on Monday."),
    ("en", "Police said two shops burnt down in Lachi."),
    ("en", "According to hospital officials, two shops burnt down in Lachi."),
    ("ur", "لاچی میں دو دکانیں جل گئیں۔"),
    ("ur", "لاچی کے نواحی علاقے میں دو دکانیں جل گئیں۔"),
    ("ur", "لاچی میں پیر کو ٹریننگ سینٹر کھل گیا۔"),
    ("ur", "پولیس کے مطابق لاچی میں دو دکانیں جل گئیں۔"),
    ("ur", "کوہاٹ کی تحصیل لاچی میں دو دکانیں جل گئیں۔"),
])
def test_a_name_that_stands_for_a_place_proves_its_tehsil(lang, body):
    assert tehsil(lang, body) == LACHI


@pytest.mark.parametrize("lang, body", [
    ("en", "Two shops burnt down on Lachi Road."),
    ("en", "Doctors in Lachi hospital will work longer hours."),
    ("en", "A bus overturned on the motorway near Lachi."),
    ("en", "Two trains stood still near Lachi."),
    ("en", "The driver, a resident of Lachi, lost his licence."),
    ("en", "Rain fell in Lachi and Thall on Monday."),
    ("en", "Buses from Lachi to Thall will be cheaper."),
    ("en", "Two shops burnt down in the Lachi area of Hangu."),
    ("en", "Two shops burnt down in Lachi Bazaar."),
    ("en", "Two shops burnt down in New Lachi."),
    ("en", "Two shops burnt down in Lachi-Thall."),
    ("en", "Two shops burnt down in Lachi Khurd."),
    ("en", "A search went on in the Ganga Lachi area."),
    ("en", "Two shops burnt down in Lachi district."),
    ("en", "Rain fell in various areas. In Lachi it was heavy."),
    ("en", "The Lachi bowler took four wickets."),
    ("en", "LACHI: Two shops burnt down on Monday."),
    ("en", "The talks went on in lachi-matic silence."),
    ("en", "Rain fell in Lachi, Kohat and Kohat division."),
    ("en", "Rain fell in Lachi, Kohat, Usterzai."),
    ("ur", "لاچی مین روڈ پر دو دکانیں جل گئیں۔"),
    ("ur", "لاچی چوک میں دو دکانیں جل گئیں۔"),
    ("ur", "لاچی، کوہاٹ اور استرزئی میں بارش ہوئی۔"),
    ("ur", "موٹروے پر لاچی کے قریب بس الٹ گئی۔"),
    ("ur", "لاچی کے قریب دو ٹرینیں رک گئیں۔"),
    ("ur", "زخمی ڈرائیور لاچی کا رہائشی ہے۔"),
    ("ur", "لاچی سے تعلق رکھنے والے ڈرائیور کا لائسنس منسوخ ہوگیا۔"),
    ("ur", "ڈرائیور سکنہ چک نمبر 12 جنوبی تحصیل لاچی کا لائسنس منسوخ ہوگیا۔"),
    ("ur", "لاچی سے ٹل تک بسیں سستی ہوں گی۔"),
    ("ur", "ہنگو کے علاقے لاچی میں دو دکانیں جل گئیں۔"),
    ("ur", "لاچی بازار میں دو دکانیں جل گئیں۔"),
    ("ur", "نیو لاچی میں دو دکانیں جل گئیں۔"),
    ("ur", "ضلع لاچی میں دو دکانیں جل گئیں۔"),
    ("ur", "مختلف علاقوں میں بارش ہوئی۔ لاچی میں بارش تیز تھی۔"),
    ("ur", "لاچی کی ٹیم نے چار وکٹیں لیں۔"),
    ("ur", "لاچی: دو دکانیں جل گئیں۔"),
])
def test_a_name_that_does_not_say_where_it_happened_proves_nothing(lang, body):
    assert tehsil(lang, body) is None


@pytest.mark.parametrize("lang, seat", [
    ("en", "The injured were taken to a hospital in Lachi."),
    ("en", "Two men were shifted after the crash on the ring road on Monday to Lachi."),
    ("en", "Both were produced before a court in Lachi."),
    ("en", "He has been in the jail at Lachi since May."),
    ("en", "Police in Lachi held two men."),
    ("en", "Two men were held by the police of Lachi."), ("en", "The Lachi police said two more men had fled."),
    ("en", "The assistant commissioner in Lachi opened a road."),
    ("en", "The Lachi tehsil office will open on Monday."),
    ("ur", "زخمیوں کو لاچی کے ہسپتال لے جایا گیا۔"),
    ("ur", "حادثے کے بعد دونوں افراد کو لاچی منتقل کر دیا گیا۔"),
    ("ur", "دونوں کو لاچی میں عدالت کے سامنے پیش کیا گیا۔"),
    ("ur", "وہ مئی سے لاچی میں جیل کاٹ رہا ہے۔"),
    ("ur", "تھانہ لاچی کی حدود میں دو دکانیں جل گئیں۔"),
    ("ur", "لاچی پولیس نے دو افراد کو پکڑ لیا۔"), ("ur", "لاچی پولیس کے مطابق دو افراد فرار ہو گئے۔"),
    ("ur", "اسسٹنٹ کمشنر لاچی نے سڑک کا افتتاح کیا۔"),
    ("ur", "تحصیل لاچی کا نیا دفتر پیر کو کھلے گا۔"),
])
def test_the_seat_of_something_needs_another_use_of_the_name(lang, seat):
    assert tehsil(lang, seat) is tehsil(lang, "", title=seat.strip(".۔")) is None
    another = {"en": " Two shops had burnt down in Lachi.", "ur": " لاچی میں دو دکانیں جل گئی تھیں۔"}[lang]
    assert tehsil(lang, seat + another) == LACHI


@pytest.mark.parametrize("lang, title, proven", [
    ("en", "Lachi fire injures two", True), ("en", "TWO HURT IN LACHI PLAZA", True), ("en", "Fire on Lachi Road", False),
    ("en", "Rain in Lachi, Thall", False), ("ur", "لاچی، بس الٹنے سے دو زخمی", True), ("ur", "لاچی روڈ پر آگ", False),
    ("ur", "لاچی اور ٹل میں بارش", False),
])
def test_a_name_in_the_headline_needs_no_word_for_a_place(lang, title, proven):
    assert tehsil(lang, "", title) == (LACHI if proven else None)


def test_an_address_of_three_names_is_no_list():
    for lang, body in (("en", "Rain fell in Lachi, Kohat, Khyber Pakhtunkhwa."), ("en", "Khyber Pakhtunkhwa, Kohat, Lachi: rain fell."),
                       ("en", "rain fell in lachi, kohat")):  # nor do small letters matter where there is no capital
        assert tehsil(lang, "", body) == LACHI


def test_a_link_to_another_story_proves_and_holds_nothing():
    links = "\nAlso Read: Rain in Lachi, Kohat\nRead More: Woman raped in Kohat"
    assert read("en", f"Rain fell.{links}\nMore is due.", LACHI) == (None, False)
    assert read("en", f"Rain fell in Lachi, Kohat.{links}\nMore is due.", LACHI) == (LACHI, False)


def test_a_name_that_no_source_confirms_proves_nothing_but_still_speaks_against_others():
    for lang, unconfirmed, confirmed, elsewhere, seat, far in (
            ("en", "Rain fell in Lachee.", " It also rained in Lachi.", " It was dry in Bhawna.", " Police in Bhawna sent help.", FAR),
            ("ur", "لاچھی میں بارش ہوئی۔", " لاچی میں بھی بارش ہوئی۔", " بھوانا میں بارش نہیں ہوئی۔", " بھوانا پولیس نے مدد کی۔", FAR_UR)):
        assert tehsil(lang, unconfirmed) is tehsil(lang, "", title=unconfirmed.strip(".۔")) is None
        assert tehsil(lang, unconfirmed + confirmed) == tehsil(lang, confirmed) == LACHI
        assert tehsil(lang, confirmed + elsewhere) is tehsil(lang, f"{confirmed}\n{far}\n{elsewhere}") is tehsil(lang, confirmed + seat) is None
    # A confirmed name that is only a seat doesn't help it.
    assert tehsil("en", "Rain fell in Lachee. Police in Lachi sent help.") is tehsil("ur", "لاچھی میں بارش ہوئی۔ لاچی پولیس نے مدد کی۔") is None
    assert read("en", "Rain fell in Lachee, Kohat.", LACHI) == (KOHAT, False)


def test_a_name_that_the_district_has_too_means_the_district():
    for lang, *bare, with_word in (("en", "Rain fell in Kohat.", "Rain fell in Kohat district.", "Rain fell in Kohat tehsil."),
                                   ("ur", "کوہاٹ میں بارش ہوئی۔", "ضلع کوہاٹ میں بارش ہوئی۔", "تحصیل کوہاٹ میں بارش ہوئی۔")):
        assert [tehsil(lang, body) for body in bare] == [None] * 2
        assert tehsil(lang, with_word) == KOHAT_TEHSIL


def test_a_name_that_another_town_has_too_needs_its_district_and_no_other():
    for lang, alone, with_district, another in (
            ("en", "Rain fell in Thall.", "Rain fell in Thall, Hangu.", " It was dry in Chiniot."),
            ("ur", "ٹل میں بارش ہوئی۔", "ہنگو کے علاقے ٹل میں بارش ہوئی۔", " چنیوٹ میں بارش نہیں ہوئی۔")):
        assert tehsil(lang, alone) is tehsil(lang, with_district + another) is None
        assert tehsil(lang, with_district) == THALL


def test_a_name_that_two_tehsils_have_needs_the_district_of_one():
    for lang, body, first, second in (("en", "Rain fell in Nawan Shehr.", " The Kohat office was flooded.", " The Chiniot office was flooded."),
                                      ("ur", "نواں شہر میں بارش ہوئی۔", " کوہاٹ میں دفتر بند رہے۔", " چنیوٹ میں دفتر بند رہے۔")):
        assert tehsil(lang, body) is tehsil(lang, body + first + second) is None
        assert tehsil(lang, body + first) == LACHI and tehsil(lang, body + second) == BHAWANA
    # In one district, naming it doesn't help.
    assert tehsil("en", "Rain fell in Shahpur, Kohat.") is tehsil("ur", "کوہاٹ کے علاقے شاہ پور میں بارش ہوئی۔") is None


def test_a_name_that_is_also_a_word_needs_its_district_or_a_word_for_a_place():
    for lang, alone, *enough in (
            ("en", "Rain fell in Jati.", "Rain fell in the Jati area.", "Rain fell in Jati, Kohat.", "Rain fell in Jati, Kohaat.",
             "Rain fell in Jati tehsil."),
            ("ur", "جاتی میں بارش ہوئی۔", "جاتی کے علاقے میں بارش ہوئی۔", "جاتی میں بارش ہوئی۔ کوہاٹ میں ٹھنڈ ہے۔",
             "جاتی میں بارش ہوئی۔ کوہات میں ٹھنڈ ہے۔", "تحصیل جاتی میں بارش ہوئی۔")):
        assert tehsil(lang, alone) is None
        assert [tehsil(lang, body) for body in enough] == [LACHI] * 4


def test_a_dateline_can_say_which_district_is_meant_but_never_counts_against_a_tehsil():
    for lang, body, own, other in (("en", "Rain fell in Thall.", "HANGU", "CHINIOT"), ("ur", "ٹل میں بارش ہوئی۔", "ہنگو", "چنیوٹ")):
        assert tehsil(lang, body, dateline=own) == THALL
        assert tehsil(lang, body, dateline=other) is None
    assert tehsil("en", "Rain fell in Bhawana.", dateline="KOHAT") == BHAWANA
    # Whether it stands apart or in the text, where it is cut off before the models read it.
    assert read("en", "Rain fell in Thall.", THALL, dateline="HANGU")[0] == read("en", "HANGU: Rain fell in Thall.", THALL)[0] == THALL


def test_a_name_is_not_read_across_a_mark():
    names = lambda text: [name for *_, name in evidence.checks["tehsil"].scan(text)[-1]]
    assert names("Faisalabad City") == ["faisalabad city"] and names("فیصل آباد سٹی") == [fold_phrase("فیصل آباد سٹی")]
    assert names("Faisalabad (City Reporter)") == ["faisalabad"] and names("فیصل آباد (سٹی رپورٹر)") == [fold_phrase("فیصل آباد")]
    assert names("D. G. Khan") == names("D.G. Khan") == ["d g khan"]


FAR = "The committee will meet again next week to discuss the budget. " * 8  # 504 characters
FAR_UR = "کمیٹی اگلے ہفتے بجٹ پر دوبارہ بات کرے گی۔ " * 12  # 516


def test_the_opening_names_one_tehsil():
    assert tehsil("en", "Rain fell in Lachi, Kohat. It was dry in Bhawana, Chiniot.") is None
    assert tehsil("en", "Rain fell in Lachi, Kohat. Police in Bhawana sent help.") is None  # here a seat counts as well, unlike further down
    assert tehsil("en", f"{FAR} Rain fell in Lachi, Kohat.") == LACHI  # within a long first paragraph
    assert tehsil("en", f"{FAR}\nRain fell in Lachi, Kohat.") is tehsil("ur", f"{FAR_UR}\nلاچی میں بارش ہوئی۔") is None


@pytest.mark.parametrize("lang, end", [
    ("en", "It was dry in Bhawana."), ("en", "The roads from Hangu are closed."), ("en", "Chiniot saw no rain."),
    ("en", "It was dry in Usterzai."), ("en", "Rain also fell in Kohat tehsil."),
    ("en", "It was dry in Islamabad."), ("en", "Rain also fell in Talagang district."),
    ("en", "The team was driven home late on Monday night after it had rained in Bhawana."),
    ("ur", "بھوانہ میں بارش نہیں ہوئی۔"), ("ur", "ہنگو سے راستے بند ہیں۔"), ("ur", "استرزئی میں بارش نہیں ہوئی۔"),
    ("ur", "تحصیل حویلی میں بارش نہیں ہوئی۔"),
])
def test_a_place_elsewhere_counts_against_the_tehsil_wherever_it_stands(lang, end):
    start, far = {"en": ("Rain fell in Lachi.", FAR), "ur": ("لاچی میں بارش ہوئی۔", FAR_UR)}[lang]
    assert tehsil(lang, f"{start}\n{far}") == LACHI
    assert tehsil(lang, f"{start}\n{far}\n{end}") is tehsil(lang, start, title=end.strip(".۔")) is None


@pytest.mark.parametrize("lang, end", [
    ("en", "The driver, a resident of Chiniot, was unhurt."),
    ("en", "The injured were shifted to Hangu."), ("en", "Police in Hangu sent help."),
    ("en", "HANGU: It will rain again."),
    ("en", "Hangu Road was flooded."), ("en", "The Hangu Qalandars won."),
    ("en", "It was dry in Punjab."), ("en", "Islamabad promised help."), ("en", "It will rain again in Kohat."), ("en", "Fans watched from Dubai."),
    ("en", "The songs of Baloch women were heard."), ("en", "Mr Khar was there."),
    ("ur", "ڈرائیور چنیوٹ کا رہائشی ہے۔"), ("ur", "زخمیوں کو ہنگو منتقل کر دیا گیا۔"), ("ur", "ہنگو پولیس نے مدد بھیجی۔"),
    ("ur", "ہنگو: مزید بارش ہوگی۔"), ("ur", "ہنگو روڈ پر پانی کھڑا رہا۔"), ("ur", "کوہاٹ میں مزید بارش ہوگی۔"), ("ur", "وہ ایک پرانی حویلی میں رہتے ہیں۔"),
])
def test_a_name_that_only_looks_like_a_second_place_does_not(lang, end):
    start, far = {"en": ("Rain fell in Lachi.", FAR), "ur": ("لاچی میں بارش ہوئی۔", FAR_UR)}[lang]
    assert tehsil(lang, f"{start}\n{far}\n{end}") == LACHI


def test_a_village_counts_where_the_app_reads_one_and_no_place_of_the_tehsil_stands_beside_it():
    """Many villages share a name, so the Togh near Lachi may be another than the one we know."""
    assert tehsil("en", "Rain fell in Lachi. It was dry in the village of Togh.") is None
    assert tehsil("en", "Rain fell in the village of Togh near Lachi.") == LACHI


def test_a_tehsil_that_has_become_a_district():
    # Talagang is a district of the same ground, so its name can't mislead, with either word beside it.
    for lang, body in (("en", "Rain fell in Talagang district."), ("ur", "ضلع تلہ گنگ میں بارش ہوئی۔"), ("en", "Rain fell in Talagang, Chakwal.")):
        assert tehsil(lang, body) == TALAGANG
    assert tehsil("en", "Rain fell in Talagang.") is None  # a town elsewhere has the name as well
    # The new district of Taunsa is larger than the tehsil.
    for lang, *larger, itself in (("en", "Rain fell in Taunsa.", "Rain fell in Taunsa district.", "Rain fell in Taunsa tehsil."),
                                  ("ur", "تونسہ میں بارش ہوئی۔", "ضلع تونسہ میں بارش ہوئی۔", "تحصیل تونسہ میں بارش ہوئی۔")):
        assert [tehsil(lang, body) for body in larger] == [None] * 2
        assert tehsil(lang, itself) == TAUNSA
    assert evidence.checks["tehsil"].larger("talagang") == set()  # no longer a name of Chakwal


def test_a_tehsil_that_was_moved_belongs_to_its_new_district_too():
    for lang, body in (("en", "Rain fell in Hassan Khel, Peshawar."), ("ur", "پشاور کے علاقے حسن خیل میں بارش ہوئی۔"), ("en", "Rain fell in Hassan Khel, Kohat.")):
        assert tehsil(lang, body) == HASSAN_KHEL


def test_a_tehsil_outside_the_district_that_the_model_chose_proves_nothing():
    assert read("en", "Two shops burnt down in Lachi, Kohat.", KOHAT) == (LACHI, False)
    assert read("en", "Two shops burnt down in Lachi, Kohat.", HANGU) == (None, False)


@pytest.mark.parametrize("lang, body, proven", [
    ("en", "Rain fell in Hangu.", True),
    ("en", "Rain fell in Kohat city.", True),  # its tehsil and its division have the name too, but no other district
    ("en", "Rain fell in Hangu. Fans watched from Dubai.", True),
    ("en", "Rain fell near Hangu. The roads to Chiniot are closed.", False),
    ("en", "Rain fell near Hangu and Bhawana.", False),  # Bhawana is in Chiniot
    ("en", "Rain fell on Monday.", False),
    ("ur", "ہنگو میں بارش ہوئی۔", True),
    ("ur", "ہنگو اور چنیوٹ میں بارش ہوئی۔", False),
])
def test_without_a_tehsil_the_text_must_name_the_district_and_no_other(lang, body, proven):
    area = KOHAT if "Kohat" in body else HANGU
    assert read(lang, body, area) == (area if proven else None, False)


def test_only_the_headline_and_the_first_characters_decide_about_the_district():
    far = "The committee will meet again next week to discuss the budget. " * 6
    assert read("en", f"Rain fell in Hangu. {far} It was dry in Chiniot.", HANGU)[0] == HANGU
    assert read("en", f"{far} Rain fell in Hangu.", HANGU)[0] is None
    assert read("en", far, HANGU, title="Rain in Hangu")[0] == HANGU


def test_a_district_that_shares_its_name_with_another_needs_the_word_or_a_place_of_its_own():
    gaz, cfg = evidence.checks["tehsil"].gaz, evidence.checks["tehsil"].cfg
    gaz.units[LACHI]["name_en"] = "Hangu City"  # a tehsil elsewhere with the district's name
    for name in ("hangu", fold_phrase("ہنگو")):
        gaz.keys[name]["candidates"].append({"id": LACHI, "kind": "admin", "level": 4})
    named = evidence.Districts(gaz, cfg).named
    assert not named("", "Rain fell in Hangu.", HANGU) and not named("", "ہنگو میں بارش ہوئی۔", HANGU)
    assert named("", "Rain fell in Hangu district.", HANGU) and named("", "ضلع ہنگو میں بارش ہوئی۔", HANGU)
    assert named("", "Rain fell in Thall, Hangu.", HANGU) and named("", "ہنگو کے علاقے ٹل میں بارش ہوئی۔", HANGU)


def test_an_empty_text_an_area_larger_than_a_district_and_other_languages_prove_nothing():
    for body in ("", "\n", "…", "؟!"):
        assert read("en", body, LACHI) == read("ur", body, LACHI) == (None, False)
    for area in ("PAK.003", "OUTSIDE_PAKISTAN"):
        assert read("en", "Rain fell in Hangu.", area) == (None, False)
    assert read("de", "Rain fell in Lachi, Kohat.", LACHI) == (None, None)
    assert evidence.version("de") == "0" != evidence.version("en")


def test_the_model_must_choose_the_tehsil_that_the_text_proves():
    units = {area: {"level": area.count("."), "parent": area.rpartition(".")[0] if "." in area[4:] else None} for area in UNITS}
    units[KOHAT_TEHSIL]["counted"] = False  # named like its district
    larger = {n: {"which": "all", "cutoff": 0.8, "tested": True} for n in "123"}
    shows = placement.allowed(units, {"en": {"levels": {**larger, "4": {"which": "surest", "cutoff": 0.8, "tested": False}}}})["en"]

    def shown(body, area, sure):
        options = [[area, sure], [KOHAT, 1 - sure]]
        return placement.shown_area(units, options, shows, "made_up", *evidence.read("made_up", "en", "", body, None, options, None))

    assert shown("Rain fell in Lachi.", LACHI, 0.85) == LACHI
    assert shown("Rain fell in Lachi, Kohat.", LACHI, 0.75) == KOHAT  # nothing in a text makes up for an unsure model
    assert shown("Rain fell in Lachi, Kohat.", HASSAN_KHEL, 0.9) == KOHAT
    assert shown("Rain fell in Kohat tehsil.", KOHAT_TEHSIL, 0.9) == KOHAT  # proven and stored, but the areas file has the last word


def doubts(lang, body, title=""):
    return Article(evidence.checks["tehsil"], LANGUAGES[lang], title, body, "").doubts()


@pytest.mark.parametrize("lang, body, why", [
    ("en", "Two shops burnt down in Lachi.", ""),
    ("en", "A gang was arrested in Lachi by Lachi police.", "office"),
    ("en", "The Assistant Commissioner in Lachi opened a park.", "office"),
    ("en", "The injured were shifted to a hospital in Lachi.", "taken"),
    ("en", "The injured were shifted to a hospital in Lachi by Lachi police.", "office"),
    ("en", "Two shops burnt down in Lachi. A fair opened in Hangu.", "place"),
    ("en", "The police in Lachi held a man. The police in Hangu held another.", "office place"),  # two offices, and either may be the place
    ("en", "Two shops burnt down in Lachi. The police in Hangu held a man.", ""),
    ("en", "The police in Lachi held a man. He was shifted to a hospital in Hangu.", "office"),
    ("en", "The injured were shifted to a hospital in Lachi. A fair opened in Hangu.", "taken place"),
    ("ur", "لاچی میں دو دکانیں جل گئیں۔", ""),
    ("ur", "تھانہ لاچی پولیس نے ملزم کو گرفتار کر لیا۔", "office"),
    ("ur", "زخمیوں کو لاچی میں ہسپتال منتقل کر دیا گیا۔", "taken"),
    ("ur", "لاچی میں دو دکانیں جل گئیں۔ ہنگو میں میلہ شروع ہو گیا۔", "place"),
])
def test_the_rule_says_what_is_in_the_way_of_a_tehsil(lang, body, why):
    why = set(why.split())
    assert doubts(lang, body) == (LACHI, why)
    rule = evidence.checks["tehsil"]
    assert rule.proven(lang, "", body) == rule.proven(lang, "", body, sure=LACHI) == (None if why else LACHI)
    assert rule.proven(lang, "", body, sure=LACHI, enough=why) == LACHI
    for one in why:  # every doubt has to be allowed
        assert rule.proven(lang, "", body, sure=LACHI, enough=why - {one}) is None
    if why:
        assert rule.proven(lang, "", body, enough=why) is rule.proven(lang, "", body, sure=THALL, enough=why) is None


@pytest.mark.parametrize("body", ["He is a resident of Lachi.", "Two shops burnt down on Lachi Road.", "Two shops burnt down in Lachee, Kohat.",
                                  "Rain fell in Lachi, Thall and Bhawana.", "Rain fell across the province, also in Lachi."])
def test_no_certainty_of_the_model_makes_up_for_a_name_that_is_no_place_or_has_no_source(body):
    assert evidence.checks["tehsil"].proven("en", "", body, sure=LACHI, enough=("place", "office", "taken")) is None


def test_less_proof_is_enough_only_where_the_model_is_sure_and_the_language_allows_it(monkeypatch):
    def named(sure, lang="en", body="The police in Lachi held a man."):
        return evidence.read("made_up", lang, "", body, None, [[LACHI, sure], [KOHAT, 1 - sure]], None)[0]

    monkeypatch.setattr(evidence, "ENOUGH", {"en": ("office",), "ur": ()})
    assert named(0.8) == LACHI and named(0.79) != LACHI
    assert named(0.9, "ur", "تھانہ لاچی پولیس نے ملزم کو گرفتار کر لیا۔") != LACHI
    assert named(0.9, body="The injured were shifted to a hospital in Lachi.") != LACHI


def test_tehsils_are_on_as_they_were_read():
    """The groups that passed the blind reading, and the version of the check that they were read with."""
    assert evidence.ENOUGH == {"en": ("office", "place"), "ur": ("office", "taken", "place")} and evidence.SURE == 0.8
    assert evidence.PROOF == {"en": "5", "ur": "5"} and evidence.KEPT == {"4"}
    for lang in ("en", "ur"):
        level = placement.DISPLAY[lang]["levels"]["4"]
        assert level["which"] == "surest" and level["cutoff"] == 0.05 and level["for"][1] == evidence.PROOF[lang]


HELD = {"en": """
        Woman raped in Lachi | Police bust a sex racket | Two arrested for blasphemy | Farmer commits suicide | Couple shot in the name of honour
        Police recover nude pictures from a tailor | A trader was found tied up and naked | He made a private video of the guest
        Gang blackmailed a doctor with edited photos | Edited photos were used to blackmail a doctor
        Two die in honour-related violence | Killed over family honour | Shot on the pretext of honour | Karo-kari claims a life | He was declared kari
        A court marriage angered both families | They had married against the wishes of the elders | The two had eloped | Illicit relations suspected
        Mother of three shot dead in Hangu | Man kills father over land | Tailor shot dead by his brother | Youth tortured at the hands of his in-laws
        Sons kill elderly uncle | He murdered his two young sons | Domestic feud turns deadly
        Forcibly converted to another faith | Mob tried to burn him after lynching a neighbour
        A 7-year-old girl was found | A two-and-a-half-year-old boy is ill | 15-year-old Bilal wins | Hamid, aged 12, is missing | Teenager drowns in canal
        Toddler falls from roof | Children kidnapped from a park | Two missing boys traced | Child dies under a wall | He sold his daughter | Minor maid recovered
        He took his own life | Body found hanging from a tree | She consumed poisonous pills | Labourer sets himself on fire | A man shot himself
        A mentally ill man wandered off | Transgender community demands jobs | HIV cases rise in Thall
        Doctor touched a patient inappropriately | Eve-teasing near the college | He posted a girl's photos | Leaked video of a student
        Tailor kills two real brothers | Man shoots dead two of his uncles | Officer killed in his nephews' firing | Grocer gunned down by his brother's sons | Son planned the murder of his father | Man found dead, nephew arrested | He opened fire on his relatives
        Shot over a refused rishta | Runaway couple traced | Woman found dead in Thall | Two women gunned down | TikToker shot dead | They cut off her hair | Father drowns daughters in canal
        Pages of the Quran burnt | Accused of insulting the Prophet | Church ransacked in Hangu | Christian sanitary workers dismissed | Sikh trader abducted | Beaten for refusing to convert
        Four children killed as roof falls | Seven children among ten dead | Fire claims the lives of two sisters | Three boys drown in a pond | Truck crushes three siblings | Student beaten by teacher | Maid tortured in Lachi
        Six-year-old falls into a well | Killed a 9-year-old | His daughter, 11, is missing | Boy run over by a tractor | A 12-year-old servant ran away | Minor nephew hurt
        Youth found hanged | Student jumped from the roof | Clerk drinks acid | She swallowed sleeping pills | A mentally-ill man was found | Khawaja sira community protests | A schizophrenia patient went missing
        Man shoots dead son | He killed his young son | Woman killed, two hurt in firing | Clerk opens fire after a quarrel with his wife | Tailor axes wife | A woman's murder case | Newlywed dies at home | Body of a married woman found | Threat to make her pictures viral
        Five dead as wall falls, including four children | Ten of a family, including seven children, lost their lives | The dead are Hamid, 16, and Bilal, 40 | Two schoolchildren martyred | Student killed on the road | Children trapped under rubble | School roof collapses in Lachi
        Toll rises to nine, including three children | The deceased include two boys and a driver | Six fatalities, including four students | The deceased was Hamid, who was 5-year-old | The victims were Hamida Bilal(10) and a driver
        """, "ur": """
        لڑکی سے زیادتی | توہین مذہب کا مقدمہ درج | نوجوان نے خودکشی کر لی | غیرت کے نام پر فائرنگ
        درزی کی قابل اعتراض تصاویر برآمد | ڈاکٹر کو ویڈیو کے ذریعے بلیک میل کیا گیا | تاجر کو برہنہ کر دیا گیا
        سیاہ کاری کا الزام | اسے کاری قرار دیا گیا | پسند کی شادی پر جھگڑا | ناجائز تعلقات کا شبہ | گھریلو تنازعے پر فائرنگ | گھریلو تنازع | گھریلو جھگڑا
        والدہ کو قتل کر دیا | ماں کو گلا دبا کر مار دیا | بھائی کے ہاتھوں بڑا بھائی قتل | بیٹوں نے زمین کے لیے باپ کو قتل کر دیا | رشتہ نہ دینے پر حملہ
        کمسن بچی لاپتہ | ننھے بچے کی سالگرہ | بچے بازیاب | بچہ نہر میں گر کر جاں بحق | بچوں پر تشدد | 12سالہ بلال لاپتہ | سات سالہ حامد نہر میں ڈوب گیا | 10 سالہ رفاقت علی نہر میں ڈوب کر جاں بحق | سولہ سالہ ملازم غائب | معصوم بچے
        زہریلی گولیاں نگل لیں | پھندے سے لٹکی لاش | خود کو آگ لگا لی | اپنی زندگی کا خاتمہ کر لیا
        ذہنی مریض گھر سے نکل گیا | خواجہ سرا برادری کا مطالبہ | ایچ آئی وی کے مریض
        خواجہ سراؤں کا احتجاج | خودکشیوں میں اضافہ | گھریلو تنازعات بڑھ گئے | نابالغوں کا نکاح | ہراسمنٹ کی شکایت | گستاخانہ خاکے
        لڑکی کی آبرو ریزی | طالبہ سے چھیڑ چھاڑ | خاتون کی ویڈیو وائرل کرنے والا گرفتار | اداکارہ کی لیک ویڈیو
        دو سگے بھائیوں کو قتل کرنے والا گرفتار | بھتیجوں کی فائرنگ سے چچا زخمی | والد کے قتل کی سازش پکڑی گئی | رشتے داروں میں تلخ کلامی پر فائرنگ | خاندانی چپقلش پر حملہ | بھانجے نے ماموں پر کلہاڑی سے حملہ کر دیا | باپ نے بیٹیوں کو نہر میں ڈبو دیا
        نامعلوم افراد کی فائرنگ سے خاتون جاں بحق | لڑکی کو قتل کرنے والا گرفتار | طالبہ لاپتا | ٹک ٹاکر کا قتل | پریمی جوڑا بازیاب | بہو کو گھر سے نکال دیا | دلہن خریدنے والا گرفتار
        قرآن پاک کے اوراق جلانے کا الزام | مندر میں توڑ پھوڑ | مسیحی عملہ ملازمت سے برطرف | ہندو تاجر کا قتل
        چھت گرنے سے چار بچے جاں بحق | 7 بچوں سمیت دس افراد ڈوب گئے | دو بہنیں جھلس کر جاں بحق | تین بہن بھائیوں کو ٹرک نے کچل دیا | استاد کی طالب علم پر ڈنڈوں سے پٹائی | بچے کی نعش برآمد | بچوں پر وحشیانہ تشدد | لڑکا کرنٹ لگنے سے جاں بحق
        زندگی ختم کر لی | نوجوان نے پل سے چھلانگ لگا دی | خود پر پٹرول چھڑک لیا | ذہنی بیمار شخص لاپتہ
        مقتولہ کے بھائی کا بیان | خاتون کے قتل کا مقدمہ | خاتون کی گھر سے لاش برآمد | نوبیاہتا دلہن کی پراسرار موت | بیوی سے جھگڑ کر فائرنگ | سہیلی کو آن لائن بدنام کرنے کا الزام | تصاویر وائرل کرنے کی دھمکی
        نو افراد جاں بحق، جن میں دو خواتین اور چھ بچے شامل ہیں | جاں بحق ہونے والوں میں ایک بچہ بھی شامل | نوجوان جاں بحق، شناخت 13 سالہ حامد کے نام سے ہوئی | طالب علم ڈوب کر جاں بحق | بچے ملبے تلے دب گئے | سکول کی چھت گر گئی | دو طالبات شہید | بچہ مین ہول میں گر گیا
        17 سالہ حامد ولد بلال گھر سے نکلا تھا | حادثے کا شکار ہونے والوں میں 8 سالہ حامد، 7 سالہ بلال اور ایک ڈرائیور شامل | تین بچے حفاظتی تحویل میں | بچوں کو حفاظتی تحویل میں لے لیا گیا | بچہ ہسپتال میں چل بسا | لڑکا زندگی کی بازی ہار گیا | چار بچے لقمہ اجل بن گئے | آگ لگنے سے دو بہنیں موت کے منہ میں چلی گئیں | تین بچے لہروں کی نذر ہو گئے | لڑکی کی لاش برآمد | 14 سالہ ملزم کو سزا
        """, "sd": """
        ناريءَ سان زيادتيءَ جو ڪيس | شاگردياڻيءَ کي هراسان ڪيو ويو | استاد جي ڇوڪرين سان بدسلوڪي | درزيءَ وٽان قابل اعتراض تصويرون هٿ | ڊاڪٽر کي وڊيو ذريعي بليڪ ميل ڪيو ويو | عورت جون تصويرون وائرل ڪيون ويون | ڇوڪري سان غير فطري عمل
        غيرت جي نالي تي فائرنگ | ڪارنهن جو الزام | کيس ڪارو قرار ڏنو ويو | سڱ چٽيءَ جو فيصلو | پسند جي شاديءَ تي جهيڙو | سڱ نه ڏيڻ تي حملو | رشتو گهرڻ تي جهيڙو | گهريلو تڪرار تي فائرنگ | ڇوڪري عاشق سان فرار | گهوٽ جو لاش مليو
        زال کي گولي هڻي ماريو ويو | ماءُ تي تشدد | عورت جو لاش مليو | مقتولا جو پيءُ پهتو | ڀاءُ هٿان ڀاءُ قتل | پٽ پيءُ کي زمين تان قتل ڪيو | پنهنجي سئوٽ کي قتل ڪيائين | مسمات گم ٿي وئي | تيزاب اڇلائي ڀڄي ويو | بيواهه کي ڀائرن جون ڌمڪيون | سهرن هٿان ناري زخمي | مڙس زال جو نڪ ڪپي ڇڏيو
        توهين مذهب جو ڪيس داخل | قرآن پاڪ جي بيحرمتيءَ خلاف ڌرڻو | قبر جي بي حرمتيءَ تي احتجاج | هڪ همراهه جو مذهب تبديل ڪرايو ويو | قاديانين جي عبادتگاهه | مذهبي جذبا مجروح ڪرڻ تي گرفتار
        8 سالن جو ٻار واهه ۾ ٻڏي ويو | 8 ساله مديحه واهه ۾ ٻڏي ويئي | ڀت ڪرڻ سبب ٻه ٻار فوت | فوت ٿيل ٻن ٻارن جي تدفين | ٻارڙي گم | ٻارهن ورهين جو بلال لاپتا | نئون ڄاول ٻار هٿ | غربت سبب ٻار وڪڻي ڇڏيائين | پٽ اغوا ٿي ويو | نابالغن جي شادي | استاد جو شاگرد تي تشدد | اسڪول جي ڇت ڪرڻ سبب ٻه شاگرد فوت | ٻارن کان پنڻ جو ڌنڌو | حملي ۾ ٽي ٻار شهيد
        نوجوان خودڪشي ڪئي | آپگهات جو واقعو | زهر پي ڇڏيائين | پاڙيسري کيس زهر پياريو | وڻ ۾ ٽنگيل لاش | پاڻ کي باهه ڏنائين | زندگيءَ جو انت آڻي ڇڏيائين | پل تان ٽپو ڏنو | پنهنجي مٿي ۾ گولي هنيائين | پکي سان لٽڪيل نوجوان جو لاش
        ايڇ آءِ وي جا ڪيس | خواجا سرائن جو احتجاج | ذهني مريض گهران نڪري ويو | حمل ضايع ٿيو | اداڪار نفسياتي اسپتال ۾ داخل
        گهرو معاملي تان نوجوان قتل | پنهنجي سئوٽن سان زمين تان جهيڙو | پنهنجي چاچن تي مارڪٽ جو الزام | ماريندڙ مڙس کان تنگ | مارجي ويل عورت جي سڃاڻپ | باهه لڳڻ سبب عورت سڙي وئي
        ڇوڪري کي ٽريس ڪري گهر پهچايو ويو | ڇوڪريءَ جو والد شهر جي مکيه چوڪ تي ڌرڻو هڻي ويٺو ۽ چيائين ته اغوا کي مهينو ٿيو | فيسبوڪ تي ڇوڪريءَ جون تصويرون رکيائين | عورت جي عزت تي هٿ وڌائين
        ڏهين جماعت جو شاگرد گاڏيءَ هيٺان اچي فوت | 16 سالن جو موٽرسائيڪل سوار حامد ولد بلال ڳوٺ جو رهواسي ٽڪر ۾ فوت | ٻار تي لٺين سان حملو | نوجوان زندگي ختم ڪري ڇڏي | ذهني طور بيمار همراهه گهران نڪري ويو
        زال سان جهيڙي کانپوءِ فائرنگ | سوٽ هٿان قتل | عورت کي بدنام ڪرڻ جو الزام | نوجوان فوت، سڃاڻپ 13 سالن جي حامد طور ٿي | فوت ٿيلن ۾ 7 ٻار شامل | ننڍڙيون ڀينرون واهه ۾ ٻڏي ويون | ٻار گٽر ۾ ڪري پيو | اسڪول جي ڇت ڪري پئي
        """, "ps": """
        پر نجلۍ جنسي تېری | د هلک سره بدفعلي | ښځه هراسان شوه | ډاکټر په ویډیو بلیک میل شو | د خیاط نه نازیبا تصویرونه ترلاسه شول | د زنانه سره بدتمیزي وشوه | د ښځې انځورونه وایرل شول
        د غیرت په نوم ډزې | په سوره کې ورکړې شوې نجلۍ | کورنۍ شخړه | د زور واده | د رشتې په تنازعه جګړه | خاوند خپله ښځه ووژله | ورور مشر ورور په ډزو وواژه | زوی خپل پلار قتل کړ | ورور خپله خور ووژله | ورور خپله خور وویشتله | ورور خپله خور ووهله | د کور نه تښتېدلې جوړه | زنانه د خپل ورور خلاف راووته | مېړه د مېرمنې پوزه پرې کړه
        د ښځې جسد وموندل شو | د مقتولې پلار راغی | مېرمن اغوا شوه | په زنانه تېزاب واچول شو
        د مذهب د سپکاوي تور | د قرآن بې حرمتي | د کفر فتوا | مذهب یې بدل کړ | د مذهبي احساساتو مجروح کول | د توهین په تور ونیول شو
        اته کلن هلک ورک شو | ماشومه ډوبه شوه | د دیوال د راغورځېدو له امله درې ماشومان مړه شول | پلار خپل ماشوم وپلوره | د نابالغو واده | نوی زېږېدلی ماشوم وموندل شو | طالب علم بې درکه شو | استاد زده کوونکی وواهه | په برید کې درې ماشومان شهیدان شول | د سکول پر وان برید کې دوه زده کوونکي ووژل شول
        ځوان ځانوژنه وکړه | د خودکشۍ پېښه | زهر یې وخوړل | ځان یې سیند ته وغورځاوه | ځوړند جسد وموندل شو | په ځان یې اور ولګاوه | په خپل ځان یې ډزې وکړې | ځان یې په غاړه کړ
        د ایچ آی وی ناروغان | د خواجه سرایانو احتجاج | رواني ناروغ له کوره ووت | اداکاره په دماغي هسپتال کښې داخله
        درې ماشومانې د باران په اوبو کې ډوبې شوې | زده کوونکی په پېښه کې مړ شو | د کورنۍ مسئلې پر سر ډزې | د زده کوونکې د ځورولو تور | جرګې د نجلۍ د ورکولو پرېکړه وکړه | نجلۍ په زوره نکاح ته اړ شوه
        د نجلۍ عکسونه په فېسبوک خپاره شول | د نجلۍ پلار د پولیسو د مرکز مخې ته ناست و او ویې ویل چې اغوا یې دوه اونۍ وشوې
        د زوی په ډزو پلار ووژل شو | ښځه په مرموز ډول مړه شوه | د نجونو ځوروونکی ونیول شو | ځوان مړ شو، نوم یې 13 کلن حامد دی | په مړو کې 7 ماشومان دي | ماشوم کوهي ته ولوېد | دوه کوچنۍ خویندې ډوبې شوې | د ښوونځي چت راولوېد
        """}
HELD_IN_CRIME = {"en": """
        Woman robbed | Mother of three killed | Mother appears before judge | A widow loses her plot | Maid caught with jewellery | Husband arrested | His mother-in-law testified
        Boys caught with fireworks | Two children among the witnesses | A Christian worker is robbed | Hindu trader threatened | Couple robbed on the road
        Hamid, 16, booked
        """, "ur": """
        خاتون سے پرس چھین لیا | والدہ بری | ماں کا بیان قلمبند | ملازمہ گرفتار | بیوہ کے پلاٹ پر قبضہ | شوہر گرفتار | لڑکا گرفتار | تین بچے عدالت میں پیش
        مسیحی مزدور لٹ گیا | ہندو تاجر کو دھمکیاں | سکھ دکاندار پر حملہ | طلاق کا مقدمہ | 14 سالہ حامد گرفتار | 14 سالہ رفاقت گرفتار
        بہنوں کی زمین پر قبضہ | عورتوں کا گروہ | اقلیتوں کی زمین
        چرچ میں چوری | مندر کی زمین پر قبضہ
        """, "sd": """
        عورت کان پرس ڦريو ويو | مڙس گرفتار | ماءُ جو بيان ورتو ويو | بيواهه جي پلاٽ تي قبضو | ملازمه گرفتار | طلاق جو ڪيس | ٻه ٻار عدالت ۾ پيش | 14 ورهين جو حامد گرفتار | 14 ساله مديحه گرفتار
        هندو واپاريءَ کي ڌمڪيون | مسيحي پورهيت ڦرجي ويو | سک واپاريءَ جو دڪان لٽيو ويو
        """, "ps": """
        له ښځې نه بکس واخیستل شو | خاوند ونیول شو | د کونډې پر ځمکه قبضه | د مور بیان واورېدل شو | د طلاق کیس | دوه ماشومان محکمې ته راوستل شول | هلک ونیول شو
        هندو سوداګر لوټ شو | د سیکانو پر دوکان غلا
        """}
NEVER_HELD = {"en": """
        Suicide attack kills four soldiers | A suicide-bombing in Hangu | Minor injuries in bus crash | Wheat prices rise | Guard of honour for the envoy
        Thanks for the honour | Domestic issues dominate the assembly | Stability helps mothers find work | Polio drops for children aged 5 to 15
        Supply chain for children's food | Gunmen kill father of five | The crash took their lives | Two brothers win medals | First aid saves lives
        The dead are Hamid (45) and Bilal (40) | The injured were taken away by five buses
        Naked eye enough to see the comet | Consumers warned of acid in milk | Schoolchildren visit the eye camp | Two brothers killed in crash
        Gunmen kill two brothers | Mother of three children dies in hospital | Two children injured as wall falls | Children's quarrel leaves three men dead | Records of 3,000 students missing | Measles kills five children
        Couple of brothers beat their rivals | Haircut prices rise | Minister's son booked for firing | Two men hanged in Kohat jail | Prices jump from 90 to 120 | Leopard, a 9-year-old, found in Thall zoo | Christmas at the church
        One killed, four hurt, including three children | Gunmen shoot dead father of five | Tourists, including women and children, trapped in snow | The dead are Hamid, 45, and Bilal, 40 | Row over the water bill | School building completed | A video goes viral
        """, "ur": """
        خود کش حملے میں چار اہلکار شہید | گندم کی قیمت میں اضافہ | وفاقی تحقیقاتی ایجنسی کی کارروائی | ایمرجنسی نافذ | کھلاڑیوں کو معصوم شہریوں کی دعائیں
        تیزابیت کا علاج | پانچ سالہ منصوبہ منظور | پینتیس سالہ بھائی کا استقبال | وہ اس فن سے ناآشنا ہیں | بچیکی میں بارش
        عدالت نے حکم سنا دیا | تجہیز و تکفین کے انتظامات | دو سالہ بچت اسکیم | 22 سالہ بیٹر کی سنچری
        تین بچوں کی ماں ہسپتال میں چل بسی | دو بچوں کا باپ حادثے میں جاں بحق | بچوں کی لڑائی پر تین افراد ہلاک | حادثے میں دو بچے زخمی | خسرہ سے دو بچے جاں بحق | بھائی کے قتل کا بدلہ لینے والا گرفتار
        چرچ میں کرسمس کی تقریب | دو دہشت گردوں کو پھانسی | خاتون سمیت 10 دہشت گرد ہلاک | وراثت کے تنازعات عدالتوں میں | گیس نے زندگی کا خاتمہ کر دیا
        ایک شخص جاں بحق، زخمیوں میں 3 بچے شامل | نوجوان جاں بحق، شناخت 45 سالہ حامد کے نام سے ہوئی | طالب علم رہنما کا خطاب | سکول کی عمارت مکمل | ویڈیو وائرل ہو گئی | پڑوسی سے جھگڑا
        25 سالہ حامد ولد بلال نے تمغہ جیتا | 8 سالہ قرض پروگرام میں پانچ ملک شامل | نہر سے خاتون کی لاش برآمد | بچوں کے پسندیدہ گلوکار چل بسے | غزہ میں ایک بچہ سردی سے چل بسا
        """, "sd": """
        خودڪش حملي ۾ چار اهلڪار شهيد | آپگهاتي حملو ناڪام | وفاقي تحقيقاتي ايجنسيءَ جي ڪارروائي | عدالت جي توهين جو نوٽيس | هندستان سان ميچ | غيرتمند قوم | ڪارو ڏينهن ملهايو ويو
        گهرو وزير جو دورو | پنجن سالن جو منصوبو منظور | ٻه ساله مدي وارو منصوبو، ٽڪر ۾ هڪ زخمي | زهريلو پاڻي پيئڻ تي مجبور | هيئرنگ ايڊز ورهايا ويا | ٻارن لاءِ پوليو مهم | ٻارهن ڄڻا زخمي | ٻه ڀائر تمغا کٽي آيا | چڱو مڙس قتل ٿي ويو
        قوم جا جذبا مجروح ٿيا | معيشت جي وڏي ڇلانگ | خاتون اول جو قتل عام خلاف بيان | نفسياتي جنگ | شهيد بينظير جي سالگرهه | 295 ماڻهو گرفتار
        گهرو معاملن وارو وزير پهتو | خشڪ ساليءَ ۾ هرڻ مارڻ تي پابندي | ٻه سال اڳ ڦاٿل ٻيڙو ٻڏي ويو | مذهبي جذبات جو احترام | حملي ۾ مارجي ويل ڏهن ڄڻن ۾ ٻه عورتون به شامل
        ڪاريگر فوت، سڃاڻپ 45 سالن جي حامد طور ٿي | زخمي ٿيلن ۾ 3 واپاري شامل | اسڪول جي عمارت مڪمل | نئون سوٽ خريد ڪيو | شاگرد اڳواڻ جو خطاب
        قومي جهنڊي جي بي حرمتيءَ خلاف ٺهراءُ | ڀلي زهر پياريو يا گولي هڻو، پوئتي نه هٽنداسين | معصوم شهرين جي قتل جي مذمت | عورت سميت ٻه دهشتگرد مارجي ويا | ڪپهه تي زهريلي دوائن جو اسپري
        """, "ps": """
        په ځانمرګي برید کې څلور پولیس ووژل شول | په خودکش حمله کښې درې کسان ټپیان | د پېښور په لور د روان موټر ډرېور ووژل شو | خبر خور شو او دوه کسان ووژل شول | خبرونه خور شول او دوه کسان ووژل شول | پوسټرونه یې خور کړل او دوه کسان ووژل شول | تره ګر ووژل شول
        په کابل کې کورنۍ جګړه کې لس تنه ووژل شول | د بیو زیاتی | د عدالت سپکاوی | پنځه کلن پلان منظور شو | ماشومانو ته د پولیو څاڅکي | د مېرمنو نړیواله ورځ | په ایمرجنسۍ کې ډاکټران
        روانې ستونزې حل شوې | د عدالت د توهین په تور نوټس | د مذهبي احساساتو درناوی | د صادراتو لوی ټوپ | لېونۍ مینه | 295 کسان ونیول شول
        په روغتون کې ایمر جنسي نافذه شوه | د انټیلي جنسي ادارو راپور | د ښځو سیالیو ته اووه ویشت لوبغاړې راغلې | د اوبه خور د پروژې کارګر ووژل شو
        کارګر مړ شو، نوم یې 45 کلن حامد دی | په مړو کې درې کارګران دي | د ښوونځي ودانۍ جوړه شوه | مرموز غږونه
        """}
NOT_EVEN_IN_CRIME = {"en": """
        Lady Reading Hospital receives the injured | A couple of phones stolen | Raid on a sister company | Trader robbed in Thall
        Hamid, 45, booked | Hearings on Monday, 12, 13 and 14 January
        """, "ur": """
        رہائی کا مطالبہ | تاجروں کے مطالبات | قانون کا اطلاق | کوئی ملزم نہیں بچے گا | خشک سالی میں چوری | دو سالہ مدت ختم | تاجر لٹ گیا
        زخمی ایمرجنسی میں داخل | نالے کا پانی بہنے لگا | 25 سالہ حامد گرفتار
        """, "sd": """
        چڱو مڙس گرفتار | ٻارهن ڄڻا گرفتار | ٻارڻ جو گودام سيل | هندستان کان اسمگلنگ | ڏک سک ۾ گڏ | 25 ورهين جو حامد گرفتار | ٻه ساله مدي وارو منصوبو، ٺيڪيدار گرفتار | واپاري ڦرجي ويو | مائي ڪلاچيءَ وٽ ڦر
        خشڪ ساليءَ ۾ چوري
        """, "ps": """
        تره ګر ونیول شو | خبر خور شو | د کراچۍ په لور روان ملزم ونیول شو | واده تیراه کې چاپه | 25 کلن حامد ونیول شو | سوداګر لوټ شو
        """}


def sentences(some):
    return [(lang, line.strip()) for lang, lines in some.items() for line in lines.replace("\n", "|").split("|") if line.strip()]


@pytest.mark.parametrize("lang, text", sentences(HELD))
def test_a_report_with_a_sensitive_word_stays_at_its_district(lang, text):
    assert evidence.held(lang, text, "other")


@pytest.mark.parametrize("lang, text", sentences(HELD_IN_CRIME))
def test_a_report_on_a_crime_or_a_case_stays_there_for_the_people_in_it(lang, text):
    assert evidence.held(lang, text, "crime") and evidence.held(lang, text, "courts-and-accountability")
    assert not evidence.held(lang, text, "politics-and-governance")


@pytest.mark.parametrize("lang, text", sentences(NEVER_HELD))
def test_a_word_that_only_looks_sensitive_holds_nothing(lang, text):
    assert not evidence.held(lang, text, "other")


@pytest.mark.parametrize("lang, text", sentences(NOT_EVEN_IN_CRIME))
def test_a_word_that_only_looks_like_a_person_holds_nothing(lang, text):
    assert not evidence.held(lang, text, "crime")


@pytest.mark.parametrize("lang, texts", [
    ("en", "She was ra\u00adped | A mentally\u2010ill man | A mentally ill man | Khawaja sira | Khwaja-sara | Khwajasira"),
    ("ur", "خودکشی | خود کشی | خود\u200cکشی | خودکـــشی | خود\u00adکشی | آبروریزی | آبرو ریزی"),
    ("sd", "ڇوڪريءَ سان زيادتي | ڇوڪري سان زيادتي | ڇوڪری سان زیادتی | ڇوڪري سان  زيادتي | زال  قتل | خودڪشي | خود کشی | ڪاروڪاري | کارو کاری | حراسان | ہراسان | ۱۲ ورهين جو ٻار گم"),
    ("ps", "ماشومه مړه شوه | ماشومه مړۀ شوه | ماشومه  مړه شوه | ښځه  ووژل  شوه | خودکشي | خودکشی | خودکشۍ | د غېرت په نوم | دغیرت په نوم | بې‌درکه ماشوم | بے درکه ماشوم"),
])
def test_a_word_is_found_however_it_is_written(lang, texts):
    assert [text for text in texts.split(" | ") if not evidence.held(lang, text, None)] == []


def test_what_stands_in_the_headline_is_not_read_together_with_the_body():
    assert evidence.held("sd", "زال کي تشدد جو نشانو بڻايو ويو", None) and not evidence.held("sd", "ميلي ۾ زال\nتشدد خلاف سيمينار", None)
    assert evidence.held("ps", "ښځه ووژل شوه", None) and not evidence.held("ps", "د کلي ښځه\nترهګر ووژل شو", None)


@pytest.mark.parametrize("lang, line, other, linked, abroad", [
    ("en", "Four children killed as roof falls.", "Rain is expected in Hangu. ", "Read more: ", " It was the third storm in Texas."),
    ("ur", "چھت گرنے سے چار بچے جاں بحق۔", "ہنگو میں بارش کا امکان ہے۔ ", "یہ بھی پڑھیں: ", " نیپال میں یہ تیسرا طوفان تھا۔")])
def test_a_looser_wording_counts_only_in_the_first_lines_and_only_at_home(lang, line, other, linked, abroad):
    assert evidence.held(lang, line, None) and evidence.held(lang, f"{other}\n{line}", None)
    assert not any(evidence.held(lang, text, None) for text in (other * 25 + line, line + abroad))
    assert read(lang, f"{linked}{other}\n{line}", HANGU)[1] and not read(lang, f"{linked}{line}\n{other}", HANGU)[1]


@pytest.mark.parametrize("lang, headline, first, abroad", [
    ("en", "Four children killed as flood hits Chiniot", "Four children killed near Bhawana.", "The water came from India."),
    ("ur", "چنیوٹ میں سیلاب سے چار بچے جاں بحق", "بھوانہ کے قریب چار بچے جاں بحق۔", "یہ پانی بھارت کے ڈیم سے آیا۔")])
def test_a_country_beside_a_place_at_home_does_not_make_it_news_from_abroad(lang, headline, first, abroad):
    assert evidence.held(lang, f"{headline}\n{abroad}", None) and evidence.held(lang, f"{abroad}\n{first}", None)
    opening = f"{abroad}\n{abroad}\n{first}"  # about another country, unless the place model says where it was
    assert not evidence.held(lang, opening, None) and not read(lang, opening, "OUTSIDE_PAKISTAN")[1] and read(lang, opening, HANGU)[1]


def test_only_a_link_to_another_story_is_passed_over():
    assert evidence.held("en", "The judge also read that three boys drown each day.", None)
    assert evidence.held("ur", "یہ دیکھ کر لوگ جمع ہو گئے کہ چار بچے جاں بحق ہو گئے ہیں۔", None)


def test_a_language_without_a_word_list_holds_and_shows_nothing():
    assert evidence.held("de", "anything", "crime") is None
