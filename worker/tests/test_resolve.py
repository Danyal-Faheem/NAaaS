"""Which places the names in a text lead to, on a small place list. All sentences are made up."""
import json

import numpy as np
import pytest

from naaas import candidates, run
from naaas.resolve import Gazetteer
from naaas.textnorm import fold_phrase

KP, SWAT, NOWSHERA = "PAK.003", "PAK.003.005.008", "PAK.003.007.004"
PUNJAB, FAISALABAD, GUJRANWALA, SARGODHA = "PAK.004", "PAK.004.003.002", "PAK.004.004.001", "PAK.004.009.004"
SAHIWAL, LAHORE, KARACHI, MALIR = "PAK.004.008.003", "PAK.004.005.002", "PAK.005.003", "PAK.005.003.004"
KHUSHAB, HUNZA, MAKIN, TANK = "PAK.004.009.002", "XJK.003.003.003", "PAK.003.002.004.002", "PAK.003.002.005"
BAHRAIN, VIRKAN, SAHIWAL_TEHSIL = SWAT + ".002", GUJRANWALA + ".003", SARGODHA + ".003"
GILGIT_BALTISTAN, BAGH = "XJK.003", "XJK.002.003.001"
NAMES = {  # name: (area, more of its entry)
    "Swat": SWAT, "سوات": SWAT, "نوشہرہ": NOWSHERA, "پشاور": "PAK.003.007.005", "Peshawar": "PAK.003.007.005", "Punjab": PUNJAB, "پنجاب": PUNJAB,
    "فیصل آباد": FAISALABAD, "گوجرانوالہ": GUJRANWALA, "سرگودھا": SARGODHA, "ساہیوال": SAHIWAL, "لاہور": LAHORE, "Lahore": LAHORE,
    "کراچی": KARACHI, "Karachi": KARACHI, "Malir": MALIR, "Khushab": KHUSHAB, "Hunza": HUNZA, "Tank": TANK, "federal capital": "PAK.002",
    "Kuwait": "OUTSIDE:KW", "Bahrain": "OUTSIDE:BH", "بحرین": "OUTSIDE:BH", "Quaidabad": KHUSHAB + ".004", "Ladha": MAKIN, "لدھا": MAKIN,
    "جی بی": GILGIT_BALTISTAN, "کے پی": KP, "تھانہ سرگودھا روڈ": FAISALABAD, "باغ": BAGH, "حویلی": "XJK.002.003.002",
    "سرحد": KP}
AMBIGUOUS = {"Quaidabad", "Ladha", "لدھا", "باغ", "سرحد"}
MARKS = {"Quaidabad": "beside", "Ladha": "beside", "لدھا": "beside", "جی بی": "letters", "کے پی": "letters", "federal capital": "small", "باغ": "list"}
ALSO = {"Bahrain": BAHRAIN, "بحرین": BAHRAIN, "نوشہرہ": VIRKAN, "ساہیوال": SAHIWAL_TEHSIL, "Quaidabad": MALIR}
CONFIG = {"resolution": {"place_cue_words": ["district", "tehsil", "ضلع", "تحصیل", "علاقہ", "village", "گاؤں"], "qualifier_foreign_words": [],
                         "org_suffix_words": ["road", "court", "روڈ", "مین روڈ", "چوک", "ایکسپریس"]}}


@pytest.fixture(scope="module")
def gaz(tmp_path_factory):
    units = {}
    for area in {*(a for a in NAMES.values() if a[3] == "."), *ALSO.values()}:
        while area[3:]:
            parent = area.rpartition(".")[0]
            units[area] = {"level": area.count("."), "name_en": area, "parent": parent if parent[3:] else None}
            area = parent

    def candidate(area):
        return {"id": area, "kind": "admin" if area in units else "foreign", "level": units[area]["level"] if area in units else 0, "src": "alias"}
    keys = {fold_phrase(name): {"ambiguous": name in AMBIGUOUS, "candidates": [candidate(area)], **({MARKS[name]: True} if name in MARKS else {}),
                                **({"also": [candidate(ALSO[name])]} if name in ALSO else {})} for name, area in NAMES.items()}
    path = tmp_path_factory.mktemp("list") / "places.json"
    path.write_text(json.dumps({"keys": keys, "units": units, "pending": {}, "special_ids": {}}))
    return Gazetteer(path, CONFIG)


@pytest.fixture
def places(gaz):
    return lambda body, title="", dateline="": [m["id"] for m in candidates.mentions(gaz, CONFIG, title, body, dateline)]


