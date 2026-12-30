"""Which tehsil an English or Urdu Article names beyond doubt as the place of its news.

Only names and the words around them, no model. The opening must name it where it stands for a place: "in Lachi", "the Lachi area",
"لاچی کے علاقے میں". It doesn't in "Lachi Road", "a resident of Lachi" or "Lachi, Thall and Hangu", nor where Lachi is only the seat of
something: "Lachi police", "shifted to a hospital in Lachi". And the whole text may name no other place, except in such a role. A name
that no independent source has ("unconfirmed") proves nothing, but speaks against other tehsils as any name does. What a name can mean
and what it needs beside it comes from tools/gazetteer/build_tehsil_names.py. Where the place model is sure of the same tehsil, a mere
seat or another place in the text can be enough, see Article.doubts(). Whoever changes a rule or a word here should rather lose Articles
than place one wrongly, and raises evidence.PROOF.
"""
import json
import re

from . import candidates
from .names import ISLAMABAD
from .placement import within
from .resolve import JOINED, MARK
from .textnorm import fold_phrase, fold_token, paragraphs, sentence_spans, word_spans

DIVISION, DISTRICT, TEHSIL = 2, 3, 4
OPENING = 400, 700  # the headline and the first paragraph, of which at least and at most so many characters
MANY = 3  # an Article that proves more tehsils than this is a round-up of news
AND = re.compile(r"\b(?:and|or)\b|&|اور|یا", re.I)
STRETCH = re.compile(r"\s*(?:to|سے|تا)\s*", re.I)  # "from Lachi to Kohat"
NEXT = re.compile(r" (\w+)")
DATELINE = re.compile(r"\s*(?:[:؛]|[-–—]\s|\(|/\s*\w+\s*[:(])")  # after a name that opens a paragraph


def words(text):
    return frozenset(fold_phrase(w) for w in text.split())


def any_of(*lists):
    """A pattern that finds any of these words and phrases, which are divided by commas, in folded text."""
    return re.compile(r"(?<!\S)(?:" + "|".join(fold_phrase(w) for some in lists for w in some.split(",")) + r")(?!\S)")


