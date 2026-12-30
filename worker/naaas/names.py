"""Which area the opening of an Article names beyond doubt as its Main place, in a news language without a place model.

Only names and the words around them, no model. It answers with the smallest such area, a district at most, or with None:
whoever changes a rule or a word here should rather lose Articles than place one wrongly. Both the names file and RULE are
part of the run, so a change in either works these languages' Articles through again.
"""
import json
import re
import unicodedata

from .placement import within
from .text import drop_repeated_title

RULE = "4"  # raise when the code or the words below change
LEAD = 350  # characters of the text that are read, after its dateline
LONGEST = 5  # words in a name
SHORTEST = 200  # characters that a text needs to say that it is only about events abroad
JOINED = 7  # letters that a name needs to be found written apart: "لاڙ ڪاڻو" is Larkana, but "جو هي" is two words, not Johi

# One spelling for letters that a language's writers and keyboards mix up. In Sindhi ڪ and ک are two letters, so only the
# aspirates' h is folded there; Pashto news mixes in Urdu letters.
MARKS = re.compile("[\u064b-\u065f\u0670\u0640\u200b-\u200f\ufeff\u0621]")
SD = str.maketrans({"ك": "ڪ", "ی": "ي", "ى": "ي", "ې": "ي", "ے": "ي", "ئ": "ي", "ھ": "ه", "ہ": "ه", "ۃ": "ه", "ة": "ه", "ۂ": "ه", "ە": "ه",
                    "آ": "ا", "أ": "ا", "إ": "ا", "ٱ": "ا", "ؤ": "و", "ٹ": "ٽ", "ڈ": "ڊ", "ڑ": "ڙ", "ں": "ن"})
PS = str.maketrans({"ك": "ک", "ڪ": "ک", "گ": "ګ", "ي": "ی", "ى": "ی", "ې": "ی", "ۍ": "ی", "ے": "ی", "ئ": "ی", "ھ": "ه", "ہ": "ه", "ۃ": "ه",
                    "ة": "ه", "ۀ": "ه", "ۂ": "ه", "ە": "ه", "آ": "ا", "أ": "ا", "إ": "ا", "ؤ": "و", "ٹ": "ټ", "ڈ": "ډ", "ڑ": "ړ", "ں": "ن", "ڼ": "ن"})
LETTERS = {"sd": SD, "ps": PS}
TOKEN = re.compile(r"[^\W\d_]+|\d+|[^\w\s]")


def fold(lang, text):
    text = MARKS.sub("", unicodedata.normalize("NFC", text)).translate(LETTERS[lang])
    return text.replace("هه", "ه") if lang == "sd" else text


def key(lang, name):
    return " ".join(TOKEN.findall(fold(lang, name)))


def words(lang, text):
    return frozenset(key(lang, w) for w in text.split())


def phrase(lang, text):
    """One pattern for phrases separated by |, found at the start of a word. A phrase that ends in ~ may go on."""
    parts = [re.escape(key(lang, p.rstrip("~"))) + ("" if p.endswith("~") else r"(?!\S)") for p in text.split("|")]
    return re.compile(r"(?<!\S)(?:" + "|".join(parts) + ")")


class Words:
    """What the words around a name say, in one language."""

    def __init__(self, lang, **lists):
        for name in ("at", "of", "level", "spot", "site", "and_", "away", "bound", "body", "state", "office"):
            setattr(self, name, words(lang, lists[name]))
        for name in ("happened", "hurt", "said", "met", "ruled", "announced", "general"):
            setattr(self, name, phrase(lang, lists[name]))
        self.fact, self.claim = phrase(lang, lists["fact"]), phrase(lang, lists["claim"])
        self.checked = "planned" in lists  # what the readings of 29 December 2026 added; the Pashto rule passed the first and stays as it was
        if self.checked:
            self.planned, self.weather, self.various, self.essay, self.rites, self.harmed, self.forecast, self.court = (
                phrase(lang, lists[name]) for name in ("planned", "weather", "various", "essay", "rites", "harmed", "forecast", "court"))
            self.division, self.unit, self.among, self.home, self.lost, self.been = (
                words(lang, lists[name]) for name in ("division", "unit", "among", "home", "lost", "been"))