@pytest.mark.parametrize("text, found", [
    ("A tank overturned.", []), ("The Tank bazaar was shut.", [TANK]), ("THE TANK BAZAAR WAS SHUT.", [TANK]),
    ("rain in tank and peshawar", [TANK, "PAK.003.007.005"]),  # without any capitals nobody can tell
    ("Guests came to the federal capital.", ["PAK.002"]),  # what is always written so
])
def test_an_english_name_needs_a_capital_letter(places, text, found):
    assert places(text) == places("", text) == found


def test_a_dateline_in_small_letters_is_a_name(places):
    assert places("peshawar - The governor spoke.") == places("peshawar\xa0 –\xa0 The governor spoke.") == ["PAK.003.007.005"]
    for text in ("peshawar-based men were held in Swat.", "The men - peshawar - were held in Swat.", "peshawar men were held in Swat."):
        assert places(text) == [SWAT]
    assert places("", "peshawar - The governor spoke") == []  # a headline has no dateline


@pytest.mark.parametrize("text, found", [
    ("پشاور روڈ پر دکان جل گئی۔", []), ("پشاور مین روڈ پر دکان جل گئی۔", []), ("سوات چوک بند رہا۔", []), ("سرگودھا ایکسپریس تاخیر سے آئی۔", []),
    ("تھانہ سرگودھا روڈ میں مقدمہ درج ہوا۔", [FAISALABAD]),  # a phrase of its own
    ("پشاور میں روڈ بند رہا۔", ["PAK.003.007.005"]), ("بارش سے پشاور، روڈ اور پل متاثر ہوئے۔", ["PAK.003.007.005"]),
    ("Lahore Road was shut.", []), ("In Lahore, Court Street was shut.", [LAHORE]),
])
def test_a_road_or_a_train_is_not_the_place_it_is_named_after(places, text, found):
    assert places(text) == found


@pytest.mark.parametrize("text, found", [
    ("بی جی بی کے جوان", []), ("128 جی بی کا فون", []), ("جی بی میں برف پڑی۔", [GILGIT_BALTISTAN]), ("کے پی ٹی کے جہاز", []),
    ("کے پی کے وزیر", [KP]), ("پنجاب، کے پی", [PUNJAB, KP]),
    # A whole abbreviation before it, such as the police chief's or a party's, isn't part of it.
    ("پی ٹی آئی کے پی چیپٹر", [KP]), ("آئی جی کے پی کا اجلاس", [KP]), ("سی ٹی ڈی کے پی کی کارروائی", [KP]), ("پی پی پی جی بی کا اجلاس", [GILGIT_BALTISTAN]),
    ("آئی ایس کے پی کا رکن", []), ("بی آئی جی کے پی", []), ("آئی جی کے پی ٹی", []), ("آئی جی، کے پی", [KP]),
])
def test_letters_of_a_longer_abbreviation_are_no_place(places, text, found):
    assert places(text) == found


def test_an_unsure_name_needs_the_word_for_its_level_beside_it(places):
    assert places("تحصیل لدھا میں بارش ہوئی۔") == places("Rain fell in Ladha tehsil.") == [MAKIN]
    for text in ("علاقہ بھر سے لدھا ہوا سامان ملا۔", "گاؤں کے پاس لدھا ہوا ٹرک", "In the village, Ladha said, all was well.", "تحصیل بھر میں، لدھا ہوا"):
        assert places(text) == []


def test_some_unsure_names_count_in_a_list_with_a_place_of_their_province(places):
    assert places("باغ اور حویلی میں بارش ہوئی۔") == [BAGH, "XJK.002.003.002"]
    for text in ("کھیت، باغ اور سبزیاں", "پشاور، باغ اور کھیت", "حویلی میں ایک باغ تھا۔"):
        assert BAGH not in places(text)


def test_a_name_of_two_places_is_the_rarer_one_only_where_all_else_speaks_for_it(places):
    assert places("سوات کے علاقے بحرین میں بارش ہوئی۔") == [SWAT, BAHRAIN]
    assert places("Rain fell in Bahrain, Swat. The road to Lahore is open.") == [BAHRAIN, SWAT, LAHORE]
    assert places("A man from Swat flew to Kuwait and Bahrain.") == [SWAT, "OUTSIDE:KW", "OUTSIDE:BH"]
    assert places("بحرین میں اجلاس ہوا۔") == ["OUTSIDE:BH"]
    assert places("گوجرانوالہ پولیس نے نوشہرہ میں کارروائی کی۔") == [GUJRANWALA, VIRKAN]
    assert places("گوجرانوالہ، پشاور، نوشہرہ اور لاہور میں بارش") == [GUJRANWALA, "PAK.003.007.005", NOWSHERA, LAHORE]
    assert places("سرگودھا، فیصل آباد اور ساہیوال میں بارش") == [SARGODHA, FAISALABAD, SAHIWAL]
    assert places("سرگودھا کے علاقے ساہیوال میں بارش") == [SARGODHA, SAHIWAL_TEHSIL]
    assert places("پنجاب کے شہر ساہیوال میں بارش") == [PUNJAB, SAHIWAL]  # a province says nothing
    assert places("سرگودھا کی ٹیم ضلع ساہیوال گئی۔") == [SARGODHA, SAHIWAL]
    assert places("تھانہ ساہیوال ضلع سرگودھا میں مقدمہ درج ہوا۔") == [SAHIWAL_TEHSIL, SARGODHA]  # here the word belongs to the next name