class English:
    """What the words around a name say. use.before and use.after hold the words beside it up to a punctuation mark, nearest first."""
    levels = {**dict.fromkeys(words("tehsil tehsils taluka taluqa subdivision"), TEHSIL), "district": DISTRICT, "division": DIVISION}
    at = words("in at near outside around inside of from to")
    area = words("area areas police town city village locality bypass sector block region limits suburbs jurisdiction colony phase goth "
                 "valley")
    market = words("bazaar bazar chowk chungi")
    building = words("road highway expressway motorway interchange university hospital college school express club cricket textile textiles "
                     "mills bank foundation trust institute academy stadium gymkhana airport cement sugar fort museum jail barrage dam canal")
    new = words("new naya nai")
    # Capitalised words that may stand beside a name without being part of it: "Deputy Commissioner Kohat", "Lachi Police".
    title = words("the in at near of and to from for by on with outside around between via tehsil tehsils taluka district division city town "
                  "village area police bazaar bazar cantt bypass press bar dc dpo ac thq dhq sho ssp sp asp dsp commissioner upper lower "
                  "valley is was has will after as while where when province colony phase block sector s road chowk union municipal committee "
                  "assistant deputy local rescue station")
    home = re.compile(r"(?:(?:residents?|natives?|inhabitants?) of|\br/o|belong(?:s|ing|ed)? to|hail(?:s|ing|ed)? from) (?:[\w'’.-]+[ ,]+){0,4}$", re.I)
    home_after = None
    route = re.compile(r"motorway|\bM-?\d+\b|highway|toll plaza|\btrains?\b", re.I)
    many = re.compile(r"\bacross (?:the )?(?:city|province|district|country)\b|"
                      r"\b(?:various|different|several|many) (?:areas|parts|localities|cities|districts|police stations)\b", re.I)
    # What makes a name the mere seat of something. Where people are taken counts anywhere before the name in its sentence. The police
    # and the offices count within so many words before it (near). Both count within so many words after it.
    taken_to = any_of(
        "hospital,hospitals,clinic,clinics,dispensary,infirmary,ward,wards,icu,trauma,emergency,dhq,thq,rhc,bhu,health,medical,medics,medico,"
        "doctor,doctors,physician,physicians,surgeon,surgeons,nurse,nurses,paramedics,mortuary,morgue,autopsy,post mortem,postmortem,first aid,"
        "treatment,treated,admitted,ambulance,ambulances,succumbed,pronounced dead,declared dead",
        "court,courts,judge,judges,magistrate,magistrates,bench,tribunal,atc,judicial,judiciary,sessions,katchery,kutchery,kachehri,bar,lawyer,"
        "lawyers,advocate,advocates,prosecutor,prosecution,hearing,hearings,trial,trials,jail,jails,prison,prisons,inmates,prisoners,remand,"
        "remanded,bail,sentenced,convicted,verdict",
        "shifted,shifting,moved to,taken to,brought to,sent to,carried to,rushed,referred,transferred,transported,flown,airlifted,driven,"
        "evacuated,handed over,produced,presented,appeared before,escorted")
    offices = any_of(
        "police,policeman,policemen,cop,cops,constable,constables,inspector,asi,sho,shos,sdpo,dsp,ssp,sp,asp,dpo,rpo,cpo,dig,igp,ctd,cia,levies,"
        "rangers,station house,thana,lock up,lockup,custody",
        "office,offices,officer,officers,official,officials,authorities,commissioner,dc,ac,adc,tehsildar,patwari,registrar,administrator,"
        "administration,municipal,tma,council,committee,chairman,nazim,mayor,department,directorate,director,secretary,headquarters,secretariat,"
        "spokesman,spokesperson,spokeswoman,press club,grid station,sdo,xen")
    near = 6, 4
    # Who told it says nothing about the place: "Police said the fire broke out in Lachi".
    told = re.compile(r"\b(?:according to|as per)(?: \w+){0,5}? (?:police|officials?|officers?|sources|reports?|spokes\w+|statement|"
                      r"rescue(?: 1122)?|fir)(?: sources| officials?| spokes\w+)?\b|"
                      r"\b(?:\w+ ){0,3}?(?:police|officials?|officers?|sources|spokes\w+|rescuers|rescue 1122|locals|witnesses) "
                      r"(?:said|say|says|added|confirmed|stated|claimed)(?: on \w+)?(?: that)?\b")

    def level(self, use):
        """The word for a level that touches the name: 'Lachi tehsil', 'district Kohat'."""
        return max((self.levels.get(w, 0) for w in use.before[:1] + use.after[:1]), default=0)

    def holds_a_tehsil(self, use):
        return False  # the app reads "Kohat's Lachi tehsil" as it should

    def spot(self, use):
        """'the Lachi area': surely a place."""
        return bool(use.after) and use.after[0] in self.area

    def there(self, use):
        """'in the town of Lachi', "Lachi's", 'Lachi: ...'"""
        before = [w for w in use.before if w not in self.area | self.market and w not in ("the", "s")]
        return bool(before) and before[0] in self.at or re.match(r"['’]s\b|\s*[-–—:]", use.rest) is not None


