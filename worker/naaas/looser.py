"""A second, looser answer for an Article that names.py leaves without a place: the area that most of its text speaks of, or
Pakistan as a whole for a matter of the whole country.

It is meant to be right about four times in five, not beyond doubt, so what it says is stored apart and can be switched off on
its own (placement.py). The same names as the strict rule, but no name is added here: that would change the strict answers.
"""
import re

from .names import BUREAUS, ISLAMABAD, SENTENCE, TOKEN, fold, phrase

RULE = "2"  # raise when the code or the words below change
NATIONAL = "PAKISTAN_WIDE"
REST = 1500  # characters of the text after the opening that count as well
HEADLINE, FIRST, OPENING, LATER, DATELINE = 5, 2, 1, .3, 3  # what a name counts, by where it stands
LATER_MOST = 2  # what the names after the opening can add up to for one area
NAMED = 2  # what an area needs at least
SHARE = .7  # of what all areas have, for a province and for each step down

# Whose decisions apply to the whole country, and what has one price or one law in all of it.
COUNTRY = {
    "sd": phrase("sd", "وزيراعظم|وزيراعظم~|وفاق|وفاقي|وفاقي~|سپريم ڪورٽ|آئيني عدالت|قومي اسيمبلي|سينيٽ|پارليامينٽ|پارليامينٽ~|پارليامان|صدر مملڪت|صدر زرداري|"
                 "آصف علي زرداري|صدر آصف|اليڪشن ڪميشن|آءِ ايم ايف|آئي ايم ايف|اوگرا|نيپرا|نادرا|ايف بي آر|اسٽيٽ بئنڪ|اسٽيٽ بينڪ|اسٽاڪ|پيٽرول|پيٽرول~|ڊيزل|"
                 "سون جي|سونو|فيلڊ مارشل|آرمي چيف|پاڪ فوج|آءِ ايس پي آر|آئي ايس پي آر|سڄي ملڪ|سموري ملڪ|سمورو ملڪ|ملڪ ڀر|ملڪ گير|"
                 "ملڪ ۾|آئيني ترميم|نون صوبن|نوان صوبا|پاسپورٽ|حج|پرڏيهي وزارت|پرڏيهي وزير|پرڏيهي آفيس|گهرو وزارت|اي سي سي|پي ٽي اي|اين ڊي ايم اي"),
    "ps": phrase("ps", "وزيراعظم|وفاقي|وفاق|سپريم کورټ|آئيني عدالت|قامي اسمبلۍ|قامي اسمبلي|قومي اسمبلي|سينيټ|سينېټ|پارليمان|پارليمان~|پارليمنټ|صدر مملکت|صدر زرداري|آصف علي زرداري|"
                 "اليکشن کميشن|آئي اېم اېف|آئي ايم ايف|آئي اېم ايف|اوګرا|نيپرا|نادرا|ايف بي آر|سټيټ بينک|سټاک|پيټرول~|پټرول~|پيټروليم|ډيزل~|فيلډ مارشل|فيلډمارشل|"
                 "آرمي چيف|پاک فوج|آئي اېس پي آر|آئي ايس پي آر|کور کمانډرز|کورکمانډرز|ټول ملک|په ملک|د ملک|ملک ګير|پاسپورټ|حج|خارجه دفتر|خارجه وزارت|دفتر خارجه|چيف جسټس پاکستان"),
}
# What speaks of the whole country less clearly: a party, a politician, the word Pakistan.
PERHAPS = {
    "sd": phrase("sd", "سينيٽر|ڊالر|پي ٽي آءِ|پي ٽي آئي|تحريڪ انصاف|باني پي ٽي آءِ|عمران خان|شهباز شريف|اسحاق ڊار|خواجا آصف|خواجه آصف|محسن نقوي|عطا تارڙ|نواز شريف|"
                 "مولانا فضل الرحمان|بلاول|بلاول ڀٽو|ملڪي|قومي|آئين|پاڪستان|پاڪستان~|پاڪستاني|نيب|ايف آءِ اي|بجيٽ|پي آءِ اي|پي سي بي|ن ليگ|اوورسيز"),
    "ps": phrase("ps", "ډالر~|پي ټي آئي|تحريک انصاف|عمران خان|شهباز شريف|شهبازشريف|اسحاق ډار|خواجه آصف|محسن نقوي|عطا تارړ|عطا الله تارړ|نواز شريف|قامي|پاکستان|پاکستان~|پاکستاني|نيب"),
}
FOREIGN = {  # beside the names of places abroad
    "ps": phrase("ps", "افغان|افغاني|هندي|بهارتي|ايراني|امريکايي|امريکي|آمريکي|اسرائيلي|اسرائيل|روسي|چيني|برطانوي|ټرمپ|ترمپ|ټرمپ~|طالبان|طالبانو|طالبان~|حماس|مودي|نيټو|عرب"),
}
# Who governs a province, by the area. A decision or statement of theirs is about it.
RULERS = {
    "sd": {"PAK.005": phrase("sd", "سنڌ حڪومت|سنڌ سرڪار|سنڌ ڪابينا|سنڌ اسيمبلي|سنڌ هاءِ ڪورٽ|سنڌ پوليس|گورنر سنڌ|سنڌ جي وڏي وزير|سنڌ جو وڏو وزير|مراد علي شاهه|مراد شاهه|شرجيل ميمڻ|"
                                   "شرجيل انعام ميمڻ|سنڌ جي گورنر|ناصر حسين شاهه|ضياءُ الحسن لنجار|ضيا لنجار"),
           "PAK.004": phrase("sd", "پنجاب حڪومت|پنجاب سرڪار|پنجاب ڪابينا|پنجاب اسيمبلي|مريم نواز|لاهور هاءِ ڪورٽ|گورنر پنجاب|پنجاب پوليس"),
           "PAK.003": phrase("sd", "خيبرپختونخوا حڪومت|خيبر پختونخوا حڪومت|ڪي پي حڪومت|سهيل آفريدي|فيصل ڪريم ڪنڊي|پشاور هاءِ ڪورٽ|ڪي پي پوليس"),
           "PAK.001": phrase("sd", "بلوچستان حڪومت|بلوچستان ڪابينا|بلوچستان اسيمبلي|سرفراز بگٽي|بلوچستان هاءِ ڪورٽ")},
    "ps": {"PAK.003": phrase("ps", "خيبر پښتونخوا حکومت|خېبر پښتونخوا حکومت|خېبر پښتونخوا کابينه|فيصل کريم کنډي|سهيل آفريدي|پېښور هائيکورټ|پيښور هائيکورټ|پېښور هائي کورټ|پيښور هائي کورټ|صوبائي حکومت|علي امين ګنډاپور"),
           "PAK.004": phrase("ps", "پنجاب حکومت|مريم نواز|لاهور هائيکورټ"),
           "PAK.005": phrase("ps", "سندهـ حکومت|مراد علي شاه"),
           "PAK.001": phrase("ps", "بلوچستان حکومت|سرفراز بګټي")},
}