def test_a_sub_division_is_no_division(gaz, places):
    assert places("سرگودھا کی ٹیم ڈویژن ساہیوال گئی۔") == [SARGODHA, SAHIWAL]
    assert places("سرگودھا کی ٹیم سب ڈویژن ساہیوال گئی۔") == places("سرگودھا کی ٹیم تعلقہ ساہیوال گئی۔") == [SARGODHA, SAHIWAL_TEHSIL]
    assert places("سرگودھا کی ٹیم سب تحصیل ساہیوال گئی۔") == [SARGODHA, SAHIWAL_TEHSIL]
    assert gaz.levels("the wazir sub division of bannu division near kot taluka".split()) == [None] * 3 + [4, None, None, 2, None, None, 4]


def test_an_unsure_name_of_two_places_needs_one_of_them_nearby(places):
    for text, found in (("Police in Quaidabad held two men.", []), ("Police in Quaidabad held two men. They were taken to Malir.", [MALIR]),
                        ("Karachi police went to Quaidabad.", [KARACHI, MALIR]), ("Quaidabad, Khushab and Malir", [KHUSHAB, MALIR]),
                        ("Police in Quaidabad, Khushab, held two men.", [KHUSHAB, KHUSHAB + ".004"])):
        assert sorted(set(places(text))) == sorted(found)


@pytest.mark.parametrize("text, dateline, found", [
    ("تھانہ ساہیوال میں مقدمہ درج ہوا۔", "سرگودھا (نمائندہ خصوصی) ", [SAHIWAL_TEHSIL]), ("نوشہرہ میں بارش ہوئی۔", "گوجرانوالہ", [VIRKAN]),
    ("لدھا میں بارش ہوئی۔", "TANK", []),  # a neighbour doesn't vouch for a name
    ("Rain fell in Quaidabad.", "KHUSHAB", [KHUSHAB + ".004"]), ("Rain fell in Quaidabad.", "KARACHI", [MALIR]),
    ("Rain fell in Quaidabad.", "ISLAMABAD", []),
    ("سوات اور نوشہرہ میں بارش ہوئی۔", "گوجرانوالہ", [SWAT, NOWSHERA]),  # what the text says goes first
    ("سرگودھا کے علاقے ساہیوال میں بارش", "لاہور", [SARGODHA, SAHIWAL_TEHSIL]),
    ("نوشہرہ میں بارش ہوئی۔", "لاہور", [NOWSHERA]),
    ("سرحد پر فائرنگ ہوئی۔", "پشاور", []),  # the border, not the province's old name
])
def test_a_dateline_says_which_place_a_name_means(places, text, dateline, found):
    assert places(text, dateline=dateline) == found


@pytest.mark.parametrize("dateline, before", [("سرگودھا", ""), (None, "سرگودھا (نمائندہ خصوصی) ")])
def test_the_worker_passes_on_the_dateline_and_the_line_that_was_cut_off(gaz, dateline, before):
    class Model:
        version, reads = ["1"], {"links"}

        def __init__(self, answer):
            self.answer = answer

        def __call__(self, *read):
            return self.answer(*read)

    extractor = object.__new__(run.Extractor)
    extractor.gaz, extractor.cfg = gaz, CONFIG
    extractor.place = Model(lambda title, body, labels: np.eye(len(labels))[0])
    extractor.text = Model(lambda body: (np.eye(len(run.TextModel.EVENTS))[0], np.eye(len(run.KINDS))[0], None))
    found = extractor("made_up", "ur", "", before + "تھانہ ساہیوال میں مقدمہ درج ہوا۔", dateline, {})
    assert found["mentions"] == [(SAHIWAL_TEHSIL, 1, 1)] and found["main_id"] == SAHIWAL_TEHSIL


def test_a_dateline_is_never_a_place_of_the_article(places):
    for text in ("Two men were held.", "دو افراد گرفتار ہوئے۔", "Rain fell in Peshawar."):
        for dateline in ("KARACHI", "سرگودھا (نمائندہ خصوصی)", "HUNZA\nLahore, Dec 28 (APP): "):
            assert places(text, dateline=dateline) == places(text)