WORDS = {
    "sd": Words(
        "sd",
        at="۾ ڀرسان ويجهو لڳ وٽ اندر مان نزديڪ",  # right after a name: there
        of="جي جا جو جون جن واري وارن",
        level="شهر ضلعي ضلعو ضلع ضلعن تعلقي تعلقو تعلقن شهرن ڊويزن",
        spot="علائقي علائقن ڳوٺ ڳوٺن شهر تعلقي ضلعي ديهه روڊ ٿاڻي ٿاڻو حد حدن اسپتال جيل محلي ڪالوني ٽائون مارڪيٽ بازار واهه پل اسٽيشن "
             "پٽي پاڙي ويجهو ڀرسان لڳ ڪچي ٻهراڙي گهٽي چوڪ",
        site="حادثي حادثو حملي حملو واقعي واقعو سانحي ٽول سرحد بارڊر منصوبي",  # right after a name: what happened or stands there
        and_="۽ / ، , -",
        away="کان تائين",
        bound="ويندڙ ايندڙ وڃڻ وڃي منتقل پهچي پهتو پهتا روانو",
        body="هاءِ ڪورٽ بورڊ يونيورسٽي يونيورسٽين بار چيمبر موٽروي موٽر شاهراهه ايڪسپريس فيڊر ڪينال سپر ڪرڪيٽ اليون مل ملز اليڪٽرڪ ڪي "
             "اسٽاڪ ٽيم سپريم ڪنگز ڪلچر اسيمبلي هائوس بئراج ريلوي ڪارپوريشن پورٽ طاس درياهه ٽيسٽ فيسٽيول ايئرلائن يونائيٽيڊ ڊيم ڀاشا",
        state="حڪومت سرڪار ڪابينا",
        office="ڪمشنر ايس پي ڊي سي ميئر گورنر مختيارڪار صدر آءِجي پوليس سيشن ڊائريڪٽر ايڊيشنل ڊپٽي",
        happened="قتل|چيڀاٽ~|مارجي|ماريو|ماري|فوت|اجل|شهيد|جان وڃائي|زخمي|لاش|حملو|حملي|حملا|ڌماڪو|ڌماڪي|فائرنگ|حادث~|باهه|گرفتار|سوگهو|احتجاج~|ڌرڻو|مظاهر~|"
                 "ڦر|ڦرلٽ|چوري|اغوا|آپريشن|ڪارروائي|چاپو|ڇاپو|مقابلو|مقابلي|ٻوڏ|برسات|مينهن|برفباري|زلزلو|گولي|گوليون|خودڪشي|جهيڙو|تڪرار|بازياب|ٻڏي|ڪري پيو|"
                 "هٿيار|ڪيس داخل|لڳڻ|ٽڪر|ٽڪرائجڻ|اونڌي|بجلي|گئس|پاڻي جي کوٽ|بند|سيل|پڪڙ~|برآمد|هٿ|مرڻ|وفات|زهريلي|جرڳو|پوليو|هڙتال|پٽڙي تان|بم|دهشتگرد|برسات~|جهڙالي",
        hurt="قتل|مارجي|زخمي|فائرنگ|ڌماڪو|لاش",  # sure enough that a ceremony in the same headline was only the scene
        said="چيو|چوڻ آهي|چون ٿا|ڳالهائيندي|خطاب|مذمت|پريس ڪانفرنس|بيان|مطالبو|ردعمل|مبارڪباد|تعزيت|گهرجي|گهرجن|نياپو|پيغام|هاءِ ڪمشنر|پرڏيهي آفيس|ٽيليفون",
        met="اجلاس|ملاقات|ملاقاتون|گڏجاڻي|سيمينار|ڪانفرنس|دورو|دوري|تقريب|تقريبون|ورسي|انٽرويو|بريفنگ|ٽيسٽ ميچ|ميچ|سيريز|ٽورنامينٽ|ڪرڪيٽ|ليگ",
        ruled="حڪومت|ڪابينا|اسيمبلي|وڏو وزير|وڏي وزير|کاتي|کاتو|هاءِ ڪورٽ",
        announced="اعلان|سڏ",
        fact="گرفتار|سوگها|سوگهو|پڪڙ~|حوالي|بازياب|زخمي|فوت|قتل|مارجي|شهيد|لاش|داخل|برآمد|هٿ|معطل|ٻڏي|تباهه|احتجاج|مظاهر~|ڌرڻو|هڙتال|شڪ|الزام|مطالبو|ٿرٿلو|ڪهرام|پريشان|"
             "ظاهر|بري|سزا|منظور|رد|جاري|شروع|ختم|معطل|فرار|بند|سڙي|ڦٽا|ڳولا",  # what a headline's last part reports, where it isn't a speaker
        claim="مطالبو|مطالبا",  # of a protest that the headline reports
        planned="مارچ|احتجاج~|مظاهر~|هڙتال~|ڌرڻ~|جلس~|ريلي~|مهم|تحريڪ",  # an announced one hasn't happened yet
        general="نوان صوبا|نون صوبن|نئون صوبو|نئين صوبي|صوبو ٺاهڻ|ورهاڱي|ورهاڱو|وحدت|"
                "گورنر راڄ|سڀ کان وڌيڪ|سمورن صوبن|سڀني صوبن|ٻين صوبن",  # compares one area with the others
        weather="موسم~|برسات~|بارش~|مينهن|مينهنگي|بوندا باندي|ڦڙ ڦڙ|چوماسي~|مون سون|گجگوڙ|طوفان~|برفباري|برف باري|ڳڙا|گرمي|هيٽ ويو|پارو|"
                "ٿڌ|ٿڌيون|ٿڌين|ڌنڌ|ڪوهيڙو",  # reported for whole regions
        forecast="موسميات~|اڳڪٿي",
        court="عدالت~|ڪورٽ|ضمانت",
        various="مختلف|ڪيترن ئي|ڪيترن|ڪيترائي|ڪيتريون ئي|ڪيترين ئي|ٻين علائقن|ٻين شهرن|ٻين هنڌن|سمورن علائقن|سڄي شهر|شهر ڀر",
        essay="ليکڪ|تجزيو|ڪالم|ايڊيٽوريل",
        harmed="فوت|اجل|قتل|مارجي|زخمي|شهيد|جان وڃائي|ٻڏي|ڇت|لاش",
        rites="رسمون|مڙهه|جنازي~|تدفين|سوئم|تعزيت|ڀيٽا",
        division="ڊويزن",
        unit="ضلعي ضلعو ضلع ضلعن تعلقي تعلقو تعلقن",
        among="سميت سوڌو",
        home="رهواسي رهواسين رهواسڻ رهندڙ رهاڪو واسي واسين واسڻ واسڻيون باشندو باشندي باشندن تعلق مقيم",
        lost="گم لاپتا اغوا فرار",
        been="ٿيل ٿيلن ويل ويلن ڪيل ڪيلن"),
    "ps": Words(
        "ps",
        at="کښې کې کي کښي کښ کښے نزدې نېزدې نيزدې باندې",
        of="په د",
        level="ضلع ضلعه ضلعې ضلعو ښار ښارګوټي تحصيل ډويژن سيمه سيمې سيمو علاقه علاقې علاقو",
        spot="سيمه سيمې سيمو علاقه علاقې علاقو تحصيل ضلع ضلعه ضلعې ښار بازار کلي کلي روډ حدود حدودو تهاڼه تهانه تهانې سرحد بارډر هسپتال روغتون جېل کينټ چوک",
        site="سرحد بارډر حمله پېښه پيښه",
        and_="او ، , /",
        away="نه څخه نۀ",
        bound="ته تر پورې",
        body="هائيکورټ هائي هايي کورټ بورډ يونيورسټي زلمي ايکسپريس موټروے ټيم سټيډيم نيټ نيوز طاس بار چېمبر کنګز اسمبلۍ ګورنر وزيراعلی وزيراعلیٰ وزير",
        state="حکومت کابينې کابينه",
        office="کمشنر ايس پي ډي سي مېئر ګورنر صدر کمانډر ډپټي",
        happened="وژل~|وژلي|قتل|مړۀ|مړه|مړي|شهيد~|پحق|ژوبل~|زخمي|حمل~|چاودن~|چاؤدن~|بمي|خودکش~|ډز~|فائرنګ|پيښ~|پېښ~|ګرفتار|نيول~|احتجاج|مظاهر~|دهرنا|هړتال|"
                 "غلا|لوټ~|اغوا~|تښتو~|آپريشن|عمليات|کاروائ~|کارروائ~|سيلاب|باران|واوره|زلزله|اور لګ~|غورځ~|ډوب~|جنګيد~|ټکر|جنج|جرګه|جرګې|پوليو|ترهه ګر~|بنديز|"
                 "دفعه|تړل~|برآمد|ډرون|کواد~|ضمني",
        hurt="وژل~|قتل|پحق|ژوبل~|چاودن~|چاؤدن~",
        said="وئيل~|وويل|وينا|خبرې|خبرو|خطاب|غندنه|غندلې|بيان|غوښتنه|پيغام~|ستائينه",
        met="غونډه|غونډې|غونډۀ|اجلاس|ملاقات|مذاکرات~|کانفرنس|دوره|کنونشن|دستوره|لوبيدلي|لوبيږي|ميچ|ميچونه|سيريز|ټورنامنټ|سيمينار|وکټو~|رنز|فائنل",
        ruled="حکومت|کابينه|اسمبلۍ|وزيراعلی|وزيراعلیٰ|محکمه|محکمې",
        announced="اعلان",
        fact="شهيد~|وژل~|وژلي|قتل|مړۀ|مړه|مړي|پحق|ژوبل~|زخمي|چاودن~|چاؤدن~|نيول~|ګرفتار|برآمد|پيش|ناکام~|تباه~",
        claim="غوښتنه",
        general="نوې صوبې|نوي صوبې|صوبې جوړ~"),
}
# Cities where papers and agencies have their desks: a dateline there says where the report was written.
BUREAUS = frozenset({"PAK.002", "PAK.005.003", "PAK.004.005.002", "PAK.003.007.005", "PAK.001.004.003", "PAK.004.007.004",
                     "PAK.005.002.002", "PAK.005.007.003"})
