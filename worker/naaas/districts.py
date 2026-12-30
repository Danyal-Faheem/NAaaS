"""Whether an Article is among the surest of its district, for a language whose districts no test could check.

In the headline or the first 350 characters of the cleaned text, it must name the district and no other. It names the district by
the district's own name, unless another district or a tehsil outside it bears that name too; or by its own name beside the word for
district; or by a name that the place list has in no other district. It names another one if the app reads any name there as another
district, or as a town, tehsil or other place in one. This was fixed on 29 December 2026, before the districts were tested, so it
stays as it is until they are tested again.
"""
import collections
import re

from . import candidates

LEAD = 350
DISTRICT = 3
WORD = re.compile(r"\bdistrict\b|ضلع", re.I)
NEAR = 22  # characters on either side of a name
KIND = re.compile(r"\b(tehsil|taluka|city|sadar|saddar|cantt|cantonment|town|sub|division|district|agency)\b")


def letters(name):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)", "", name))


def spellings(name):
    """An English name without spaces and brackets, and also without 'city', 'tehsil' and the like."""
    return {letters(name.lower()), letters(KIND.sub("", name.lower()))}


class Districts:
    def __init__(self, gaz, cfg):
        self.gaz, self.cfg = gaz, cfg
        bearers = collections.defaultdict(set)
        for area, unit in gaz.units.items():
            if unit["level"] >= DISTRICT:
                for name in spellings(unit["name_en"]):
                    bearers[name].add(gaz.district_of(area))
        self.only_one = {area for area, unit in gaz.units.items() if unit["level"] == DISTRICT
                         and set().union(*(bearers[name] for name in spellings(unit["name_en"]))) == {area}}

    def is_smaller(self, area):
        """A district or something in one, not a division, a province or a place abroad."""
        return area in self.gaz.units and self.gaz.units[area]["level"] >= DISTRICT

    def only_here(self, name, district):
        return all(self.gaz.district_of(c["id"]) == district for c in self.gaz.candidates(name) if self.is_smaller(c["id"]))

    def named(self, title, body, district):
        if not self.is_smaller(district):  # a province, a division or a place abroad: no name below could be in it
            return False
        found = [m for m in candidates.mentions(self.gaz, self.cfg, title, body)
                 if (m["seg"] == "H" or m["a"] < LEAD) and self.is_smaller(m["id"])]
        if not found or any(self.gaz.district_of(m["id"]) != district for m in found):
            return False
        itself = [m for m in found if m["id"] == district]
        return (district in self.only_one and any(m["kind"] == "admin" for m in itself)
                or any(self.beside_the_word(title if m["seg"] == "H" else body, m) for m in itself)
                or any(self.only_here(m["key"], district) for m in found))

    @staticmethod
    def beside_the_word(text, mention):
        return WORD.search(text[max(0, mention["a"] - NEAR):mention["a"] + len(mention["key"]) + NEAR]) is not None