class Urdu:
    levels = {**dict.fromkeys(words("تحصیل تعلقہ تعلقه"), TEHSIL), "ضلع": DISTRICT, "ڈویژن": DIVISION}
    at = words("میں پولیس شہر پر سے")
    of = words("کی کے کا")
    area = words("علاقے علاقہ قریب مقام گاؤں نواح نواحی حدود مضافات مضافاتی بلاک سیکٹر")
    area_before = words("تھانہ گاؤں علاقہ علاقے شہر قصبہ موضع نواحی")
    market = words("بازار چوک چونگی")
    # The roads, squares and trains of resolver_config.json count as well. A town's own hospital is there, but proves no tehsil.
    building = words("یونیورسٹی ہسپتال اسپتال کالج سکول اسکول کلب بینک فاؤنڈیشن اسٹیڈیم ایئرپورٹ موٹروے جیل ڈیم بیراج نہر انٹرچینج ٹول")
    new = words("نیا نئی نیو نارتھ ساؤتھ")
    title = None  # no capitals to go by
    # An address may be long: "سکنہ چک نمبر 60 جنوبی تحصیل سلانوالی". It ends at "کو", "نے" and the like.
    home = re.compile(r"(?:سکنہ|ساکن|رہائشی(?! علاق)|تعلق(?! رکھ)) (?:(?!(?:نے|کو|میں|سے|پر|اور|نہیں) )[^\s،,۔.]+ ){0,6}$")
    home_after = re.compile(r"\s*(?:کے|کا|کی|سے)?\s*(?:رہائش|تعلق|مکین)")
    route = re.compile(r"موٹر ?وے|\bایم ?(?:(?:ون|ٹو|تھری|فور|فائیو|الیون)\b|\d)|\bM-?\d+\b|شاہراہ|ٹول پلازہ|\bٹرین(?:وں|یں)?\b", re.I)
    many = re.compile("مختلف (?:علاقوں|شہروں|اضلاع)|(?:ملک|شہر|ضلع|صوبے|صوبہ) بھر|(?:کئی|متعدد) علاقوں")
    taken_to = any_of(
        "ہسپتال,ہسپتالوں,اسپتال,اسپتالوں,کلینک,ڈسپنسری,ڈاکٹر,ڈاکٹرز,ڈاکٹروں,نرس,نرسوں,سرجن,وارڈ,ایمرجنسی,ٹراما,ٹی ایچ کیو,ڈی ایچ کیو,مرکز صحت,"
        "محکمہ صحت,طبی,زیر علاج,علاج,پوسٹ مارٹم,مردہ خانہ,مردہ خانے,ایمبولینس,دم توڑ,جان کی بازی",
        "عدالت,عدالتوں,عدالتی,جج,ججز,مجسٹریٹ,سیشن,کچہری,بار,وکیل,وکلاء,وکلا,ایڈووکیٹ,جیل,قیدی,قیدیوں,ریمانڈ,ضمانت,سزا,سماعت,پیشی",
        "منتقل,ریفر,لایا,لائے,لائی,لے جایا,پہنچایا,پیش کیا,پیش کر,بھیج,بھجوا")
    offices = any_of(
        "پولیس,تھانہ,تھانے,تھانوں,ایس ایچ او,ڈی ایس پی,ایس پی,ایس ایس پی,ڈی پی او,سی پی او,آر پی او,اے ایس پی,اے ایس آئی,انسپکٹر,سب انسپکٹر,"
        "کانسٹیبل,اہلکار,اہلکاروں,حوالات,سی سی ڈی,سی ٹی ڈی,لیویز,رینجرز",
        "دفتر,دفاتر,آفس,افسر,افسران,آفیسر,کمشنر,ڈی سی,اے سی,تحصیلدار,پٹواری,انتظامیہ,بلدیہ,میونسپل,کمیٹی,کونسل,چیئرمین,ناظم,میئر,محکمہ,"
        "ڈائریکٹر,سیکرٹری,سیکریٹری,ہیڈ کوارٹر,ہیڈکوارٹر,ہیڈکوارٹرز,ترجمان,گرڈ سٹیشن,گرڈ اسٹیشن,پریس کلب,ایس ڈی او,ایکسین,حکام")
    near = 5, 6
    told = re.compile(r"(?:\S+ ){0,3}(?:" + "|".join(map(fold_phrase, (
        "کے مطابق", "کا کہنا ہے کہ", "کا کہنا تھا کہ", "نے بتایا کہ", "نے بتایا ہے کہ", "نے کہا کہ"))) + r")(?!\S)")

    def level(self, use):
        """'تحصیل لاچی', 'ضلع کوہاٹ', but 'کوہاٹ ڈویژن'. The other two after a name belong to the next: 'لاچی ضلع کوہاٹ'."""
        after = [w for w in use.after[:1] if self.levels.get(w) == DIVISION]
        return max((self.levels.get(w, 0) for w in use.before[:1] + after), default=0)

    def holds_a_tehsil(self, use):
        """'کوہاٹ کی تحصیل لاچی', where Kohat is the district."""
        return len(use.after) > 2 and use.after[0] in self.of and self.levels.get(use.after[1]) == TEHSIL

    def spot(self, use):
        """'لاچی کے نواحی علاقے', 'تھانہ لاچی'"""
        return not self.area.isdisjoint(use.after) or bool(use.before) and use.before[0] in self.area_before

    def there(self, use):
        """'لاچی میں', 'لاچی پولیس'"""
        return bool(use.after) and use.after[0] in self.at | self.market