ISLAMABAD = "PAK.002"  # also a word for the government, so it counts only where something happened
ABROAD = frozenset({"afintl_pashto"})  # writes about Afghanistan first: only a headline counts


class Mention:
    __slots__ = ("area", "start", "end", "there")

    def __init__(self, area, start, end):
        self.area, self.start, self.end, self.there = area, start, end, False

    def __repr__(self):
        return f"{self.area}@{self.start}-{self.end}{'+' if self.there else ''}"


class Names:
    def __init__(self, path, units):
        """units: {area: {"level", "parent"}} of the map, on which every name's area must be."""
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.units = units
        if gone := {area for area, _ in data["names"].values()} - {"-", "OUT"} - units.keys():
            raise SystemExit(f"{path} names areas that aren't on the map: {sorted(gone)[:5]}")
        self.lang, self.names, self.words = data["lang"], data["names"], WORDS[data["lang"]]
        self.about = {name: phrase(self.lang, "|".join(data[name])) for name in ("abroad", "home", "general") if data.get(name)}
        self.apart = {}
        for name in sorted(self.names, key=lambda n: -n.count(" ")):  # the form written as one word has the last word
            if len(letters := name.replace(" ", "")) >= JOINED or " " in name:
                self.apart[letters] = name

    def level(self, area):
        """1 for a province to 4 for a tehsil, 0 for a place abroad."""
        return self.units[area]["level"] if area in self.units else 0

    def within(self, area, outer):
        return within(self.units, area, outer)

    def common(self, areas):
        """The smallest of areas that lie inside each other, else the smallest area that holds all of them, else None."""
        areas = sorted(set(areas), key=self.level)
        if all(self.within(b, a) for a, b in zip(areas, areas[1:])):
            return areas[-1]
        around = areas[0]
        while around in self.units and not all(self.within(a, around) for a in areas):
            around = self.units[around]["parent"]
        return around if around in self.units else None

    def look(self, tokens, i, n):
        """The name that these n words are, if any: as listed, or joined or apart."""
        text = " ".join(tokens[i:i + n])
        if text in self.names:
            return text
        letters = "".join(tokens[i:i + n])
        return self.apart.get(letters) if n == 1 or len(letters) >= JOINED else None

    def find(self, tokens, context=(), head=False):
        """The names in a text, longest first; abroad is OUT. One that is also a word, a person or another place needs a cue: its
        level beside it ('Khyber district'), or a name around it. context: the areas named elsewhere in the opening. head: these
        words are a dateline, which is enough for a small town at its start."""
        found, unsure, i = [], [], 0
        while i < len(tokens):
            name, n = None, 0
            if tokens[i][0].isalpha():
                for n in range(min(LONGEST, len(tokens) - i), 0, -1):
                    if all(t[0].isalpha() for t in tokens[i:i + n]) and (name := self.look(tokens, i, n)):
                        break
            if not name:
                i += 1
                continue
            area, use = self.names[name]
            if area != "-":
                if self.words.checked and self.level(area) == 3 and tokens[i + n:i + n + 1] and tokens[i + n] in self.words.division:
                    area = self.units[area]["parent"]  # 'Sukkur division'
                m = Mention(area, i, i + n)
                (found if use in ("sure", "-") or use == "town" and head and not i and all(t in self.words.level for t in tokens[n:]) else unsure).append((m, name, use))
            i += n
        near = [(m.area, name) for m, name, _ in found + unsure] + list(context)
        for m, name, use in unsure:
            beside = [*tokens[max(0, m.start - 1):m.start], *tokens[m.end:m.end + 1]]
            if any(t in self.words.level for t in beside) or any(
                    other != name and (self.within(area, m.area) or self.within(m.area, area) and (use != "level" or self.level(area) > 1)) for area, other in near):
                found.append((m, name, use))
        return sorted((m for m, _, _ in found), key=lambda m: m.start)

    def mark(self, tokens, found):
        """Which names stand where something happens: 'in X', 'X district', 'near X', 'in the Y area of X'. Names that belong to a
        body (a court, a team, a motorway), an office ('Commissioner X') or a journey are left out."""
        w, out = self.words, []
        for m in found:
            before, after = tokens[max(0, m.start - 2):m.start], tokens[m.end:m.end + 9]
            if m.area != "OUT" and (after[:1] and (after[0] in w.body or after[0] in w.state or after[0] in w.away)
                                    or any(t in w.bound for t in after[:2])
                                    or before[-1:] and (before[-1] in w.office or w.checked and "".join(before) in w.office)):
                continue
            if w.checked and after[:1] and after[0] in w.among:  # 'other cities, X among them'
                out.append(m)
                continue
            if w.checked and self.elsewhere(after):
                out.append(m)
                continue
            i = 0
            while i < len(after) and after[i] in w.level:
                i += 1
            m.there = i < len(after) and (after[i] in w.at or after[i] in w.site) or self.lang == "ps" and i > 0
            for t in after[i:i + 4]:  # 'X police station near', 'the Y plaza of X in'
                if m.there or not t.isalpha() or t in w.of or t in w.away or t in self.names:
                    break
                m.there = t in w.at
            if not m.there and i < len(after) and after[i] in w.of:
                for t in after[i + 1:i + 8]:
                    if not t[0].isalnum() and t != "۾" or t in self.names:  # 'a man of X found dead in Y'
                        break
                    if t in w.spot or t in w.at:
                        m.there = True
                        break
            out.append(m)
        for m, following in reversed(list(zip(out, out[1:]))):  # 'in X and Y'
            if following.there and following.start - m.end <= 2 and any(t in w.and_ for t in tokens[m.end:following.start]):
                m.there = True
        return out

    def elsewhere(self, after):
        """Whether a name says where somebody lives ('a resident of X') or was last seen ('missing from X'), and no more."""
        w = self.words
        for t in (after[1:] if after[:1] == ["۾"] else after):  # 'living in X' too
            if t in w.home:
                return True
            if not (t in w.of or t in w.level or t in w.spot and t not in w.at):
                break
        away = next((i for i, t in enumerate(after) if t in w.lost), None)
        return away is not None and after[0] == "مان" and any(t in w.been for t in after[away + 1:away + 4])

    def names_in(self, text, context=()):
        tokens = TOKEN.findall(fold(self.lang, text))
        return tokens, self.mark(tokens, self.find(tokens, context))

    def runs(self, tokens, names):
        """The lists of names, as in 'X, Y and Z'. Between two of them may stand one that we don't know."""
        out, start = [], None
        for m, following in zip(names, [*names[1:], None]):
            start = m.start if start is None else start
            if following and following.area != m.area and self.within(following.area, m.area) and tokens[m.end:following.start] and all(
                    t in self.words.of for t in tokens[m.end:following.start]):  # 'X of Sindh' is one name
                continue
            between, start = tokens[out[-1][-1].end:start] if out else [], None
            seps = sum(t in "،,۽/" for t in between)
            if seps and (seps == len(between) or seps > 1 and len(between) <= 2 * seps and not any(t in self.words.at for t in between)):
                out[-1].append(m)
            else:
                out.append([m])
        return [run for run in out if len(run) > 1]

    def listed(self, tokens, names):
        """Let every name of a headline's list count, if one does or the headline starts with it. A larger area in it counts as
        a whole, except in an address ('Karachi, Lyari'). Whether there was such a list."""
        several = False
        for run in self.runs(tokens, names):
            if run[0].start and not any(m.there for m in run):
                continue
            for m in run:
                m.there = True
            address = "۽" not in tokens[run[0].end:run[-1].end + 1] and all(self.within(b.area, a.area) or self.within(a.area, b.area) for a, b in zip(run, run[1:]))
            if not address:
                several = True
                for m in run:
                    m.area = min((o.area for o in run if self.within(m.area, o.area)), key=self.level)
        return several

    def doubt(self, area, title, lead):
        """What in the opening speaks against a result, or None."""
        fits = lambda a: self.within(a, area) or self.within(area, a)
        around = self.around(title, lead)
        sentences = [self.names_in(s, around) for s in SENTENCE.split(lead) if s.strip()]
        for tokens, names in [self.names_in(title, around), *sentences]:
            for m in names:
                if self.level(m.area) > 2 and not fits(m.area) and self.words.unit & {*tokens[max(0, m.start - 1):m.start], *tokens[m.end:m.end + 1]}:
                    return "another district named"
        for run in self.runs(*sentences[0]) if sentences else ():
            if any(self.level(m.area) > 1 and not fits(m.area) for m in run):
                return "one of several"
        if len({m.area for _, names in sentences for m in names if not fits(m.area)}) > 3:
            return "many places"
        if self.level(area) > 1:
            found = [m for _, names in sentences[:3] for m in names]
            if any(m.there and self.level(m.area) == 1 and fits(m.area) for m in found) and not any(self.level(m.area) > 1 and fits(m.area) for m in found):
                return "the text names the province"
        return None

    def dateline(self, head):
        """The places of a dateline, or None when these words are no dateline."""
        tokens = TOKEN.findall(fold(self.lang, head))
        found = self.find(tokens, head=True)
        if not found or len(tokens) > 6 or any(t in self.words.at for t in tokens):
            return None
        return [m.area for m in found]

    def opening(self, title, body):
        """The text without its repeated headline and its datelines, cut to LEAD characters, and the places of the datelines."""
        body, places = drop_repeated_title(title, body or "").lstrip(), []
        if self.lang == "sd":
            m = SD_DATELINE.match(body)
            if m and (found := self.dateline(m[1])) is not None:
                body, places = body[m.end():], found
        else:
            def drop(m):
                found = self.dateline(m[2])
                if found is None:
                    return m[0]
                places.extend(found)
                return m[1] + " "
            body = PS_DATELINE.sub(drop, body[:3 * LEAD])
        if len(body) > LEAD:
            body = body[:LEAD].rsplit(None, 1)[0]
        return body, places

    def place(self, source, title, body):
        return self.explain(source, title, body)[0]

    def explain(self, source, title, body):
        """(area or None, which rule said so)"""
        lead, datelines = self.opening(title, body)
        reasons = []
        for rule in (self.decide, self.agreed):
            area, why = rule(source, title, lead, datelines)
            doubt = area and self.words.checked and self.doubt(area, title, lead)
            if area and not doubt:
                return area, why
            reasons.append(doubt or why)
        return None, reasons[0]

    def abroad(self, source, title, body):
        """Whether an Article that got no place is only about events abroad: the headline, the dateline or the first sentence names
        another country, and nothing in the whole text has to do with Pakistan. Research and gadgets concern everybody, unless
        the headline itself names the country. In doubt it isn't."""
        if len(self.about) < 3 or len(body or "") < SHORTEST or SIGNED.search(title) or self.place(source, title, body):
            return False
        lead, datelines = self.opening(title, body)
        first = next((s for s in SENTENCE.split(lead) if s.strip()), "")
        whole = TOKEN.findall(fold(self.lang, f"{title}\n{body}"))
        if self.about["home"].search(" ".join(whole)) or any(m.area != "OUT" for m in self.find(whole)):
            return False
        headline, start = (TOKEN.findall(fold(self.lang, text)) for text in (title, first))
        if self.words.checked and self.words.essay.search(" ".join(headline + start)):
            return False
        names = lambda tokens: bool(self.about["abroad"].search(" ".join(tokens))) or any(m.area == "OUT" for m in self.find(tokens))
        return names(headline) or not self.about["general"].search(" ".join(whole)) and ("OUT" in datelines or names(start))

    def around(self, *texts):
        return [(m.area, "") for text in texts for m in self.find(TOKEN.findall(fold(self.lang, text)))]

    def agreed(self, source, title, lead, datelines):
        """For a headline that reports an occurrence and got nothing from decide(): the area on which the headline, the first sentence
        and the dateline agree. (area or None, which rule said so)"""
        w = self.words
        local = [d for d in datelines if d != "OUT"] if self.lang == "sd" else []  # Pashto datelines name the newsroom
        if source in ABROAD or "OUT" in datelines:
            return None, "-"
        if local:  # it may settle which place a name in the headline is
            area, why = self.decide(source, title, lead, datelines, [(d, "") for d in local])
            if area and why in ("headline", "text"):
                return area, why + ", with the dateline"
        around = self.around(title, lead) + [(d, "") for d in local]
        tokens, marked = self.names_in(title, around)
        named = self.find(TOKEN.findall(fold(self.lang, title)), around)  # with the names of courts, teams and offices
        read = [self.names_in(s, around) for s in SENTENCE.split(lead) if s.strip()][:3]
        headline, start = " ".join(tokens), " ".join(read[0][0]) if read else ""
        prefix = self.prefix(tokens, marked)
        happened, town = w.happened.search(headline), len(set(local)) == 1 and self.level(local[0]) > 1 and self.local(local[0]) and local[0]
        if not read or not (happened or town) or SIGNED.search(title) or QUOTED.match(title) or "؟" in tokens or w.general.search(headline):
            return None, "-"
        if w.checked and (w.essay.search(headline) or w.announced.search(headline) or w.rites.search(headline) or w.various.search(headline)
                          or not w.harmed.search(headline) and (w.weather.search(headline) or w.forecast.search(start))):
            return None, "-"
        if w.said.search(w.claim.sub(" ", headline)) or w.met.search(headline) and not town or self.quoted(tokens, prefix, start) and not self.fact(tokens):
            return None, "-"
        if any(m.area == "OUT" for m in [*named, *read[0][1]]):
            return None, "-"
        small = lambda found: [m.area for m in found if self.level(m.area) > 1]
        lower, there, first = small(named), small(m for m in marked if m.there), small(read[0][1])
        scene = small(m for m in read[0][1] if m.there)
        provinces = {m.area for m in named if self.level(m.area) == 1} - ({ISLAMABAD} if there else set())
        fits = lambda area, areas: all(self.within(a, area) or self.within(area, a) for a in areas)
        if lower:
            area = self.common(lower)
            if area not in lower or not happened and not (there and fits(area, [town])):
                return None, "-"  # two places; and a meeting, a fair or a match is where the town's own reporter says it was
            if not fits(area, provinces) or area in BUREAUS and w.ruled.search(headline):
                return None, "-"
            if there and (fits(area, first[:1]) if first else local and fits(area, local)):
                return area, "headline, and the text agrees"
            if not there and scene and fits(area, first) and not (w.checked and w.home & {*tokens}):
                return area, "headline, and the text agrees"
        elif town and not w.court.search(headline):
            text = [a for _, found in read[:2] for a in small(found)]
            if happened and text and fits(town, [*provinces, *text]):
                return town, "dateline, and the text agrees"
        elif scene and (w.hurt.search(headline) or w.fact.search(headline)) and (w.hurt.search(start) or w.fact.search(start)) and fits(area := self.common(scene) or "", [*provinces, *first]):
            if area in scene and self.level(area) < 4:
                return area, "text"
        return None, "-"

    def fact(self, tokens):
        """Whether the last part of a headline reports something, as in 'raid in X: ten arrested', and names no speaker."""
        last = max((i for i, t in enumerate(tokens) if t in (":" if self.lang == "sd" else "،,")), default=0)
        rest = tokens[last + 1:]
        return any(t.isdigit() for t in rest) or bool(self.words.fact.search(" ".join(rest)))

    def decide(self, source, title, lead, datelines, context=()):
        w = self.words
        around = self.around(title, lead) + list(context)
        t_words, t_names = self.names_in(title, around)
        read = [self.names_in(s, around) for s in [s for s in SENTENCE.split(lead) if s.strip()][:3]]
        first_words, first = read[0] if read else ([], [])
        headline, start = " ".join(t_words), " ".join(first_words)
        if SIGNED.search(title) or w.general.search(headline):
            return None, "opinion or debate"
        if w.checked and "؟" in t_words and not w.happened.search(" ".join(t_words[len(t_words) - t_words[::-1].index("؟"):])):
            return None, "opinion or debate"
        prefix = self.prefix(t_words, t_names)
        several = w.checked and self.listed(t_words, t_names)
        happened = bool(w.happened.search(headline))
        if w.said.search(headline) or w.met.search(headline) and not w.hurt.search(headline) or self.quoted(t_words, prefix, start) or (
                w.checked and QUOTED.match(title)):
            return None, "words or a meeting"
        there = [m.area for m in t_names if m.there and m.area != "OUT"]
        lower = [a for a in there if self.level(a) > 1]
        if any(m.area == "OUT" and (m.there or not (lower and happened)) for m in t_names + first) or "OUT" in datelines:
            return None, "abroad"
        if w.checked and w.announced.search(headline) and (lower or w.planned.search(headline) and not self.ruler(t_words)):
            return None, "only announced"
        if w.checked and not w.harmed.search(headline) and (w.weather.search(headline) or w.forecast.search(start)):
            return None, "weather"
        rites = w.checked and w.rites.search(headline) and w.been & {*t_words}  # 'burial of those who died in X'
        if w.checked and (w.essay.search(headline) or w.essay.search(" ".join(first_words[:2])) or rites):
            return None, "opinion or debate"
        if w.checked and lower and any(m.there and self.level(m.area) == 1 and (w.at & {*t_words[m.end:m.end + 1]} or any(
                not self.within(a, m.area) for a in lower)) for m in t_names):
            return None, "several places"  # 'in Sindh ..., in Karachi ...'
        various = w.checked and any(w.various.search(" ".join(t)) for t in [t_words, *(t for t, _ in read)])  # a place named after it is an example
        inside = [[m.area for m in found if m.there and m.area != "OUT" and self.level(m.area) > 1] for _, found in read]
        if lower:
            desk = lower[0] in BUREAUS and len(set(lower)) == 1 and (not happened or w.ruled.search(headline))
            if prefix and (desk or not happened and w.announced.search(headline)):
                return None, "a desk's headline"
            area = self.common(lower)
            if w.checked and not several and area not in lower:
                return None, "several places"
            if not area:
                return None, "several places"
            if self.level(area) < 2:
                return (area, "several places") if happened else (None, "several places")
            if any(not self.within(a, area) and not self.within(area, a) for a in (inside[0] if inside else [])):
                return None, "headline and text differ"
            if several or various:
                return area, "headline"
            deeper = self.common([area, *(a for found in inside for a in found if self.within(a, area))])
            return deeper, "headline"
        homes = [m for m in t_names if w.checked and there and self.level(m.area) > 1 and w.home & {*t_words[m.end:m.end + 1]}]
        if any(self.level(m.area) > 1 and m not in homes and not (w.checked and happened and any(p != m.area and self.within(m.area, p) for p in there)) for m in t_names):
            # but 'a man of X killed in Balochistan' has a place, and so has 'protests in Sindh over the arrests of X'
            return None, "named in the headline, but not as the place"
        provinces = {m.area for m in t_names if self.level(m.area) == 1}
        inside = [[a for a in found if a not in {m.area for m in homes}] for found in inside]
        ruler = self.ruler(t_words)
        plain = not w.checked or not any(m.there for m in t_names)  # a headline's 'in Sindh' is the answer, not a start
        if happened and plain and source not in ABROAD and inside and inside[0] and not w.said.search(start) and not w.met.search(start):
            area = self.common([a for found in inside for a in found])
            if area and 1 < self.level(area) < (3 if various else 4) and all(self.within(area, p) for p in provinces):
                return area, "text"
        if ruler and provinces <= {ruler}:
            return ruler, "its government"
        if there and ISLAMABAD in provinces and (not happened or w.ruled.search(headline) or source in ABROAD):
            return None, "islamabad, the government"
        if len(provinces) == 1 and there and not (happened and any(not self.within(a, there[0]) for found in inside for a in found)):
            return there[0], "province"
        if happened and not any(found for _, found in read) and not provinces and len(set(datelines)) == 1 and self.local(datelines[0]) and not (
                w.checked and w.court.search(headline)):  # a court may sit in the next district
            return datelines[0], "dateline"
        return None, "-"

    def ruler(self, tokens):
        """The province whose government a headline starts with: what it decides applies to the province."""
        for m in self.find(tokens)[:1]:
            if self.level(m.area) == 1 and m.start <= 1 and tokens[m.end:m.end + 1] and tokens[m.end] in self.words.state:
                return m.area
        return None

    def prefix(self, tokens, names):
        """Whether a headline starts with its place, as in 'Dadu: police arrest two'. The names before the colon count as there."""
        colon = next((i for i, t in enumerate(tokens[:7]) if t in ":،,"), None)
        if colon is None:
            return False
        head = [m for m in names if m.end <= colon]
        if not head or head[0].start or colon != head[-1].end or tokens[colon] != ":" and len(head) > 1:
            return False
        if self.words.checked and tokens[colon] != ":" and (any(m.start == colon + 1 for m in names)
                                                            or tokens[colon + 2:colon + 3] == ["۽"] and self.words.at & {*tokens[colon + 3:colon + 6]}):
            return False  # the first of a list
        for m in head:
            m.there = True
        return True

    def local(self, area):
        """Whether a dateline names a town whose own reporter wrote this, which says that it happened there."""
        return self.lang == "sd" and self.within(area, "PAK.005") and area not in BUREAUS

    def quoted(self, tokens, prefix, start):
        """Whether a headline gives somebody's words: 'something: speaker', or in Pashto 'something, office and speaker'. More of
        what happened after the colon ('a raid in X: ten arrested') is no speaker."""
        colons = [i for i, t in enumerate(tokens) if t == ":"]
        if self.lang == "sd":
            rest = tokens[colons[-1] + 1:] if colons else []
            more = len(rest) > 4 and self.words.happened.search(" ".join(rest)) and not self.words.said.search(start)
            return bool(colons) and not (prefix and len(colons) == 1) and not more
        last = max((i for i, t in enumerate(tokens) if t in "،,"), default=None)
        rest = tokens[last + 1:] if last is not None else []
        return any(t in PS_SPEAKERS for t in rest) and len(rest) < 8 or (
            1 < len(rest) < 5 and not any(t in PS_VERBS for t in rest) and not self.words.happened.search(" ".join(rest)))


SD_DATELINE = re.compile(r"\s*([^\n():.]{2,60}?)\s*(?::\s*(?:\([^)\n]{0,80}\))?|\([^)\n]{0,80}\)\s*:?)\s*")
PS_DATELINE = re.compile(r"(^|[۔.\n])\s*([^\n:۔.]{2,30}?)\s*:\s")
QUOTED = re.compile(r"\s*[\"'“”‘’].{20,}[\"'“”‘’]\s*$")
SENTENCE = re.compile(r"[.۔!؟?\n]+")
SIGNED = re.compile(r"(?:…|\.\.\.)\s*\S+(?:\s+\S+){0,5}\s*$")
PS_SPEAKERS = words("ps", "وزيراعظم وزيراعلی وزيراعلیٰ ګورنر صدر وزير چيئرمېن چيئرمين مشر ترجمان آفريدي کنډي شريف زرداري خان نقوي ټرمپ بهټو")
PS_VERBS = words("ps", "شو شوه شوې شوي شول شوى شویدي کړ کړه کړې کړي کړل کړى دے دی ده دي دې وي جاري")