# The Event types that can be a matter of the whole country. The others happen somewhere, whoever speaks of them.
# Politics only in Sindhi: in Pashto it was right in no more than 17 of 28.
_ALSO = {"economy-and-development", "public-services", "courts-and-accountability", "health", "education", "environment"}
WIDE = {"sd": _ALSO | {"politics-and-governance"}, "ps": _ALSO}
PRICED = {"economy-and-development", "public-services"}  # so often national that less will do
# Those that a paper's bureau reports from its own province, so that its dateline tells the area where nothing else does.
# Not in Pashto: all 7 that were read said Islamabad, and all were wrong.
NEAR = {"sd": {"courts-and-accountability", "crime", "accident", "protest-and-unrest", "politics-and-governance", "public-services", "education"}, "ps": set()}


def plain(text):
    """On one line, without what the folded text would get wrong: 'four provinces' would read as 'Chinese', and 1.2 as two sentences."""
    return re.sub(r"(?<=\d)\.(?=\d)", "", re.sub(r"(?<!\S)چئن(?:ي|ن)(?= )", "4", " ".join(text.split())))


class Part:
    """The headline, a sentence or what comes later: its folded words, the areas it names, and those where something happens."""

    def __init__(self, names, text, around):
        tokens = TOKEN.findall(fold(names.lang, text))
        found = names.find(tokens, around)
        self.text = " ".join(tokens)
        # Courts, teams and other bodies serve more than the place they are called after.
        self.areas = [m.area for m in found if not tokens[m.end:m.end + 1] or tokens[m.end] not in names.words.body]
        self.scenes = {m.area for m in names.mark(tokens, found) if m.there}