LANGUAGES = {"en": English(), "ur": Urdu()}
LEVELS = {**English.levels, **Urdu.levels}


class Tehsils:
    """The names that can prove a tehsil, and what every name of the place list can mean beside them."""

    def __init__(self, gaz, cfg, path):
        self.gaz, self.cfg, self.units = gaz, cfg, gaz.units
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.names = {name: entries for names in data["names"].values() for name, entries in names.items()}
        self.district_names, self.moved = data["districts"], data["moved_to"]
        if gone := {entry["tehsil"] for entries in self.names.values() for entry in entries} - self.units.keys():
            raise SystemExit(f"{path} names tehsils that aren't on the map: {sorted(gone)[:5]}")
        self.keys = self.names.keys() | {key for key in gaz.keys if not self.has_level_word(key)}
        self.longest = max(len(key.split()) for key in self.keys)

    def has_level_word(self, key):
        """'kalat tehsil' is a name of its own in the place list. Here it is Kalat and the word beside it, if that can mean the same."""
        first, _, name_after = key.partition(" ")
        name_before, _, last = key.rpartition(" ")
        return any(word in LEVELS and (self.is_new_district(name) or self.listed(key, "admin", "pk_town", "pk_village") <= self.areas(name))
                   for word, name in ((first, name_after), (last, name_before)))

    def is_new_district(self, name):
        """Whether a tehsil of this name has become a district that isn't on our map."""
        return any("became" in entry for entry in self.names.get(name, ()))

    def listed(self, name, *kinds):
        return {c["id"] for c in self.gaz.candidates(name) if c["kind"] in kinds and c["id"] in self.units}

    def larger(self, name, level=0):
        """The districts, divisions and provinces of this name. The word for a level beside it leaves only that level."""
        if level == TEHSIL or self.is_new_district(name):  # the place list still takes its name for the district that it was in
            return set()
        found = {a for a in self.listed(name, "admin") if self.units[a]["level"] < TEHSIL}
        if name in self.district_names:
            found.add(self.district_names[name])
        return {a for a in found if self.units[a]["level"] == level} or found

    def areas(self, name):
        """The areas that a name can lead to: those that bear it or hold a town of this name, or else a village."""
        ours = {entry["tehsil"] for entry in self.names.get(name, ())} | ({self.district_names[name]} if name in self.district_names else set())
        return self.listed(name, "admin", "pk_town") | ours or self.listed(name, "pk_village")

    def inside(self, tehsil, area):
        """Whether a tehsil lies in an area, on our map or since it was moved to another district."""
        return within(self.units, tehsil, area) or area == self.moved.get(tehsil)

    def scan(self, text):
        """The words of a text, where they stand, how far one can read on from each without a mark, and the names in it, the
        longest first: [(first word, word after the last, name)]."""
        spans = word_spans(text)
        tokens, found, i = [fold_token(text[a:b]) for a, b in spans], [], 0
        runs = [1] * len(tokens)
        for k in range(len(tokens) - 2, -1, -1):
            gap = text[spans[k][1]:spans[k + 1][0]]
            if not MARK.search(gap) or len(tokens[k]) == 1 and gap.strip() in (".", "۔"):  # "D. I. Khan"
                runs[k] += runs[k + 1]
        while i < len(tokens):
            for j in range(i + min(self.longest, runs[i]), i, -1):
                if (name := " ".join(tokens[i:j])) in self.keys:
                    found.append((i, j, name))
                    break
            else:
                j = i + 1
            i = j
        return tokens, spans, runs, found

    def proven(self, lang, title, body, dateline="", sure=None, enough=()):
        """The tehsil that the text proves, or None. dateline: what was cut off before the text. sure: the tehsil that the place
        model is sure of. For that one the doubts in enough don't matter, see Article.doubts()."""
        tehsil, doubts = Article(self, LANGUAGES[lang], title, body, dateline).doubts()
        return tehsil if not doubts or tehsil == sure and doubts <= set(enough) else None


class Use:
    """One name in the headline or the text, and what stands around it.

    headline: whether it stands there. start, end: its first letter and the one after its last. sentence: where its sentence starts
    and ends. before, after: up to four words beside it, but none on the other side of a punctuation mark, the nearest first. rest:
    the 40 letters after it. level: of the word "tehsil" or "district" beside it, or 0. larger: the districts, divisions and
    provinces of this name. For a name that can prove a tehsil also joined: the names before and after it, each with what stands
    between. row: the same for all names in a row with it, itself among them. not_there: why it doesn't stand for the place of the
    news here, or None.
    """
    __slots__ = ("name", "headline", "start", "end", "sentence", "before", "after", "rest", "level", "larger", "joined", "row", "not_there")

    def __repr__(self):
        return f"{self.name}@{'headline' if self.headline else self.start}"


class Article:
    """One Article as the rule reads it."""

    def __init__(self, names, words, title, body, dateline):
        self.names, self.words, self.title, self.body = names, words, title, body
        self.uses = self.read(title, True) + self.read(body, False)
        self.written_in = {area for use in self.read(dateline, False) for area in use.larger}

    def read(self, text, headline):
        """The names in a text, in order, except those of a building or a road: 'Lachi Hospital', 'Kohat Road'."""
        tokens, spans, runs, found = self.names.scan(text)
        if any(ch.isupper() for ch in text):  # "a diplo-matic row" doesn't name Diplo; without any capitals nobody can tell
            found = [(i, j, name) for i, j, name in found if not text[spans[i][0]:spans[j - 1][1]].islower()]
        no_place = self.words.building | self.names.gaz.org
        rows = self.rows(text, spans, found)
        sentences, paragraph_starts = sentence_spans(text), [a for a, _ in paragraphs(text)]
        out = []
        for n, (i, j, name) in enumerate(found):
            use, end = Use(), spans[j - 1][1]
            use.name, use.headline, use.start, use.end = name, headline, spans[i][0], end
            use.before = [tokens[k] for k in range(i - 1, max(i - 5, -1), -1) if runs[k] > i - k]
            use.after, use.rest = tokens[j:min(j + 4, j - 1 + runs[j - 1])], text[end:end + 40]
            if use.after and (use.after[0] in no_place or " ".join(use.after[:2]) in no_place):
                continue
            use.level = self.words.level(use)
            use.larger = self.names.larger(name, use.level)
            use.sentence = next(((a, b) for a, b in sentences if a <= use.start < b), (0, len(text)))
            use.not_there = None
            out.append(use)
            if name in self.names.names:
                use.row = rows[n]
                use.joined = [(found[k][2], text[spans[found[k][1] - 1][1]:use.start] if k < n else text[end:spans[found[k][0]][0]])
                              for k in (n - 1, n + 1) if 0 <= k < len(found)]
                if self.is_dateline(use, text, paragraph_starts):
                    use.not_there = "a dateline"
                elif self.part_of_longer_name(text, tokens, spans, i, j):
                    use.not_there = "part of a longer name"
                else:
                    use.not_there = self.not_there(use, text)
        return out

    @staticmethod
    def rows(text, spans, found):
        """For each name the names that follow one another with it: [(name, what stands before it)]."""
        out = []
        for n, (i, _, name) in enumerate(found):
            gap = text[spans[found[n - 1][1] - 1][1]:spans[i][0]] if n else ""
            if out and len(gap) <= 8 and JOINED.fullmatch(gap):
                out[-1].append((name, gap))
                out.append(out[-1])
            else:
                out.append([(name, "")])
        return out

    def part_of_longer_name(self, text, tokens, spans, i, j):
        """Shahpur in 'Shahpur Kanjran', Patan in 'Ganga Wala Patan'."""
        words, names = self.words, self.names
        if i and tokens[i - 1] in words.new:
            return True
        if words.title is None or not text[spans[i][0]].isupper() or sum(w[:1].isupper() for w in text.split()) > 0.6 * len(text.split()):
            return False  # in a headline all in capitals they say nothing

        def own_name(k):  # a word with a capital that isn't a title or the next place: "Lachi Kohat"
            return text[spans[k][0]].isupper() and tokens[k] not in words.title and tokens[k] not in names.names and not names.larger(tokens[k])

        if i and text[spans[i - 1][1]:spans[i][0]] in (" ", "-") and own_name(i - 1):
            if text[:spans[i - 1][0]].rstrip()[-1:] not in ("", ".", "!", "?"):  # every sentence opens with a capital
                return True
        gap = text[spans[j - 1][1]:spans[j][0]] if j < len(tokens) else ""
        return gap == "-" or gap == " " and own_name(j)

    def surely_in_a_longer_name(self, use, text):
        """The same for a name that speaks against the tehsil, where doubt counts the other way: 'Lahore Qalandars'."""
        if self.words.title is None:
            return False
        if "-" in (text[max(0, use.start - 1)], use.rest[:1]):
            return True
        word = NEXT.match(use.rest)
        return bool(word) and word[1][0].isupper() and (key := fold_token(word[1])) not in self.words.title and not self.names.areas(key)

    @staticmethod
    def is_dateline(use, text, paragraph_starts):
        opened = max((a for a in paragraph_starts if a <= use.start), default=0)
        return not use.headline and not text[opened:use.start].strip(" \"“‘'(") and DATELINE.match(use.rest) is not None

    def is_home(self, use, text):
        words = self.words
        return words.home.search(text[use.sentence[0]:use.start]) or words.home_after and words.home_after.match(use.rest)

    def seat(self, use, text, anywhere):
        """What the name may only be the seat of: "office" for the police or an office, "taken" for a hospital, a court or where
        somebody was taken, or None. anywhere: whether that somebody was taken there may stand anywhere before the name in its
        sentence, or only near it."""
        words, (a, b) = self.words, use.sentence
        if use.after and words.offices.search(use.after[0]):  # "Lachi police said": who told it, and their seat all the same
            return "office"
        before, after = (words.told.sub(" ", fold_phrase(part)).split() for part in (text[a:use.start], text[use.end:b]))
        near, after = " ".join(before[-words.near[0]:]), " ".join(after[:words.near[1]])
        if any(map(words.taken_to.search, (" ".join(before) if anywhere else near, after))):
            return "taken"
        return "office" if any(map(words.offices.search, (near, after))) else None

    def not_there(self, use, text):
        """Why the name doesn't stand for the place of the news here, or None."""
        words = self.words
        if self.is_home(use, text):
            return "somebody's home"
        if words.route.search(text[slice(*use.sentence)]) and use.level != TEHSIL:
            return "a road or railway"
        if any(STRETCH.fullmatch(gap) for _, gap in use.joined):
            return "a stretch"
        if not use.headline and not self.is_place(use):
            return "nothing says that it is a place"

    def is_place(self, use):
        return use.level == TEHSIL or self.words.spot(use) or self.words.there(use)

    def proof(self, use):
        """The tehsil that a name proves where it stands, or None."""
        entries, found = self.names.names.get(use.name, ()), []
        if use.not_there:
            return None
        for entry in entries:
            tehsil = entry["tehsil"]
            said = use.level == TEHSIL or use.level == DISTRICT and entry.get("became") == "same"
            if use.level and not said:  # "Kohat district" isn't Kohat tehsil
                continue
            own, other = self.districts_named(tehsil, use)
            own = own or use.level == DISTRICT  # "Talagang district" is the new district, on the same ground
            if (self.enough(entry, len(entries) > 1, use, said, own, other) and (own or not self.other_area_beside(tehsil, use))
                    and not self.in_a_list(tehsil, use)):
                found.append(tehsil)
        return found[0] if len(found) == 1 else None

    def enough(self, entry, several, use, said, own, other):
        """Whether the name has beside it what it needs."""
        if entry["needs"] == "tehsil" and not said:
            return False
        if several or entry["needs"] == "district" and entry["shared"] == "town":
            return own and not other
        if use.after and use.after[0] in self.words.market:  # Bhawana Bazaar is in Faisalabad, far from Bhawana
            return own
        return own or said or not (entry["needs"] == "district" and entry.get("unsure")) or self.words.spot(use)

    def districts_named(self, tehsil, use):
        """Whether another name in the text is the tehsil's district, and whether one is another district. A dateline can say
        which district is meant. It never counts against a tehsil, because it is only where the report was written."""
        mine = {self.names.units[tehsil]["parent"], self.names.moved.get(tehsil)}
        named = [u.larger for u in self.uses if u.name != use.name]
        return (any(mine & areas for areas in [*named, self.written_in]),
                any(self.names.units[a]["level"] == DISTRICT for areas in named if not mine & areas for a in areas))

    def other_area_beside(self, tehsil, use):
        """'the Quaidabad area of Karachi': the sentence names a larger area that the tehsil isn't in."""
        beside = [u for u in self.uses if (u.headline, u.sentence) == (use.headline, use.sentence) and u.name != use.name]
        return any(not self.names.inside(tehsil, area) for u in beside for area in u.larger)

    def in_a_list(self, tehsil, use):
        """'Lachi, Thall and Hangu', but not 'Lachi, Kohat'. Three in a row are always one, except in an address: 'Lachi, Kohat,
        Khyber Pakhtunkhwa'."""
        if len(use.row) > 2 and (any(AND.search(gap) for _, gap in use.row) or not self.an_address([name for name, _ in use.row])):
            return True
        for name, gap in use.joined:
            areas = self.names.areas(name) if len(gap) <= 8 and JOINED.fullmatch(gap) else ()
            if areas and not any(self.names.inside(tehsil, a) for a in areas):
                return True
        return False

    def an_address(self, row):
        """Whether each name can lie in the next one, or each in the one before."""
        areas = [self.names.areas(name) for name in row]

        def nested(inner, outer):
            return any(a != b and self.names.inside(a, b) for a in inner for b in outer)
        return all(map(nested, areas, areas[1:])) or all(map(nested, areas[1:], areas))

    def doubts(self):
        """The one tehsil that the opening names as a place by a confirmed name, or None, and what keeps the text from proving
        it: "office" or "taken" if it is only the seat of such, and "place" if the text names another place, of which the police
        or an office is one too where the tehsil itself has no more than that."""
        proofs = [(use, tehsil) for use in self.uses if (tehsil := self.proof(use))]
        first = next((b for _, b in paragraphs(self.body)), 0)
        end = max(OPENING[0], min(first, OPENING[1]))
        opening = [use for use in self.uses if use.headline or use.start <= end]
        tehsils = {tehsil for use, tehsil in proofs if use in opening}
        if len(tehsils) != 1:
            return None, set()
        tehsil = tehsils.pop()
        round_up = len({t for _, t in proofs}) > MANY or self.words.many.search(f"{self.title} {self.body[:OPENING[0]]}")
        seats = {self.seat(use, self.title if use.headline else self.body, anywhere=True)
                 for use, _ in proofs if use in opening and self.confirmed(use, tehsil)}
        if round_up or not seats or any(self.may_be_elsewhere(use, tehsil) for use in opening):
            return None, set()
        seat = None if None in seats else "office" if "office" in seats else "taken"
        return tehsil, {seat, self.other_place(tehsil, offices=bool(seat)) and "place"} - {None}

    def confirmed(self, use, tehsil):
        """Whether an independent source has this name for the tehsil."""
        return any(entry["tehsil"] == tehsil and not entry.get("unconfirmed") for entry in self.names.names[use.name])

    def may_be_elsewhere(self, use, tehsil):
        """Whether a name stands for a town that we know only elsewhere. Without its district it proves nothing, since other towns
        have the name too, but wherever this one lies, it is a second place."""
        entries = self.names.names.get(use.name, ())
        return bool(entries) and not use.not_there and all(
            entry["tehsil"] != tehsil and (entry["needs"], entry["shared"]) == ("district", "town")
            and not (entry.get("unsure") or entry.get("word")) for entry in entries)

    def other_place(self, tehsil, offices=False):
        """The name of a place in Pakistan outside the tehsil that the headline or the text names, or None. offices: whether the
        seat of the police or an office is one too, as beside "Lachi police" the "Kohat police" are. The app's own reader
        finds the well-known ones wherever they stand. Any other name needs a word for a place beside it, and a village is left out:
        many share a name, and some of their names are common words, as in "Baloch women"."""
        def elsewhere(areas):
            return bool(areas) and not any(self.names.inside(tehsil, a) or within(self.names.units, a, tehsil) for a in areas)

        read = [(m["seg"] == "H", m["a"], m["a"] + len(m["key"])) for m in candidates.mentions(self.names.gaz, self.names.cfg, self.title, self.body)
                if m["id"] in self.names.units and elsewhere({m["counted"]})]
        for use in self.uses:
            if (use.level == DISTRICT or self.words.holds_a_tehsil(use)) and use.larger and not elsewhere(use.larger):
                continue  # the tehsil's own district, which the app takes for a tehsil in "چارسدہ کی تحصیل تنگی"
            known = any(headline == use.headline and a <= use.start <= b for headline, a, b in read)
            if not known and not (self.is_place(use) and self.no_village(use) and elsewhere(self.names.areas(use.name))):
                continue
            if not self.excused(use, offices) and (self.no_village(use) or not self.beside(use, tehsil)):
                return use

    def no_village(self, use):
        """Whether a name is that of a district, a tehsil or a town, and isn't mostly a common word: "حویلی میں" (in a mansion)."""
        entries = self.names.names.get(use.name, ())
        return any(entry["needs"] != "tehsil" or use.level == TEHSIL for entry in entries) if entries else bool(
            self.names.listed(use.name, "admin", "pk_town") or use.name in self.names.district_names)

    def beside(self, use, tehsil):
        """Whether the sentence names a place in the tehsil too: 'the village of Togh near Lachi' may be one we don't know."""
        return any((u.headline, u.sentence) == (use.headline, use.sentence) and any(within(self.names.units, a, tehsil) for a in self.names.areas(u.name))
                   for u in self.uses)

    def excused(self, use, offices):
        """Whether a name elsewhere says nothing against the tehsil: a province, a dateline, somebody's home, a seat, or part of a
        longer name. Islamabad is a province here, but also a city, and a word for the government."""
        text = self.title if use.headline else self.body
        province = any(self.names.units[a]["level"] < DIVISION for a in use.larger)
        return bool(province and not (ISLAMABAD in use.larger and self.is_place(use))
                    or self.is_dateline(use, text, [a for a, _ in paragraphs(text)]) or self.is_home(use, text)
                    or self.seat(use, text, anywhere=False) in (("taken",) if offices else ("taken", "office")) or self.surely_in_a_longer_name(use, text))