class Looser:
    def __init__(self, names):
        """names: the strict rule's Names, for its names, its map and its reading of an opening."""
        self.names, self.lang = names, names.lang
        self.country, self.perhaps = COUNTRY[self.lang], PERHAPS[self.lang]
        self.rulers, self.wide, self.near = RULERS[self.lang], WIDE[self.lang], NEAR[self.lang]
        self.foreign = names.about.get("abroad") or FOREIGN[self.lang]

    def place(self, source, title, body, event):
        return self.explain(source, title, body, event)[0]

    def explain(self, source, title, body, event):
        """(area, "PAKISTAN_WIDE" or None, which rule said so). event: the Article's Event type."""
        n = self.names
        title, body = plain(title), plain(body or "")
        if body.startswith(title):  # on one line with the text, where the strict rule leaves it
            body = body[len(title):]
        lead, datelines = n.opening(title, body)
        around = n.around(title, lead)
        head, *read = [Part(n, text, around) for text in [title, *(s for s in SENTENCE.split(lead) if s.strip())]]
        first = read[0] if read else Part(n, "", ())
        later = Part(n, body[body.find(lead) + len(lead):][:REST], around)
        local = [d for d in datelines if n.local(d)]
        votes = self.votes(head, first, read[1:], later, local)
        area = self.most(votes)
        small = [any(n.level(a) > 1 for a in part.areas) for part in (head, first)]
        named = small[0] or any(n.level(a) and a != ISLAMABAD for a in head.areas)
        there = "OUT" in datelines or "OUT" in head.scenes
        abroad = [bool("OUT" in part.areas or self.foreign.search(part.text)) for part in (head, first)]
        if there or abroad[0] or abroad[1] and not named:
            if small[0] and area and "OUT" not in datelines and (not there or any(n.within(a, area) for a in head.scenes)):
                return area, "area, abroad named"
            return None, "abroad"  # diplomacy too: whether it is Pakistan's or happened elsewhere, readers don't agree
        rules = [self.ruler(part.text) for part in (head, first)]
        if rules[0] and rules[0][1] == 0:  # the headline starts with it
            return rules[0][0], "ruler, headline"
        if named and area and self.weight(votes[:1], area):
            ruler = next((r[0] for r in rules if r), None)
            if ruler and n.within(area, ruler) and any(n.within(area, b) for b in BUREAUS):  # its seat, not the place
                return ruler, "ruler, at its seat"
            return area, "area, headline"
        if rules[0]:
            return rules[0][0], "ruler, headline"
        if named:
            if local and not small[0] and all(n.within(local[0], a) for a in head.areas if a != ISLAMABAD):
                return self.district(local[0]), "area, own dateline"
            return None, "several areas"
        if area and local and n.within(area, local[0]):
            return area, "area, own dateline"
        if event in self.wide and self.country.search(head.text):
            return NATIONAL, "country, headline"
        if rules[1]:
            return rules[1][0], "ruler, text"
        if area and n.level(area) > 1 and small[1] and self.weight(votes[1:2], area):
            return area, "area, first sentence"
        if event in PRICED and self.perhaps.search(head.text):
            return NATIONAL, "perhaps, headline"
        if ISLAMABAD in head.areas:
            return ISLAMABAD, "islamabad, headline"
        if event in self.wide and self.country.search(first.text):
            return NATIONAL, "country, text"
        if area and self.weight(votes[1:2], area):
            return area, "province, first sentence"
        if area:
            return area, "area, text"
        if ISLAMABAD in first.areas:
            return ISLAMABAD, "islamabad, text"
        desks = {self.province(d) for d in datelines if d != "OUT"}
        if len(desks) == 1:
            desk = desks.pop()
            if desk == ISLAMABAD and event in self.wide & (PRICED | {"politics-and-governance"}):
                return NATIONAL, "desk, islamabad"
            if event in self.near:
                return desk, "desk, province"
        return None, "nothing"

    def ruler(self, text):
        """(the province whose government or court is named first, where), or None."""
        found = [(m.start(), area) for area, who in self.rulers.items() if (m := who.search(text))]
        return min(found)[::-1] if found else None

    def district(self, area):
        return self.names.units[area]["parent"] if self.names.level(area) > 3 else area

    def province(self, area):
        while self.names.level(area) > 1:
            area = self.names.units[area]["parent"]
        return area if self.names.level(area) else None

    def votes(self, head, first, more, later, local):
        """What each part of the text gives each area, the headline's first."""
        parts = [(HEADLINE, head.areas), (FIRST, first.areas), (OPENING, [a for part in more for a in part.areas]), (LATER, later.areas), (DATELINE, local)]
        out = []
        for worth, found in parts:
            votes = {}
            for area in found:
                if area not in ("OUT", ISLAMABAD):
                    votes[area] = min(votes.get(area, 0) + worth, LATER_MOST if worth == LATER else 2 * worth)
            out.append(votes)
        return out

    def weight(self, votes, area):
        return sum(v for part in votes for a, v in part.items() if self.names.within(a, area))

    def most(self, votes):
        """The smallest area, a district at most, that has most of the votes at every step down to it."""
        area = None
        for level in (1, 2, 3):
            inner = {}
            for part in votes:
                for a, v in part.items():
                    if self.names.level(a) >= level and (area is None or self.names.within(a, area)):
                        while self.names.level(a) > level:
                            a = self.names.units[a]["parent"]
                        inner[a] = inner.get(a, 0) + v
            best = max(sorted(inner), key=inner.get, default=None)
            if best is None or inner[best] < NAMED or inner[best] < SHARE * sum(inner.values()):
                break
            area = best
        return area
