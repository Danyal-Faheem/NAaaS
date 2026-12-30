"""What an Article's text itself says, worked out without a model: which area it proves, and whether its report is kept out
of tehsils. It decides nothing alone: the display rule uses it only where a level shows the surest Articles, and for tehsils.
"""
import re
import unicodedata

from . import candidates, names
from .districts import Districts
from .placement import KASHMIR_UNITS, within
from .tehsils import Tehsils
from .text import drop_links, read as split

# By news language. Raise one when what proves an area there changes, whether code, words or the names file: levels that name this
# version in "for" go off until they were checked again.
PROOF = {"en": "5", "ur": "5"}
# Versions that proved nothing which this one doesn't prove as well. While texts are still to be read again after one of these, the
# tehsils stay on.
KEPT = {"4"}
# Where the place model gives a tehsil this much, the text has to prove less: these doubts of tehsils.Article.doubts() don't matter.
# Each was read by AI models before it was let in.
SURE = 0.8
ENOUGH = {"en": ("office", "place"), "ur": ("office", "taken", "place")}
# The same for the words below: raise one when that language's words change, and each Article follows as soon as its text has been
# read again.
WORDS = {"en": "4", "ur": "5", "sd": "4", "ps": "4"}

# Reports that stay at the district, because a small area makes the people in them easy to find. One pattern a line, any is enough.
YOUNG = ("(?:[1-9]|1[0-7]|half|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen"
         "|seventeen)")
VIOLENCE = r"(?:kill|murder|strangl|shoot|slaughter|behead|poison|tortur|thrash|burn)\w*|shot dead|gunn?(?:ed|s) down|stab(?:s|bed|bing)?|axed?|hack(?:s|ed) to death"
WOMEN = "(?:(?:ex-)?wife|wives|husband|mother|daughters?|sisters?|(?:mother|daughter|sister)-in-law|step(?:mother|daughter|sister|son)|niece|aunt|grandmother|fianc[eé]e?)"
MEN = "(?:father|brothers?|sons?|parents|uncles?|nephews?|cousins?|siblings?|(?:father|brother|son)-in-law|stepfather|grand(?:father|son)|family)"
KIN = f"(?:{WOMEN}|{MEN}|in-laws|relatives?)"
FILMED = "(?:clip|footage|image|photo|photograph|picture|video)s?"
EN = {
    "sexual violence": (
        r"\brap(?:e|ed|es|ist|ists|ing)\b|\bgang-?rap|\bmolest|\bsodom|\bincest|\bharass(?:ed|ing|ment)\b|\bobscen|\bindecent|\bmodesty\b",
        r"\bsexual(?:ly)?\b|\bsex (?:abus|assault|crime|offen|racket|trade|traffick|work)|\bprostitut|\bbrothel|\bporn",
        r"\bnud(?:es?|ity)\b|\bhalf-naked\b|\bnaked (?:body|bodies|boy|corpse|girl|man|woman)|\b(?:beaten|filmed|found|paraded|stripped)(?: \w+){0,3} naked\b",
        rf"\b(?:compromising|explicit|immoral|inappropriate|intimate|nude|objectionable|private|vulgar) (?:acts?|{FILMED})\b",
        rf"\bblackmail\w*(?: \w+){{0,8}} {FILMED}\b|\b{FILMED}(?: \w+){{0,8}} blackmail",
        r"\binappropriate(?:ly)? touch|\btouch\w*(?: \w+){0,3} inappropriately|\beve-?teas|\blewd|\bsextort"),
    "family and honor": (
        r"\bhonou?r[- ]?(?:based|crime|kill|murder|related|violence)|\bso-called '?honou?r|\bghairat\b|\badulter(?:y|ous)",
        r"\b(?:for|over|name of|pretext of|matter of)(?: so-called| family| their)* '?honou?r\b",
        r"\bkaro[- ]?kari\b|\bkala[- ]?kali\b|\bsiy?ah?[- ]?kari\b|\bdeclared (?:as )?(?:a )?'?kar[io]\b|\b(?:vani|swara)\b|\bwani (?:case|custom|marriage)|\bwatta[- ]?satta",
        r"\b(?:child|court|early|forced|free-will|love|underage) marriages?\b|\bmarr(?:y|ied|ying)(?: \w+){0,3} (?:own choice|free will|against)\b|\bdowry\b|\belop(?:e|ed|ing|ement)\b",
        r"\b(?:illicit|illegitimate|extra-?marital) (?:affair|relation)|\bparamour|\bacid (?:attack|on|throw|victim)",
        r"\b(?:domestic|marital|family) (?:abuse|discord|dispute|feud|fight|quarrel|rape|row|violence)|\bover (?:a )?domestic (?:issue|matter)",
        rf"\b(?:{VIOLENCE})(?: \w+){{0,4}} {WOMEN}\b|\b{WOMEN}(?: \w+){{0,3}} (?:gunned down|murdered|shot dead|stabbed|strangled|tortured)\b",
        rf"\b(?:{VIOLENCE})(?: (?:his|her|their|own|real|elder|younger|elderly|old))* {MEN}\b(?! of)",
        rf"\b(?:{VIOLENCE}) (?:his|her|their)(?: \w+){{0,3}} (?:children|kids|sons|bab(?:y|ies))\b",
        rf"\b(?:{WOMEN}|{MEN}|in-laws|relatives?)(?: allegedly| reportedly)? (?:kill|murder|shoot|stab|strangle|poison|torture|burn|sell)s?\b",
        rf"\b(?:killed|murdered|shot|stabbed|strangled|tortured|burnt|burned|beaten|poisoned|attacked|assaulted|dead)(?: \w+){{0,3}} (?:by|at the hands of)(?: an?| two| his| her| their| own| elder| younger)* (?:{WOMEN}|{MEN}|in-laws|relatives?)\b"),
    "faith": (
        r"\bblasphem|\bdesecrat|\bsacrileg|\b295[- ]?[abc]\b|\bapostasy\b|\blynch(?:ed|ings?)\b|\bahmad(?:i|is|iyya)\b|\bqadiani",
        r"\bforc(?:ed|edly|ible|ibly)(?: \w+)? conver|\bconver(?:t|ts|ted|ting|sion) to (?:christianity|hinduism|islam)\b"),
    "children": (
        r"\bminor(?:s|'s)? (?:abduct|abuse|boy|brother|child|cousin|daughter|girl|maid|nephew|niece|pupil|rape|sibling|sister|son|student|victim)",
        r"\bchild(?:ren)?(?:'s)? (?:abduct|abuse|begg|domestic|exploit|kidnap|labou?r|molest|murder|porn|rape|sexual|traffick|victim)",
        r"\b(?:teen(?:age[dr]?|agers)?|under-?aged?|juveniles?|school(?:girl|boy)s?|new-?borns?|infants?|toddlers?)\b|\bpa?edophil",
        rf"\b(?:\d+|{YOUNG})[- ](?:year|month|week|day)s?[- ]old (?:baby|boy|child|daughter|girl|infant|son|student|toddler)",
        rf"\b{YOUNG}[- ]years?[- ]old (?:apprentice|brother|cousin|domestic|helper|labourer|maid|nephew|niece|pupil|servant|sibling|sister|twin|victim|(?-i:[A-Z][a-z]))",
        rf"\baged (?:about |around |just |only )?{YOUNG}\b(?! (?:and|or|to|years? (?:and|or|to))\b|[-–]\d)",
        r"\b(?:abandon|abduct|abus|kidnap|thrash|tortur)\w*(?: \w+){0,3} (?:bab(?:y|ies)|boys?|child(?:ren)?|girls?|kids?)\b|\b(?:sell(?:ing|s)?|sold) (?:a |her |his |the |their |new-?born |own )+(?:bab(?:y|ies)|child(?:ren)?|daughters?|sons?)\b",
        r"\b(?:bab(?:y|ies)|boys?|child(?:ren)?|girls?|kids?)(?: \w+){0,2} (?:abandoned|abducted|abused|beaten|chained|kidnapped|missing|sold|tortured)\b|\bmissing (?:\w+ )?(?:boys?|child(?:ren)?|girls?|kids?)\b",
        r"\b(?:baby|boy|child|girl|kid)(?: \w+){0,2} (?:burnt|crushed|dead|died|dies|drowned|drowns|electrocuted|killed)\b"),
    "self-harm": (
        r"\bsuicides?\b(?![- ](?:assault|attack|belt|blast|bomb|car|drone|explosi|jacket|mission|raid|squad|strike|vehicle|vest))|\bself-(?:harm|immolat|inflict)",
        r"\b(?:burn|hang|harm|immolat|injur|kill|poison|shoot|shot)\w* (?:himself|herself|themselves)\b|\bset(?:s|ting)? (?:himself|herself|themselves) (?:ablaze|alight|on fire)",
        r"\b(?:takes?|taking|took) (?:his|her|their) own li(?:fe|ves)\b|\bend(?:ed|ing|s)? (?:his|her|their) (?:own )?li(?:fe|ves)\b|\b(?:body|bodies|found)(?: \w+)? hanging\b|\bjump\w* (?:before|in front of)(?: \w+){0,3} train",
        r"\b(?:consumed|consumes|consuming|drank|ingest\w*|swallow\w*|took)(?: \w+){0,3} (?:acid|pesticide|poison|wheat pill)"),
    "health and identity": (
        r"\bhiv\b|\b(?-i:AIDS)\b|\babortion|\bmental(?:ly)?[- ](?:challenged|disabled|disorder|ill|patient|retarded|unstable|unwell)",
        r"\btransgender|\bkh[ao]?waja[- ]?s[aei]e?ra|\btrans (?:community|man|people|person|woman)|\bhijras?\b(?! colony)|\beunuch|\bgay\b|\blesbian|\bhomosexual|\blgbt"),
}
# The Urdu lists match whole words only, or "حکم سنا" (a verdict) would hold a "کم سن" (young). \w* marks a word that takes endings.
UR_YOUNG = r"(?:(?<!\d)(?:[1-9]|1[0-7])|ایک|دو|تین|چار|پانچ|چھ|چھے|سات|آٹھ|نو|دس|گیارہ|بارہ|تیرہ|چودہ|پندرہ|سولہ|سترہ|ڈیڑھ|ڈھائی|اڑھائی)"
# After "سالہ" (years), what isn't a person: a plan, a sentence, a ban ... Not رفاقت, companionship: it is a man's name too.
UR_SPAN = "(?:پران|اقساط|مدت|معاہد|منصوب|دور|پابندی|نااہلی|قید|سزا|سماعت|تجرب|جنگ|تنازع|اقتدار|حکومت|کورس|ڈگری|ملازمت|سروس|لیز|قرض|جدوجہد|ریکارڈ|تاریخ)"
UR_CHILD = "(?:بچ|لڑک|بیٹ)(?:[اےیہ]|وں|یوں|یاں)"
UR_AGED = rf"(?<!\d)(?:[1-9]|1[0-7]) ?سالہ (?!{UR_SPAN})"  # in digits only: "دو سالہ" is mostly a plan or a contract
UR_WOMEN = "(?:بیوی|بیویوں|اہلیہ|زوجہ|شوہر|خاوند|ماں|والدہ|بیٹی|بیٹیوں|بیٹیاں|بہن|بہنوں|بہنیں|بہو|ساس|نند|بھابھی|بھابی|خالہ|پھوپھی|چچی|ممانی|نانی|دادی|بھتیجی|بھانجی|پوتی|نواسی|منگیتر|سوتیلی|سوتیلے)"
UR_MEN = "(?:باپ|والد|والدین|بھائی|بھائیوں|بیٹے|بیٹا|بیٹوں|چچا|تایا|ماموں|بھتیج(?:ے|ا|وں)|بھانج(?:ے|ا|وں)|کزن|کزنوں|داماد|سسر|سسرال|سسرالیوں|سالے|بہنوئی|دیور|جیٹھ|پوتے|نواسے|دادا|نانا|رشت(?:ہ|ے) ?دار(?:وں)?)"
UR_KIN = f"(?:{UR_WOMEN}|{UR_MEN})"
UR_KILLED = r"(?:قتل|ہلاک(?:ت|تیں)?|تشدد|ذبح|مار ڈالا|مار دیا|گولی مار\w*|جان لے|موت کے گھاٹ|زندہ جلا\w*|جلا (?:ڈالا|دیا|کر)|گلا (?:دبا|کاٹ|گھونٹ)\w*)"
UR_A_GIRL = "(?:خاتون|عورت|لڑکی|دوشیزہ|طالبہ|ملازمہ|بیوہ|دلہن|(?:دو|تین|چار|[2-4]) ?خواتین)"
UR_FILMED = "(?:ویڈیوز?|وڈیوز?|تصویر|تصاویر)"
UR_QUARREL = r"(?:تناز|جھگڑ|رنجش|ناچاق)\w*"
UR = {
    "sexual violence": (
        r"زیادتی(?:وں|اں)?|جنسی|ریپ|زنا|عصمت(?:یں|وں)?|ہراساں|ہراسگی|ہراسانی|ہراسمنٹ|بد ?فعلی|بد ?اخلاقی|نازیبا|آبرو ?ریزی|بے ?آبرو|دست درازی|جسم فروشی|فحش|فحاشی|برہنہ|عریاں|عریانی",
        rf"(?:قابل اعتراض|غیر ?اخلاقی|نجی|ذاتی|خفیہ) {UR_FILMED}|{UR_FILMED}(?: \S+){{0,8}} بلیک ?میل\w*|بلیک ?میل\S*(?: \S+){{0,8}} {UR_FILMED}"),
    "family and honor": (
        r"غیرت (?:کے|پر|میں آ\w*|کا معامل\w*|کی بنا|کی خاطر|کی وجہ)|کارو ?کاری|سیاہ ?کاری|بد ?کاری|کالا ?کالی|کار(?:ی|و) قرار|ونی|سوارہ|وٹہ ?سٹہ|جہیز",
        r"تیزاب (?:گردی|(?:پھینک|ڈال|پلا|پی)\w*|سے (?:حمل|جھلس|جلا)\w*)|(?:ناجائز|غیر ازدواجی) (?:تعلق|تعلقات|مراسم)|(?<!سے )(?<!نا )آشنا (?:نے|کے|کو|کی|سے|پر|سمیت)",
        rf"(?:کم ?عمر|کم ?سن)ی?(?: کی| میں)? (?:شادی|شادیوں|شادیاں|نکاح)|چائلڈ میرج|(?:جبری|زبردستی|محبت|پسند|لو|کورٹ)(?: کی| کا| سے)? (?:شادی|شادیوں|شادیاں|نکاح|میرج)|شادی سے انکار|رشت(?:ہ|ے) (?:نہ دینے|نہ ملنے|سے انکار|ک[اے] {UR_QUARREL})|گھر سے بھاگ\w*",
        rf"گھریلو (?:{UR_QUARREL}|تشدد|لڑائی|تلخی|کشیدگی|اختلافات?|حالات|پریشانی|پریشانیوں)|خاندانی {UR_QUARREL}",
        rf"{UR_WOMEN}(?: \S+){{0,4}} {UR_KILLED}|(?:قتل|تشدد)(?: \S+){{0,4}} {UR_WOMEN}",
        rf"(?:{UR_WOMEN}|{UR_MEN}) (?:نے|کے ہاتھوں|کی فائرنگ سے)(?: \S+){{0,5}} (?:{UR_WOMEN}|{UR_MEN}|{UR_CHILD}|خاندان)(?: \S+){{0,5}} {UR_KILLED}"),
    "faith": (
        r"توہین (?:مذہب|رسالت|قرآن|صحابہ|اہل ?بیت|مقدس\w*|شعائر)|گستاخ\w*|بے ?حرمتی|قادیانی\w*|احمدی(?:ہ|وں)?(?! نژاد)|جبری تبدیلی?|تبدیلی ?مذہب|مذہب (?:کی )?تبدیلی?|نو ?مسلم(?:وں)?",),
    "children": (
        r"کم ?سن(?:وں|ی)?|نا ?بالغ(?:وں|ان|ہ)?|بچی|بچیوں|بچیاں|نو ?مولود(?:وں)?|نوزائید\w*|شیر ?خوار(?:وں)?|نو ?عمر(?:وں|ی)?|چائلڈ (?:لیبر|ابیوز|پورن\w*)",
        rf"(?:معصوم|(?<!سے )کم ?عمر) (?:{UR_CHILD}|دلہن|(?:طالب|بہن|بھائی|ملازم)\w*)|ننھ(?:ا|ی|ے) (?:{UR_CHILD}|شہید\w*|کلی|پری|پھول)|(?:ماہ|دن|ہفتے) (?:کا|کی|کے) {UR_CHILD}",
        rf"سالہ (?:{UR_CHILD}|طالب\w*|معصوم|ننھ(?:ا|ی|ے))|{UR_YOUNG} ?سالہ (?:ملازمہ?|ملزم|(?:بہن|بھائی|پوت|نواس|بھتیج|بھانج)\w*|نوجوان|(?!{UR_SPAN})(?:\S+ ){{1,5}}(?:جاں بحق|ہلاک|زخمی|قتل|لاپت[ہا]|اغوا|جان کی بازی|دم توڑ|(?:جھلس|ڈوب)\w*))",
        r"بچ(?:ہ|ے|وں) (?:سے (?:مشقت|بھیک|جبری)|پر (?:\S+ ){0,2}تشدد|کو (?:تشدد|اغوا|قتل|فروخت)|ک[ےای] (?:اغوا|قتل|لاش|لاشیں|لاشوں|نعش|نعشیں|فروخت)|اغوا|لاپت[ہا]|قتل|بازیاب)",
        r"(?:بچہ|لڑکا) (?:\S+ ){0,5}(?:جاں بحق|ہلاک|لاپت[ہا]|اغوا|(?:جھلس|ڈوب)\w*|قتل|بازیاب|دم توڑ)",
        # "17-year-old Hamid, son of Bilal", and "among them are 8-year-old Hamid, 7-year-old Bilal"
        rf"{UR_AGED}\S+(?: \S+){{0,2}} (?:ولد|بنت)|{UR_AGED}(?:\S+ ){{1,15}}شامل|بچ(?:ہ|ی|ے|وں) (?:کو )?حفاظتی تحویل"),
    "self-harm": (
        r"خود ?کشی(?:وں|اں)?|خود ?سوزی|پھند(?:ا|ے|ہ)|اپنی جان لے|اپنی زندگی کا خاتمہ|موت کو گلے|پنکھے سے (?:لٹک|جھول)\w*|گلے میں (?:رسی|دوپٹہ|ڈوپٹہ)",
        r"زہریل(?:ی|ے|ا) (?:گولی|گولیاں|گولیوں|دوا\w*|سپرے|اسپرے|چیز)|گندم (?:میں رکھنے )?(?:کی|والی) (?:گولی|گولیاں|گولیوں)|زہر (?:کھا|پی|نگل)\w*|خود کو (?:آگ|گولی|پھانسی|زہر|(?:جلا|پھند)\w*)"),
    "health and identity": (
        r"ایچ ?[آا]ئی ?وی|ایڈز|(?:خواجہ ?سرا|ٹرانس ?جینڈر|مخنث|ہیجڑ|ہم ?جنس)\w*|اسقاط ?حمل|(?:ذہنی|دماغی|نفسیاتی) (?:بیمار|مریض\w*|معذور\w*|مرض)|ذہنی توازن",),
}

# Looser wordings of the same kinds, which count only in the headline and the first lines: there a report tells what happened.
# Further down the same words mostly belong to an earlier event, a film or a speech. And only at home: they would fit much of
# the world's news. Left out are the countries where many Pakistanis live, for a crime at home can have come from there.
LEAD_LENGTH = 500
ABROAD = {
    "en": (r"\b(?:America\b|Australia|Bangladesh|Brazil|California|China\b|Chinese|Colombia|Egypt|France\b|Gaza|Houthi|India\b|Indonesia|Ireland|Islamophob|Israel|Japan"
           r"|Kenya|Leban|Mexico|migrants?\b|Minneapolis|Modi\b|Myanmar|Nepal|New York|Nigeria|Palestin|Peru\b|Philippines|Russia|Somali|South Africa|South Korea|Sri Lanka|Sudan|Sweden"
           r"|Swedish|Swiss\b|Switzerland|Syria|Texas|Thailand|Trump\b|UNICEF|Ukrain|United States|Venezuela|West Bank|Yemen)|\b(?-i:US)(?![\w$])",),
    "ur": (r"امریک[ہای]|آسٹریلیا|آئرلینڈ|بنگل[ہا] ?دیش|برازیل|بھارت (?:میں|ک[ےی])|بھارتی (?:ریاست|شہر|میڈیا)|تارکین|تھائی لینڈ|ٹرمپ|جاپان|جنوبی (?:افریقہ|کوریا)|چین (?:میں|ک[ےی])|حوثی|روس (?:میں|ک[ےی])"
           r"|سری لنکا|سوڈان|صومالی\w*|غزہ|اسرائیل\w*|فرانس|فلپائن|فلسطین\w*|کولمبیا|کینیا|لبنان|مغربی کنارے|مودی|میانمار|میکسیکو|نائجیریا|نیپال|وینزویلا|یمن|یوکرین",),
}
# Several children, of whom reports say that they died. Not "father of three children", no larger numbers (those are of wars and
# years), nobody only hurt, and not of an epidemic or in figures.
NO_FIGURES = r"\A(?![\s\S]*\b(?:dengue|diphtheria|malnutrition|measles|pneumonia|virus|annually|every (?:day|year)|per (?:day|year)))"
FEW = r"(?<!father of )(?<!mother of )(?<!parents of )(?<![\d.,])(?:both|several|[2-9]|1\d|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
KIDS = r"(?:children|kids|boys|girls|siblings|minors|pupils|school ?(?:boys|children|girls)|students|sisters)\b(?! of|')(?!,? (?:\w+ ){0,2}(?:hurt|injur\w+|rescued|sav\w+|surviv\w+|sustain\w+|wounded))"
DIED = r"(?:burnt|burned|buried|crushed|dead|die[ds]?|drown(?:ed|s)?|electrocuted|killed|martyred|perish(?:ed)?|los[et] their lives|swept away)\b"
OF_HIS = "(?: (?:(?:his|her|their|own)(?: (?:ailing|estranged|only|pregnant|teenage|young))?|real|elder|younger|elderly|old|maternal|paternal))+"
A_GIRL = "(?:woman|girl|lady|housewife|bride|widow(?! of)|(?:two|three|four|[2-4]) (?:girls|women))"
# Who is caught for a killing in the family. Not "the minister's son".
DOER = r"(?<!'s )(?:(?:ex-)?(?:husband|wife)|in-laws|relatives?|(?:step)?(?:brother|cousin|daughter|father|mother|nephew|sister|son|uncle)(?:-in-law)?)"
CAUGHT = "(?:arrested|booked|detained|held|in custody|nabbed)"
# As in English. "بچے سمیت" is one child, and "بچوں کی لڑائی" a children's quarrel over which others were killed.
UR_NO_FIGURES = r"\A(?![\s\S]*(?:خسرہ|وائرس|غذائی|نمونیا|خناق|روزانہ|سالانہ|ہر سال))"
UR_FEW = r"(?:(?<!\d)(?:[2-9]|1\d)(?!\d)|(?<!\w)(?:دو|تین|چار|پانچ|چھ|چھے|سات|آٹھ|نو|دس|گیارہ|بارہ|دونوں|کئی|متعدد))"
UR_KIDS = r"(?:بچے(?! سمیت)|بچوں|بچیاں|بچیوں|لڑکے|لڑکوں|لڑکیاں|لڑکیوں|طلبہ|طلباء?|طالبات|بہن ?بھائی(?:وں)?|بہنیں|بہنوں)(?! ک[اےی] (?:باپ|والد|ماں|لڑائی|جھگڑ\w*|تناز\w*|معمولی|پسندیدہ))(?! (?:\S+ )?زخمی)"
UR_DIED = (r"(?:جاں ?بحق|کچل\w*|ہلاک|ڈوب (?:کر|گئ\w*)|ڈوبنے|دم توڑ\w*|لاپت[ہا]|لاش(?:یں|وں)|نعش(?:یں|وں)|(?:جان|زندگی) کی بازی|چل بس\w*"
           r"|لقم[ہۂ] ?اجل|نذر ہو\w*|موت کے منہ)")
UR_VIOLENCE = rf"(?:{UR_KILLED}|گولی(?:اں|وں) (?:مار\w*|سے)|کاٹ (?:ڈال|دی)\w*|کو مار کر|پر (?:\S+ ){{0,3}}(?:حملہ|فائرنگ|وار)|زہر دے\w*)"
UR_FEUD = r"(?:(?:جھگڑ|رنجش|ناچاق)\w*|تنازع(?:ہ|ے)?|چپقلش|لڑائی)"  # not the plural "تنازعات", which laws and courts speak of
LEAD = {
    "en": (
        rf"\b(?:circulat|leak|post|shar|upload)\w*(?: \w+)? (?:ex-wife|girl|student|woman)'s {FILMED}\b|\b(?:filmed|filming)(?: (?!by|of)\w+){{0,2}} (?:female|girls?|wom[ae]n)\b",
        r"\bmarr\w+(?: \w+){0,5} own (?:will|accord)\b|\b(?:refus|reject|spurn|turn\w* down)\w*(?: \w+){0,3} (?:marriage proposal|rishta|to marry)\b|\brefus\w* marriage\b|\b(?:reject|spurn)\w* (?:her|his) advances\b",
        r"\b(?:attack|kill|murder|shot|stabb)\w*(?: \w+){0,3} (?:after|for|over)(?: \w+){0,3} (?:marriage|rishta)\b",
        rf"\b(?:abus|assault|molest)\w*(?: \w+){{0,2}} {WOMEN}\b|\bleaked (?:\w+ )?{FILMED} (?:of|shows?) (?:\w+ )?(?:actress|girl|student|tik-?toker|woman)\b|\b(?:buy|bought|sell|sold)\w* (?:an? |his |her )?(?:bride|daughter|wife)\b",
        rf"\bdrown(?:s|ed|ing)? (?:his |her |their )?(?:\w+ )?(?:bab(?:y|ies)|child(?:ren)?|daughters?|kids|sons?|wife)\b|\b(?:{WOMEN}|in-laws|nephews?|relatives|sons)(?: allegedly)? (?:axes?|beats?|thrash(?:es)?)\b",
        rf"\b(?:batter|beat|bludgeon)\w*(?:(?: \w+){{0,2}} {WOMEN}| (?:his|her|their|own)(?: \w+)? {MEN})\b",
        # "two real brothers" or "two of his brothers", and "man kills two brothers", but not "gunmen kill two brothers"
        rf"\b(?:{VIOLENCE})(?: dead)?(?: {FEW}(?: of)?)?{OF_HIS}(?: {FEW})? (?:{MEN}|in-laws|relatives?)\b(?! of)|\b(?:{VIOLENCE})(?: {FEW})? (?:in-laws|relatives?)\b|\b(?:father|husband|man|woman|youth) (?:{VIOLENCE})(?: dead)?(?: {FEW})? (?:{MEN}|in-laws|relatives)\b(?! of)",
        rf"\b(?:argument|dispute|feud|fight|fought|quarrel\w*|row|scuffle|tiff)(?: \w+){{0,2}} with (?:(?:his|her|their|own) )?{KIN}\b(?! of)|\b(?:axe[sd]?|hack(?:s|ed))(?: (?:to death|his|her|their|own))* {KIN}\b",
        rf"\bmurders? of{OF_HIS} {KIN}\b(?! of)|\b(?:{VIOLENCE}) (?:his|her|their)(?: \w+){{0,3}} relatives?\b",
        rf"\b{KIN}(?: allegedly| reportedly)? open(?:s|ed)? fire\b|\battack(?:s|ed|ing)? (?:in-laws|wife|(?:his|her|their|own)(?: [\w-]+){{0,2}} {WOMEN})\b|\bopen(?:s|ed|ing) fire (?:at|on) (?:in-laws|relatives|(?:his|her|their|own)(?: [\w-]+){{0,2}} {KIN})\b",
        rf"\b(?:{WOMEN}|{A_GIRL})'s (?:\w+ )?(?:body|corpse|throat|(?:killing|murder)(?! of))\b|\bnewly[- ]?(?:wed|married)\b[^.\n]{{0,60}}\b(?:dead|death|die[ds]|killed|murder\w*)\b|\bmak(?:e|ing)(?: \w+){{0,3}} {FILMED}(?: \w+)? viral\b",
        rf"\b{WOMEN}(?: \w+){{0,4}} (?:found dead|gunned down|murdered|shot dead|slain|stabbed|strangled|tortured)\b",
        rf"\b(?:killed|murdered|slain|shot|gunned|stabbed|axed|strangled|tortured|burnt|burned|beaten|poisoned|attacked|assaulted|dead|firing|gunfire)(?:,? \w+){{0,4}},? (?:by|at the hands of)(?: (?:an?|the|his|her|their|own|real|elder|younger|two|three|four|[\w-]+'s))* {KIN}\b",
        # "his nephews' firing", "the husband's killers", but not "the brothers' murder", who are only the victims
        rf"\b{KIN}'s? (?:bullets?|firing|gunfire)\b|\b(?:{WOMEN}|father|in-laws|parents)'s? (?:killers?|killing|murder(?:ers?)?)\b|\b(?:hir|paid)\w*(?: \w+){{0,2}} (?:assassins?|hitm[ae]n|killers?|shooters?)(?: \w+){{0,4}} {KIN}\b",
        rf"\b(?:killed|murdered|axed|shot|stabbed|strangled|dead|death)\b[^.\n]{{0,60}}\b(?:{DOER}|sons|brothers|cousins|nephews)(?: \w+)? {CAUGHT}\b|\bin-laws(?: \w+)? (?:accused|blamed|{CAUGHT})\b",
        rf"(?<!, )(?<!and ){DOER}(?:,? \w+){{0,4}} {CAUGHT} (?:for|in|over)(?: [\w'-]+){{0,6}} (?:death|{VIOLENCE})",
        r"\bcouples?(?: \w+){0,3} (?:axed|found dead|gunned down|hacked|murdered|shot dead|slain|stabbed|strangled)\b|\b(?:(?:killing|murder|slaying)s? of|murder(?:ed|s|ing)?|strangl\w*|shot dead|gunn?(?:ed|s) down)(?: (?!against|case)\w+){0,3} couple\b(?! of)",
        r"\brunaway (?:bride|couple|girl|wife|woman)|\blovers(?: \w+)? (?:found dead|gunned down|hacked|murdered|shot dead|slain)\b|\b(?:jilted|rejected|spurned) (?:lover|suitor)",
        rf"\b(?:dump|fling|push|threw|throw)\w*(?: \w+){{0,3}} (?:{KIN}|bab(?:y|ies)|child(?:ren)?|girls?|newborn)(?: \w+)? (?:from|in|into|off)(?: \w+){{0,3}} (?:canal|dam|fire|garbage|river|roof|train|well)\b",
        rf"\b{A_GIRL}(?:,? \w+){{0,3}},? (?:abducted|axed|beaten|burn(?:ed|t) alive|dragged|found dead|hacked|gunned down|in chains|kidnapped|killed\b[^.\n]{{0,60}}\b(?:firing|gunfire|gunmen|shooting)|murdered|paraded|set ablaze|set on fire|shot (?:dead|in|by)|slain|sold (?:for|into|to)|stabbed|strangled|stripped|thrashed|tortured)\b",
        rf"\b(?:abduct\w*|axed?|hacked|kidnap\w*|murder\w*|set\w* fire to|stab\w*|strangl\w*|thrash\w*|tortur\w*|missing|gunn?(?:ed|s) down|shot dead|shoots?(?: dead)?)(?: (?!and\b)[\w-]+){{0,3}} {A_GIRL}\b(?! (?:cop|constable|officer|police))",
        r"\btik-?toker(?:,? \w+){0,6} (?:abducted|found dead|gunned|killed|murdered|shot|strangled)\b|\b(?:abduct|gunn?(?:ed|s) down|kill|murder|shot)\w*(?: \w+){0,3} tik-?toker\b",
        r"\bnose(?: \w+){0,3} (?:chopped|cut)\b|\b(?:chop|cut)\w*(?: off (?:her|his|their)| (?:off )?(?:\w+ )?(?:girl|wife|woman)'s) (?:ears?|fingers?|hair|hands?|lips|nose)\b",
        r"\b(?:bible|holy book|koran|quran)(?: \w+){0,4} (?:ablaze|burnt?|burned|set on fire|thrown|torn)\b|\b(?:burn|set\w* fire to|tear|throw|tore)\w*(?: \w+){0,5} (?:bible|holy book|koran|quran)\b",
        r"\binsult(?:ed|ing) (?:\w+ ){0,2}(?:companions|holy|islam|prophet|quran|religio\w+)\b|\b(?:beaten|dismissed|killed|sacked|tortured) for (?:not|refus\w* to) convert",
        r"\b(?:church|gurdwara|mandir|temple)(?: \w+){0,3} (?:burnt|damaged|demolished|ransacked|torched|vandali[sz]ed)\b"
        r"|\bmob\b[^.\n]{0,60} (?:christian|church|gurdwara|hindu|mandir|temple)|\b(?:abduct|beat|dismiss|evict|expel|kidnap|sack|terminat|thrash)\w*(?: \w+){0,3} (?:christian|hindu|sikh)s?\b"
        # Not "Christian" alone, also a first name.
        r"|\b(?:christians|hindus|sikhs|(?:christian|hindu|minority|sikh)(?: \w+)? (?:boy|couple|doctor|family|girl|labourer|man|nurse|shopkeeper|student|teacher|trader|woman|worker|youth)s?)(?: \w+){0,3}"
        r" (?:abducted|attacked|beaten|dismissed|evicted|expelled|fired|forced|harassed|killed|kidnapped|missing|murdered|sacked|shot|terminated|thrashed|tortured|(?:\w+ )?convert(?:ed|s))\b",
        rf"\b{YOUNG}[- ]years?[- ]old (?:abducted|beaten|crushed|dead|die[ds]|drown(?:ed|s)|falls|fell|found|kidnapped|killed|missing|raped|recovered|shot|tortured)\b",
        rf"\b(?:abduct|abus|assault|kidnap|kill|molest|murder|rap(?:e|ing)|strangl|thrash|tortur)\w*(?: an?| the| his| her)? {YOUNG}[- ]years?[- ]old\b(?! (?:animal|bear|bull|cat|conflict|dog|elephant|horse|law|leopard|lion|tiger))",
        rf"\b(?:boy|brother|child|cousin|daughter|girl|help|maid|nephew|niece|pupil|sister|son|student|worker), (?:aged )?(?:[1-9]|1[0-7]),(?! ?\d)|\b(?:brothers|cousins|siblings|sisters),? aged {YOUNG}\b",
        r"\b(?:bab(?:y|ies)|boys?|child(?:ren)?|girls?|kids?|pupils?)(?: \w+){0,2} (?:assaulted|poisoned|run over|shot dead|strangled)\b",
        rf"{NO_FIGURES}[\s\S]*?\b{FEW}(?: (?!women)[\w-]+){{0,2}} {KIDS}(?:,? [\w-]+){{0,6}},? (?:{DIED}|missing\b)",
        rf"{NO_FIGURES}[\s\S]*?\b(?:{DIED}|lives\b|deceased\b|fatalities\b|(?:death )?toll\b)(?:,? (?!hurt|injur|wound)[\w-]+){{0,10}},? includ\w+(?: (?!hurt|injur|wound)[\w-]+){{0,10}}? {FEW}(?: (?!women)[\w-]+){{0,2}} {KIDS}",
        rf"{DIED}[\s\S]{{0,250}}(?-i:\b[A-Z][a-z]+), (?:aged )?(?:[1-9]|1[0-7])(?:[,.;)](?! ?\d)| and\b)|\b(?:pupils?|students?)(?: \w+){{0,3}} (?:{DIED})|\b(?:kill|crush)\w*(?: \w+){{0,3}} (?:pupil|student)\b",
        rf"\b(?:dead|deceased|injured|victims?)\b[^.\n]{{0,80}}(?:\b{YOUNG}[- ]years?[- ]old\b|(?-i:[A-Z][a-z]+),? ?\((?:aged )?(?:[1-9]|1[0-7])\))",
        rf"{NO_FIGURES}[\s\S]*?\b(?:{DIED}|bodies|claim\w* the lives|crush\w*|deaths? of|kill\w*)(?: [\w-]+){{0,5}} {FEW}(?: (?!women)[\w-]+){{0,2}} {KIDS}",
        rf"{NO_FIGURES}[^\n]*(?<!women and )(?<!of two )(?<!of three )(?<!of four )(?<!of five )(?<!of six )(?<!of \d )\b(?!boys|girls){KIDS}[^\n]* {DIED}",
        rf"(?<!women and )\b(?:boys|children|girls|kids|pupils|siblings|students)(?: [\w-]+){{0,4}} (?:buried|trapped)\b",
        r"\b(?:madrass?ah?|school|seminary|tuition)(?: \w+){0,2} (?:building|roof|wall)(?: \w+){0,3} collaps|\bcollaps\w*(?: \w+){0,4} (?:madrass?ah?|school|seminary|tuition)\b",
        rf"\bbod(?:y|ies) of (?:(?:an?|another|the|married|missing|unidentified|young|{YOUNG}[- ]years?[- ]old|\d+[- ]years?[- ]old) )*{A_GIRL}\b",
        r"\b(?:baby|boy|child|girl|infant)'s (?:\w+ )?(?:body|corpse|remains) (?:\w+ ){0,2}(?:discovered|dumped|exhumed|fished|found|recovered|retrieved|thrown)\b|\b(?:find|found|recover\w*|retriev\w*) (?:\w+ ){0,2}(?:baby|boy|child|girl|infant)'s (?:\w+ )?(?:body|corpse|remains)\b",
        r"\bbod(?:y|ies) of (?:(?:an?|the|both|two|three|four|five|six|abducted|minor|missing|young) )*(?:baby|boy|child|girl|infant|kid|sibling)",
        r"\bmaids?(?:,? \w+,?){0,4} (?:abus|beat|dead|died|killed|thrash|tortur)\w*|\b(?:abus|beat|thrash|tortur)\w*(?: \w+){0,3} (?:maids?|domestic (?:help|worker))\b",
        r"\b(?:cleric|instructor|principal|qari|teacher|tutor|warden)s?(?: \w+){0,6} (?:abus|assault|beat|thrash|tortur|touch)\w*(?: \w+){0,4} (?:boy|child|girl|pupil|student)",
        rf"\b(?:boy|child|girl|pupil|student)s?(?: [\w-]+){{0,5}} (?:beaten|punish\w*|thrashed|tortured)(?: [\w-]+){{0,4}} (?:cleric|madrass?ah?|principal|qari|school|seminary|teacher|warden)\b|\bbegg\w*(?:[:,]? \w+){{0,3}}[:,]? {FEW} (?:boys|children|girls|kids)\b",
        r"\bend(?:s|ed|ing)? (?:own )?life\b(?! (?:imprison|sentence|term))|\bschizophreni|\bpsychiatric patient|\bunsound mind",
        # "hanged" alone is also an execution.
        r"\b(?:body|bodies|corpse|found)(?: \w+){0,3} hang(?:ed|ing)\b|\bhang(?:ed|ing) from (?:an? |the )?(?:\w+ )?(?:ceiling|fan|noose|roof|rope|tree)\b",
        rf"\bjump\w*(?: \w+){{0,2}} (?:from|off)(?: [\w-]+){{0,4}} (?:bridge|building|floor|flyover|roof|rooftop|storey|tower)\b|\bthreaten\w* to jump\b|\bjump\w* to (?:his|her|their) death"
        rf"|\b(?:{A_GIRL}|couple|man|mother|youth)(?: \w+){{0,3}} jump\w*(?: \w+){{0,2}} (?:in|into)(?: [\w-]+){{0,3}} (?:canal|dam|river|(?<!as )well)\b",
        r"\b(?:drinking|drinks|takes?|taking)(?: \w+){0,3} (?:acid|pesticide|poison|wheat pill)|\bswallow\w*(?: \w+){0,2} (?:pills|tablets)\b"),
    "ur": (
        rf"(?:اداکارہ|گلوکارہ|ٹک ?ٹاکر|{UR_A_GIRL}) (?:\S+ ){{0,3}}لیکڈ? {UR_FILMED}|کپڑے (?:پھاڑ|اتار|اتروا)\w*|(?:لڑکوں|لڑکیوں|طالبات|بچوں) (?:سے|کے ساتھ) بد ?سلوکی",
        r"عزت (?:لوٹ (?:لی|لینے|کر)|لوٹنے|پر (?:ہاتھ|ڈاک[اہ]))|(?:درندگی|ہوس) کا نشانہ|(?:لڑک(?:ی|یوں)|طالب(?:ہ|ات)|خاتون|خواتین) (?:سے|کو|کے ساتھ) (?:\S+ ){0,2}(?:چھیڑ ?(?:چھاڑ|خانی)|تنگ کر\w*)",
        r"(?:لڑک(?:ی|یوں)|سہیلی|طالب(?:ہ|ات)|خاتون|خواتین) کو (?:\S+ ){0,4}بدنام|وائرل کرنے کی (?:\S+ )?دھمک\w+",
        rf"(?:لڑک(?:ی|یوں)|طالب(?:ہ|ات)|خاتون|خواتین|سابقہ (?:بیوی|اہلیہ|منگیتر)) (?:\S+ ){{0,3}}{UR_FILMED} (?:\S+ ){{0,4}}(?:وائرل کر\w*|لیک|اپ ?لوڈ|شیئر کر\w*|ڈالن\w*|لگان\w*|پھیلا\w*|بنا\w*)",
        rf"(?:خاندانی|سسرالی) (?:چپقلش|لڑائی)|(?:سسرالی|وراثتی|وراثت کے) {UR_FEUD}|(?:نند|بھابھی)(?: \S+){{0,3}} {UR_FEUD}|بہو (?:\S+ ){{0,3}}(?:جھلس\w*|جل (?:کر|گئی)|جلا (?:دی|ڈالی|کر))|سسرالی(?:وں)? (?:پر|کے خلاف)(?: \S+){{0,3}} (?:مقدمہ|الزام)",
        rf"مقتولہ|مقتولات|{UR_A_GIRL} ک(?:ے قتل|ی اغوا\w*|[اے] گلا)|(?:{UR_WOMEN}|{UR_A_GIRL}|نوبیاہتا) (?:\S+ ){{0,3}}پراسرار|{UR_WOMEN} کی (?:\S+ ){{0,3}}(?:لاش|نعش)|{UR_A_GIRL} کی (?:(?!شناخت)\S+ ){{1,4}}(?:لاش|نعش)|(?:لڑکی|دوشیزہ|طالبہ) کی (?:لاش|نعش)",
        r"(?:دلہن|لڑکی|خاتون|بچ(?:ے|ی)) کی قبر کشائی|(?:پریمی|پسند کی شادی کرنے والا|پسند کی شادی کرنے والے) جوڑ(?:ا|ے)|جوڑ(?:ا|ے)(?: \S+){0,6} نکاح ?نامہ",
        rf"{UR_KIN} سے (?:\S+ ){{0,2}}(?:{UR_FEUD}|تکرار|لڑ کر)",
        rf"رشت(?:ہ|ے) ?داروں (?:میں|کے (?:درمیان|مابین)|سے|کی) (?:\S+ ){{0,3}}(?:تلخ کلامی|تکرار|فائرنگ|{UR_FEUD})",
        rf"فائرنگ(?: \S+){{0,6}} (?:{UR_A_GIRL}|{UR_WOMEN}) (?:کو )?(?:جاں ?بحق|{UR_VIOLENCE})|(?:{UR_A_GIRL}|{UR_WOMEN}) (?:پر )?فائرنگ",
        # "سالوں" is also "years", so only where it is the brothers-in-law who do it.
        rf"(?:{UR_KIN}|سالوں) (?:نے|کے ہاتھوں|کی فائرنگ سے)(?: \S+){{0,5}} \d*(?:{UR_KIN}|{UR_CHILD}|خاندان)(?: \S+){{0,5}} {UR_VIOLENCE}",
        rf"(?:{UR_KIN}|سالوں) (?:کی (?:مبینہ )?فائرنگ|کے ہاتھوں(?: \S+){{0,5}} (?:{UR_VIOLENCE}|اغوا|جاں ?بحق|زخمی))|(?:{UR_WOMEN}|باپ|والد|والدین) ک[اےی] (?:مبینہ )?قاتل\w*|{UR_KIN} ک[ےو] قتل(?: \S+){{0,4}} (?:سازش|سپاری|منصوب)\w*",
        rf"(?<!افراد )(?<!ملزمان )(?<!ڈاکوؤں )(?<!مخالفین )نے (?:\S+ ){{0,3}}(?:اپنے|اپنی|سگے|سگی|حقیقی) (?:\S+ ){{0,2}}(?:{UR_KIN}|{UR_CHILD})(?! ک[ےی] (?:ساتھ|ہمراہ))(?: \S+){{0,4}} {UR_VIOLENCE}(?! ک[ےا] بدل)",
        rf"(?:باپ|والد|والدین|سسر|داماد|بہنوئی|سالے|(?:سگے|حقیقی|سوتیلے|بڑے|چھوٹے) بھائی(?:وں)?) کو (?:\S+ ){{0,3}}(?!تشدد){UR_VIOLENCE}|{UR_KIN} کو (?:\S+ ){{0,3}}{UR_VIOLENCE}(?: \S+){{0,4}} {UR_KIN}|{UR_WOMEN}(?: \S+){{0,4}} {UR_VIOLENCE}",
        rf"(?:{UR_KIN}|{UR_CHILD}|خاتون) کو (?:\S+ ){{0,4}}(?:گھسیٹ\w*|زنجیر\w*|زندہ دفن|ڈبو\w*|(?:آگ|دریا|کنویں|نہر)(?: \S+)? پھینک\w*)|(?:بیوی|اہلیہ|بہو|خاتون|بیٹی|ماں|والدین) کو (?:\S+ ){{0,4}}گھر سے نکال\w*",
        rf"جوڑ(?:ا|ے)(?! سمیت)(?: \S+){{0,4}} (?:قتل|گولی\w*|گلا|لاش(?:یں|وں)?)|(?:{UR_WOMEN}|{UR_A_GIRL}) اور (?:\S+ ){{0,2}}(?:{UR_KIN}|{UR_CHILD}) کی (?:لاش|نعش)(?:یں|وں)?",
        rf"{UR_A_GIRL} (?!سمیت (?:\S+ ){{0,2}}(?:دہشت|خارجی|خوارج))(?:\S+ ){{0,3}}(?:(?:کو|پر) (?:\S+ ){{0,3}}(?:{UR_VIOLENCE}|اغوا\w*)|کا (?:قتل|اغوا\w*)|لاپت[ہا])|{UR_A_GIRL} قتل|لاپت[ہا] (?:\S+ ){{0,2}}{UR_A_GIRL}|(?:{UR_A_GIRL}|بیوی|بیٹی)(?: ک[وی])? (?:فروخت|خریدن\w*|بیچ (?:دی|دیا|ڈالا|ڈالی|کر))",
        rf"ٹک ?ٹاکر\w*(?: \S+){{0,6}} (?:قتل|اغوا|لاش)|لاپت[ہا] ہو(?:نے والی|ئی|گئی) (?:\S+ ){{0,3}}(?:{UR_A_GIRL}|{UR_WOMEN}|ورکر|ٹیچر|نرس|ڈاکٹر|طالبات)",
        r"(?:قرآن(?: پاک| مجید| کریم)? کے|مقدس(?: کتاب(?:وں)? کے)?) (?:اوراق|نسخ\w+|صفحات)(?: \S+){0,4} (?:جلا\w*|شہید|نذر ?آتش|پھاڑ\w*|پھینک\w*)|اوراق جلا\w*|قرآن(?: پاک| مجید| کریم)? (?:کو )?(?:جلا\w*|نذر ?آتش|شہید کر\w*)",
        r"(?:مسیحی|عیسائی)(?:وں)?(?: \S+){0,8} (?:(?:ملازمت|نوکری) سے|برطرف\w*)|(?:مندر|چرچ|گرجا گھر|گورو?دوار(?:ہ|ے))(?: \S+){0,3} (?:توڑ ?پھوڑ|نذر ?آتش|آگ لگا\w*|جلا\w*)"
        r"|(?:چرچ|مسیحی|عیسائی|ہندو|سکھ) (?:\S+ )?(?:بھائی|تاجر|جوڑ|خاتون|خاندان|شہری|طالب|لڑک|مزدور|ملازم|نرس|نوجوان|ورکر)\w*(?: \S+){0,6} (?:اغوا\w*|بے ?دخل|تشدد|حملہ|زدوکوب|فائرنگ|قتل|لاپت[ہا]|فارغ|ہراس\w*)",
        rf"{UR_NO_FIGURES}[\s\S]*?{UR_FEW} ?(?:\S+ ){{0,2}}{UR_KIDS}(?: (?!زخمی)\S+){{0,9}}? ?{UR_DIED}|{UR_DIED}[^\n]{{0,40}}?\Wجن میں (?:(?!زخمی)\S+ ){{0,12}}{UR_FEW} ?(?:\S+ ){{0,3}}(?:بچے|بچیاں)",
        rf"(?:{UR_DIED}|مرنے) (?:(?!زخمی)\S+ ){{0,3}}(?:والوں|افراد) میں (?:(?!زخمی)\S+ ){{0,6}}{UR_FEW} ?(?:\S+ ){{0,2}}{UR_KIDS}|{UR_KIDS} (?:\S+ ){{0,3}}(?:ملبے|مٹی|تودے|چھت|دیوار) (?:تلے|میں|کے نیچے) (?:\S+ )?دب",
        rf"طالب ?علم(?! رہنما)(?: \S+){{0,5}} {UR_DIED}|{UR_DIED}(?: \S+){{0,3}} طالب ?علم",
        rf"{UR_DIED}[\s\S]{{0,250}}(?:شناخت|متوفی|مقتول|مرنے وال\w+)(?: \S+){{0,4}} (?<!\d)(?:[1-9]|1[0-7]) ?سالہ(?! {UR_SPAN})",
        rf"{UR_NO_FIGURES}[\s\S]*?{UR_FEW} ?(?:\S+ ){{0,2}}{UR_KIDS}(?: (?!زخمی)\S+){{0,4}} شہید|والوں میں (?:(?!زخمی)\S+ ){{0,6}}ایک (?:\S+ )?(?:بچہ|بچی|لڑکا|لڑکی)|بچ(?:ہ|ی) (?:\S+ ){{0,3}}(?:بورنگ|کنویں|گٹر|مین ?ہول|نالے) میں گر",
        r"(?:بچہ|بچی|لڑکا|لڑکی) (?:\S+ ){0,5}(?:چل بس\w*|لقم[ہۂ] ?اجل|زندگی کی بازی|جان سے)",
        r"(?:ٹیوشن|ا?سکول|مدرس(?:ہ|ے)) (?:\S+ ){0,3}(?:چھت|دیوار|عمارت) (?:\S+ )?گر(?:نے|تے|ی|\w*)",
        rf"{UR_NO_FIGURES}[^\n]*(?<!\w)(?<!خواتین )(?<!خواتین اور ){UR_KIDS}[^\n]* {UR_DIED}",
        rf"ذہنی طور پر (?:بیمار|پسماندہ|معذور) (?:{UR_A_GIRL}|{UR_KIN}|{UR_CHILD}|شخص|شہری|ملزم|نوجوان)",
        r"(?:استاد|ٹیچر|معلم|قاری|مولوی|پرنسپل)(?: \S+){0,6} (?:طالب ?علم|طلبہ|شاگرد|بچ(?:ے|وں))(?: \S+){0,4} (?:تشدد|پٹائی|مار ?پیٹ|ڈنڈ\w*|تھپڑ)|جبری مشقت(?: \S+){0,4} بچ(?:ے|وں)",
        r"(?:استاد|ٹیچر|معلم|قاری|مولوی|پرنسپل|مدرس\w+|ا?سکول)(?: \S+){0,4} (?:تشدد|پٹائی|مار ?پیٹ|سزا)(?: \S+){0,4} (?:طالب ?علم|شاگرد|بچ(?:ہ|ے))|(?:ملازمہ|لڑکی|خاتون|بچ(?:ہ|ے)) (?:\S+ ){0,5}کے نشانات",
        # "کر لیا", did it to oneself: "کر دیا" is also what a gas or a flood does.
        r"زندگی (?:ختم|کا خاتمہ) کر ?ل\w+|اپنی جان (?:ختم|کا خاتمہ)|گولیاں نگل (?:کر|لی)\w*|خود پر (?:پٹرول|پیٹرول|تیل|مٹی کا تیل)|(?:لاش|نعش)(?: \S+){0,5} (?:لٹک|جھول)\w*|(?:لٹکی|لٹکتی|جھولتی) (?:ہوئی )?(?:لاش|نعش)",
        r"(?:چھت|درخت|رسی) سے (?:لٹک|جھول)\w*|(?:پل|ٹاور|چھت|عمارت|فلیٹ|منزل) سے(?: \S+){0,2} (?:چھلانگ|کود)\w*|ٹرین کے(?: \S+){0,3} (?:چھلانگ|کود)\w*|کودنے کی دھمکی",
        rf"(?:{UR_A_GIRL}|جوڑ(?:ا|ے)|ماں|شہری|نوجوان)(?: \S+){{0,6}} (?:دریا|ڈیم|کنویں|نہر) میں(?: \S+){{0,2}} (?:چھلانگ|کود)\w*"),
}

# Sindhi and Pashto writers spell a word in several ways. normal() folds the letters, here too, so the lists have one spelling.
# Where Sindhi writers take ڪ and ک, which stay two letters, for each other, both stand in a word.
SD_YOUNG = (r"(?:(?<!\d)(?:[1-9]|1[0-7])|هڪ|ٻن|ٻه|ٽن|ٽي|چئن|چار|پنجن|پنج|ڇهن|ڇهه?|ستن|ست|اٺن|اٺ|نون|نو|ڏهن|ڏهه?|يارن?هن|ٻارن?هن|تيرن?هن"
            "|چوڏن?هن|پن[دڌ]رن?هن|سورن?هن|سترن?هن|ڏيڍ|اڍائي)")
SD_YEARS = f"{SD_YOUNG} ?(?:ورهين|ورهيه|ورهيا|سالن|سال|سالا|ساله)(?: (?:جو|جي|جا|جن))?"
# After "سالن جي" (years of), what isn't a person: a sentence, a plan, a ban ... or "اڳ" (ago) and other words of time.
SD_SPAN = (r"(?:رمانڊ|جسماني|جوڊيشل|معاهد|مد(?:ت|و|ي(?![^\W\d]))|دور|اقتدار|پابندي|سزا|قيد|جيل|وقف|جنگ|پگهار|مهلت|ڌرڻ|اندر|ڪوشش|دوران|لاءِ|خرچ|خاموشي|منصوب|رٿا|تجرب|جدوجهد|حڪومت|حڪمراني|تاريخ|عرص"
           "|شادي|ڪيمپ|بک|اڳ|بعد|پوءِ|کان|تائين|۾)")
SD_GIRL = "(?:نياڻ|نينگر|ڇوڪر|ٻارڙ)(?:ي|يون|ين)"
SD_CHILD = f"(?:ٻار(?:ن|ڙو|ڙا|ڙن)?|ٻچ(?:و|ا|ن)|ٻچڙ(?:و|ي|ا|ن)|(?:نينگر|ڇوڪر)(?:و|ا|ن)?|{SD_GIRL})"
# Not "خاتون اول", the first lady.
SD_WOMAN = ("(?:عورت(?:ون|ن)?|ناري(?:ون)?|نارين|بيوا?هه?|خاتون(?! اول)|خواتين|مسمات|ليڊي|ڪنوار(?:ون|ن)?|محبوب(?:ا|ه)|مقتول(?:ا|ه)"
            "|(?:شاگرد|ڊاڪٽر|استاد|ماستر|اداڪار|رانديگر|پورهيت|وڪيل|جوابدار)ياڻي(?:ون|ن)?)")
# Not "چڱو مڙس" (a notable) and "خشڪ سالي" (drought).
SD_WOMEN = ("(?:زال(?:ون|ن)?|گهر ?واري|(?<!چڱو )(?<!چڱي )(?<!چڱا )مڙس|ماءُ|مائر(?:ن|ون)?|امڙ|والد[هاي]|ڌيءَ|ڌيئر(?:ن|ون)?|ڀيڻ(?:ن|ون)?|ڀينر(?:ن|ون)?|سس|ننهن|نڻان|ڀاڄائي"
            "|(?<!خشڪ )سالي|ڀائي?ٽي|ڀاڻيجي|ماسي|پڦي|چاچي|ناني|ڏاڏي|پوٽي|ڏو?هٽي|م[ڱن]ڱ?يندي)")
SD_MEN = ("(?:پيءُ|والد(?:ين)?|پٽ(?:ن|س)?|ڀاءُ|ڀائر(?:ن)?|ڀائي?ٽ(?:و|يو|ا|ن)|ڀاڻيج(?:و|ا|ن)|چاچ(?:و|ا|ن)|مام(?:و|ا|ي|ن)|سهر(?:و|ي|ا|ن)|سال(?:و|ا)|ڏير(?:ن)?|ناٺي|ڏاڏ(?:و|ا)"
          "|نان(?:و|ا)|سئوٽ(?:ن)?|ماروٽن?|ماساتن?|پوٽ(?:و|ا|ن)|ڏو?هٽ(?:و|ا|ن)|ڀيڻ(?:يو|و)ي?(?:و|ي|ا)|مائٽ(?:ن)?|رشتيدار(?:ن)?|ساهر(?:ا|ن|يجن))")
SD_KIN = f"(?:{SD_WOMEN}|{SD_MEN})"
SD_FEMALE = f"(?:{SD_WOMAN}|{SD_GIRL})"
SD_KILLED = (r"(?:قتل|قاتل\w*|تشدد|مار ?ڪٽ\w*|ماري|ماريو|ماريا|مارڻ|ماريندڙ|مارائ\w*|مارجي|ڪه(?:ي|ندڙ|ڻ|ائ\w*)|ڪٺل|(?:ڳلو|ڳچي|نڙي|ساهه?) (?:گهٽ|دٻا|دٻو|ڪپ)\w*|ساڙ(?:ي|ڻ|يو)|باهه? ڏ\w*"
             r"|پي?ٽرول هار\w*|گهٽ(?:و|ا|ي) ڏ\w*|گول(?:ي|يون) ه[ڻن]\w*|وڍي\w*|ڪهاڙ\w*|چاق(?:و\w*|ن)|ڇر(?:ا|ي|يون|ين|و)|لٺ(?:يون|ين)|زنجير\w*|پراسرار\w*|مشڪوڪ|ڌڙ کان"
             r"|وار (?:ڪر|ڪوڙ|لاه|ڪٽ|پٽ)\w*|نڪ(?: ۽)?(?: ڪن)? (?:ڪٽ|ڪپ|وڍ)\w*|لاش(?:ون|ن)?)")
SD_HARMED = (r"(?:قتل|قاتل\w*|فوت|اجل|مارجي|ماري|ماريو|ٻڏ(?:ي|ڻ|ل)|دٻجي|چيڀاٽ\w*|لتاڙ\w*|ڪچل\w*|سڙي|لاش(?:ون|ن)?|وفات|(?:حياتي|زندگي|جان)(?:ون)? وڃائ\w*|دم ڏ\w*|اغوا|گم(?:شد\w+)?"
             r"|لاپتا|کنڀي|بازياب\w*)")
SD_DEAD = r"(?:قتل|فوت|اجل|مارجي|ماري|ماريو|ٻڏ(?:ي|ڻ|ل)|لاش(?:ون|ن)?|وفات|چيڀاٽ\w*)"
SD_TAKEN = r"(?:اغوا|گم(?:شد\w+)?|لاپتا|کنڀي|بازياب\w*)"
SD_FILMED = "(?:وڊيو(?:ز)?|ويڊيو(?:ز)?|تصوير(?:ون|ن)?)"
SD = {
    "sexual violence": (
        # Not "ميڊيڪل ريپ", who sells medicines.
        r"زيادتي|جنسي|لڄا? ?لٽ\w*|(?<!ميڊيڪل )ريپ|زنا|[هح]راسان|[هح]راساني|[هح]راسمي?نٽ|هيسائ\w*|بد ?فعلي|بد ?اخلاقي|غير ?اخلاقي (?:حرڪت\w*|ڪم\w*|سرگرمي\w*)",
        r"عزت (?:لٽ\w*|تي (?:هٿ|حمل|ڌاڙ)\w*)|نازيبا|آبروريزي|دست درازي|جسم فروشي|اوباش\w*",
        rf"(?:{SD_WOMAN}|{SD_CHILD})(?: \S+){{0,7}} (?:زيادتي(?:ون|ن)|ڏاڍائي|زبردستي|بد ?سلوڪي|بد ?تميزي|بي ?عزت\w*|نامناسب|بدنام|ڇيڙ ?ڇاڙ|تنگ ڪ[رن]\w*|ڪپڙا (?:ڦاڙ|لاه|لهرا)\w*|ورغلائ\w*|غير ?فطري|بي ?آبرو|عصمت)",
        r"درندگي جو|ڳجه\w* ڪئ?مير\w*",
        # Not "پيرين اگهاڙو", barefoot.
        r"فحش|فحاشي|عصمت (?:دري|لٽ\w*|فروشي)|برهن(?:ه|ا)|عريان\w*|ننگ(?:و|ي|ا) ڪر\w*|(?<!پيرين )اگهاڙ(?:و|ي|ا) (?:ڪر|لاش|وڊيو|تصوير)\w*",
        r"(?:زبردستي|زوري) (?:دوستي|لاڳاپ\w*|تعلق\w*)",
        rf"(?:قابل اعتراض|غير ?اخلاقي|نجي|ذاتي|ڳجه\w*|ننگ(?:ي|يون)) {SD_FILMED}|{SD_FILMED}(?: \S+){{0,8}} بليڪ ?مي?ل\w*|بليڪ ?مي?ل\w*(?: \S+){{0,8}} {SD_FILMED}",
        rf"(?:{SD_WOMAN}|{SD_CHILD})(?: \S+){{0,3}} {SD_FILMED}(?: \S+){{0,3}} وائرل|{SD_FILMED}(?: \S+){{0,2}} وائرل ڪر\w*|{SD_FEMALE} جون? {SD_FILMED}"),
    "family and honor": (
        r"غيرت (?:جي (?:نالي|بنياد|معاملي)|۾|تي|سبب)|[ڪک]ارو ?[ڪک]اري|[ڪک]ارنهن|سياهه? ?[ڪک]اري|بد ?[ڪک]اري|ڪار(?:و|ي) (?:قرار|ڄاڻائ\w*|سڏ\w*|ڪري (?:قتل|مار)\w*|جي الزام)|ڪارپ",
        "س(?:ڱ|نگ) ?چٽي|سڱ|سڱاوتي|وٽ(?:و|ي) ?سٽ(?:و|ي)|جهيز|ڏاج|ڏيج",
        r"تيزاب (?:گردي|حمل\w*|هار\w*|اڇل\w*|پي\w*|سان)|ناجائز (?:تعلق\w*|لاڳاپ\w*)|(?:عاشق|معشوق|آشنا) (?:سان|هٿان|سميت|ساڻ)",
        r"(?:گهٽ|ڪم|ننڍي) ?(?:عمر|ڄمار)\w*(?: \S+){0,2} (?:شادي\w*|پرڻ\w*|نڪاح)|چائلڊ ميرج\w*",
        r"(?:جبري|زبردستي|زوري|پسند|محبت|پيار|لو|ڪورٽ)(?: جي| جو| سان)? (?:شادي(?:ون|ن)?|پرڻ\w*|نڪاح|ميرج)|پريمي|نڪاح مٿان نڪاح|(?:شادي|پرڻي|نڪاح) کان انڪار\w*",
        rf"گهوٽ(?: \S+){{0,4}} {SD_KILLED}|رشت(?:و|ي)(?: \S+){{0,4}} (?:نه ڏ\w*|انڪار|تڪرار|وٺڻ|گهر\w*)|گهر(?:ان| مان| کان) ڀ[ڄڳ]\w*",
        rf"{SD_FEMALE}(?: \S+){{0,4}} (?:پرڻ(?:ي|و)|نڪاح|شادي)(?: \S+){{0,4}} (?:جهيڙ\w*|تڪرار\w*|ڦڏ\w*|ٽوڙ\w*)|{SD_FEMALE}(?: \S+){{0,3}} فرار",
        r"(?:گهريلو|گهرو|خانداني|زال ۽? ?مڙس(?: ۾| وچ ۾)?) (?:اڻ ?بڻت|تڪرار\w*|جهيڙ\w*|جهڳڙ\w*|تشدد|پريشاني\w*|اختلاف\w*|رنجش|ناچاقي|حالتن)",
        # "گهرو معاملا" are also the home affairs of a government, so only where they are the reason.
        rf"(?:گهريلو|گهرو|خانداني) معامل(?:ي|ن|و) (?:تان|تي|سبب|کان|جي ڪري)|پنهنج(?:و|ي|ا) (?:\S+ ){{0,2}}{SD_KIN}(?: \S+){{0,3}} (?:تڪرار|جهيڙ|دشمني)\w*",
        # Not "مارجي" (died) before a woman: the dead of a war or an attack are counted like that.
        rf"(?:{SD_WOMEN}|{SD_WOMAN})(?! سميت (?:\S+ ){{0,2}}دهشتگرد)(?: \S+){{0,4}} (?:{SD_KILLED}|سڙ(?:ي|ڻ|ل)\w*)|(?:(?!مارجي){SD_KILLED}(?: \S+){{0,4}}|مارجي ويل(?: \S+)?) (?:{SD_WOMEN}|{SD_WOMAN})",
        "مقتول(?:ا|ه)",
        rf"(?:{SD_KIN}|سوٽ) (?:جي )?هٿان|{SD_KIN} سان(?: \S+){{0,2}} (?:جهيڙ|تڪرار|جهڳڙ)\w*|{SD_KIN} جي فائرنگ|{SD_KIN} (?:جو|پاران|طرفان|جي) (?:\S+ )?حمل(?:و|ي)|{SD_WOMAN}(?: \S+){{0,3}} {SD_KIN} خلاف",
        rf"{SD_KIN} (?!۽ )(?:\S+ ){{0,3}}{SD_KIN} (?:کي|تي|مٿان)(?: \S+){{0,6}} {SD_KILLED}",
        rf"(?:پنهنج(?:و|ي|ا)|سڳ(?:و|ي|ا)) (?:\S+ ){{0,2}}{SD_KIN}(?: \S+){{0,6}} {SD_KILLED}|{SD_KILLED}(?: \S+){{0,2}} سڳ(?:و|ي|ا) {SD_KIN}",
        rf"{SD_KIN}(?: \S+){{0,3}} (?:ظلم|ڌمڪي(?:ون|ن)?|زيادتي(?:ون|ن)?|گهر مان (?:ڪڍ|تڙ)\w*)",
        rf"{SD_KIN}(?: \S+){{0,8}} (?:مٿس|کيس|مون (?:تي|کي))(?: \S+){{0,2}} (?:تشدد|مار ?ڪٽ\w*)",
        rf"{SD_WOMAN}(?: \S+){{0,3}} {SD_TAKEN}|{SD_TAKEN}(?: \S+){{0,3}} {SD_WOMAN}|{SD_FEMALE}(?: \S+){{4,50}} (?:اغوا|لاپتا|بازياب\w*)",
        rf"(?:اغوا|لاپتا|بازياب\w*)(?: \S+){{4,50}} {SD_FEMALE}|{SD_FEMALE} کي (?:\S+ ){{0,3}}ٽريس|(?:والدين|ماءُ پيءُ) (?:جي )?حوالي",
        rf"(?:{SD_WOMAN}|{SD_CHILD}) (?:کي|جي) (?:\S+ ){{0,3}}(?:وڪڻ\w*|وڪر(?:و|ي)|(?:کڻي|وٺي) (?:وي\w*|وڃ\w*|ڀڄ\w*|ڀڳ\w*))"),
    "faith": (
        r"توهين (?:مذهب|رسالت|قرآن|صحاب\w*|اهل ?بيت|مقدس\w*)|(?:مذهب|رسالت|قرآن|صحاب\w*|مقدس\w*|مذهبي)(?: \S+){0,5} (?:توهين|بي ?ادبي)|توهين (?:جي|جو) (?:الزام|ڪيس)",
        # "مذهبي جذبات" (religious feelings) alone are in many speeches.
        r"قرآن(?: \S+){0,5} (?:ساڙ\w*|شهيد)|گستاخ\w*|مذهبي جذبا\w*(?: \S+){0,3} (?:مجروح|ڇيهو|ٺيس|ڀڙڪ\w*)|(?<!\d)295 ?-? ?(?:سي|اي|بي|C|A|B)|قادياني\w*",
        # Not of a flag, a state symbol or the constitution.
        r"(?<!جهنڊي جي )(?<!پرچم جي )(?<!علامت جي )(?<!جهنڊي جي مبينا )(?<!جهنڊي جي ڪٿي به )(?<!پرچم جي مبينا )(?<!تصوير جي )(?<!قرارداد جي )(?<!آئين جي )بي ?حرمتي",
        "احمدي(?:ن|ه)?(?! ن[زژ]اد)",
        r"(?:مذهب|ڌرم) (?:جي |جو )?(?:تبديل\w*|مٽائ\w*|بدلائ\w*)|(?:جبري|زبردستي|زوري) (?:مذهب|مسلمان|اسلام)|اسلام قبول\w*|مسلمان (?:ٿيل|ٿيندڙ|ڪر\w*)|نو ?مسلم\w*"),
    "children": (
        rf"نا ?بالغ\w*|ٻارڙ(?:ي|يون|ين)|(?:نئون|نئين|نون) ڄاول\w*|ڄاول ٻار\w*|کير پياڪ\w*|ٻالڪ|نو ?عمر\w*|چائلڊ (?:ليبر|ابيوز|پورن\w*)|جبري پورهي\w*|معصوم {SD_CHILD}",
        rf"(?<!کان )(?:گهٽ|ڪم|ننڍي) ?(?:عمر|ڄمار)(?: \S+)? {SD_CHILD}|ننڍڙ(?:و|ي|ا|ن) {SD_CHILD}|ننڍڙ(?:و|ي|ا|ن|يون|ين) (?:\S+ ){{1,4}}{SD_HARMED}",
        rf"{SD_YOUNG} ?(?:ورهين|ورهيه|ورهيا|سالن|سال|سالا|ساله|مهينن|ماهن|هفتن|ڏينهن)(?: (?:جو|جي|جا|جن|جون))? (?:{SD_CHILD}|{SD_MEN}|{SD_WOMEN}|معصوم\w*|ننڍڙ\w*|شاگرد\w*|ملازم\w*|نوجوان)",
        # Up to twelve words between the age and what happened: name, father, village.
        rf"{SD_YEARS} (?!{SD_SPAN})(?:\S+ ){{1,12}}(?:{SD_HARMED}|زخمي)",
        rf"(?:{SD_CHILD}|معصوم(?! (?:شهري|ماڻهو|ماڻهن|عوام|ڪشميري|فلسطيني)))(?: \S+){{0,5}} (?:{SD_HARMED}|تشدد|مار ?ڪٽ\w*|زنجير\w*|لٺ\w*|اڇلا\w*|وڪر(?:و|ي)|وڪڻ\w*|ظلم)",
        rf"ٻارن کان (?:\S+ )?(?:پن\w*|پورهي\w*|مزدوري|خيرات|زوري|زبردستي)|{SD_CHILD}(?: \S+){{0,5}} شهيد|{SD_CHILD}(?: \S+){{0,3}} (?:گٽر|کوهه?|مين ?هول|نالي) ۾ ڪر\w*|(?:ٽيوشن|اسڪول|مدرس\w*)(?: \S+){{0,3}} (?:ڇت|ڀت) (?:ڪر|ڊه)\w*",
        # Whose age stands after the death: "a youth died, he was Hamid, 13 years old".
        rf"{SD_DEAD}[\s\S]{{0,250}}(?:سڃاڻپ|فوتي|مقتول|مرحوم)(?: \S+){{0,4}} {SD_YEARS}(?! {SD_SPAN})|(?:ٿيلن|ويلن|وارن|ٿيندڙن) ۾(?: (?!زخمي)\S+){{0,8}} {SD_YOUNG} ?(?:{SD_CHILD}|ڀائر ڀينر(?:ون|ن)?)",
        rf"(?:قتل|تشدد|وڪڻ\w*|{SD_TAKEN}|(?:فوت|مارجي|ٻڏي|سڙي) (?:ٿيل|ويل))(?: \S+){{0,4}} {SD_CHILD}",
        rf"شاگرد(?:ن)?(?: \S+){{0,4}} {SD_TAKEN}|شاگرد\w*(?: \S+){{0,8}} {SD_DEAD}|{SD_DEAD}(?: \S+){{0,4}} شاگرد\w*",
        rf"{SD_DEAD}(?: \S+){{0,12}} (?:جماعت|ڪلاس|درجي)(?: \S+){{0,2}} شاگرد\w*|(?:مدرس\w*|اسڪول)(?: \S+){{0,3}} ڀ[ڄڳ]\w*(?: \S+){{0,3}} شاگرد\w*",
        rf"اسڪول(?: \S+){{0,8}} شاگرد\w*(?: \S+){{0,4}} {SD_HARMED}|(?:ماءُ|پيءُ|زال)(?: \S+){{0,4}} (?:پٽن?|ڌيئر\w*|ڌيءَ|اولاد)(?: \S+){{0,5}} {SD_HARMED}",
        r"(?:استاد|ماستر\w*|معلم|مولوي)(?: \S+){0,6} شاگرد\w*(?: \S+){0,4} (?:تشدد|مار ?ڪٽ\w*)",
        rf"(?:استاد|ماستر\w*|معلم|مولوي)(?: \S+){{0,3}} (?:تشدد|مار ?ڪٽ\w*)(?: \S+){{0,4}} شاگرد\w*|پٽ(?:ن|س)?(?: \S+){{0,3}} {SD_TAKEN}",
        f"{SD_TAKEN} (?:(?:ٿيل|ڪيل|ڄاڻايل|جو|ويل) )*پٽ(?:ن|س)?"),
    "self-harm": (
        # Not "آپگهات حملو", an attack.
        r"خود ?[ڪک]شي(?:ون|ن)?|خد ?[ڪک]شي|آپ ?گهات(?! حمل)|آتم ?(?:هتيا|گهات)|خود ?سوزي|ڦاهو|ڦاهي (?:کائ|کاڌ|وجه|آي)\w*",
        r"پاڻ (?:کي|مٿان|تي)(?: \S+){0,3} (?:گول(?:ي|يون)|فائر|باهه?|ساڙ\w*|ڇر(?:ي|يون|ين)|زهر|ڦاهي|پي?ٽرول|ڊيزل|ماري ڇڏ\w*)|پاڻ مار(?:ي|يو|ڻ|يندڙ)|پاڻ (?:کي )?اڇلا\w*",
        r"پنهنج(?:و|ي|ا) (?:لوندڙي|سيني|مٿي|ڳلي|نڙي|ڳچي|سر)(?: \S+){0,3} (?:گول\w*|ڇر\w*|چاق\w*|رس\w*)|ڦند(?:و|ي)",
        r"(?:زندگي|حياتي) جو ڏي(?:ئو|و|ئا) (?:\S+ )?(?:وسائ|اجهائ|گل)\w*|گور(?:ي|يون|ين) (?:کائ|کاڌ|ڳڙڪ|ڳيه)\w*|ڪار(?:و|ي) پٿر",
        # Not "زهر پياريو يا گولي هڻو" (give me poison or shoot me), which politicians say.
        r"(?<!هڻي يا )(?<!هڻڻ يا )زهر (?!پيار(?:ڻ)?و(?!\w)|(?:پياريو|پياريندا|ڏيو)\S? (?:\S+ ){0,2}(?:گولي|بم|ڦاهي))(?:پي|کائ|کاڌ|واپرا|ڏ)\w*",
        r"زهريل(?:ي|يون|ا) (?:دوا(?!ئن)\w*|گور\w+|گول\w+|شي\w*)|ڪڻڪ(?: \S+){0,3} گو[رل]\w+",
        r"(?:زندگي|حياتي|جان) جو (?:انت|خاتمو)|پنهنجي (?:زندگي|حياتي|جان) (?:وٺ\w*|ختم)|(?:زندگي|حياتي|جان) ختم ڪر\w*|انت (?:آڻي|آندو)",
        r"(?:لٽڪيل|ٽنگيل|لڙڪيل|لٽڪندڙ|لڙڪندڙ)(?: \S+){0,3} لاش|پک(?:ي|و|ن) (?:سان|۾)(?: \S+){0,3} (?:لٽڪ|ٽنگ|لڙڪ)\w*|لاش(?: \S+){0,6} (?:لٽڪيل|ٽنگيل|لڙڪيل)",
        r"(?:ڪينال|واهه?|نهر|شاخ|تلاءَ?|ڍنڍ|بئراج|درياهه?|سنڌوءَ?|سمنڊ|کوهه?|ڇت|ماڙ|پل|ٽاور|ٽرين|ريل)(?: \S+){0,3} (?:ٽپو|ڇلانگ|ٽپي پ\w*)"),
    "health and identity": (
        # Not "هيئرنگ ايڊز", hearing aids.
        r"اي[ڇچ][ .]?آ(?:ءِ|ئي|ي)[ .]?وي|HIV|AIDS|(?<!هيئرنگ )ايڊز|خواج[اه] ?سرا\w*|[ڪک]دڙ(?:و|ي|ا|ن)|ٽرانس ?جينڊر\w*|هيجڙ\w*|مخنث\w*|هم ?جنس\w*|اسقاط|ابارشن",
        r"حمل (?:ضايع|ڪيرا\w*)|ٻار (?:ڪيرا\w*|ضايع)|جنس (?:مٽائ|تبديل|بدلائ)\w*",
        r"(?:ذهني|دماغي|نفسياتي) (?:طور (?:تي )?)?(?:مريض\w*|معذور\w*|مرض\w*|بيمار\w*|توازن|مسئل\w*|علاج|اسپتال|وارڊ)|پاڳل ?خان\w*"),
}
PS_YOUNG = (r"(?:(?<!\d)(?:[1-9]|1[0-7])|یو|یوه|یوې|دوه|دوو|درې|دریو|څلور|څلورو|پنځه|پنځو|شپږ|شپږو|اووه|اوه|اوو|اته|اتو|نهه|نهو|لس|لسو|یوولس|یوولسو|دو(?:ه ?)?لس|دو(?:ه ?)?لسو"
            "|دیارلس|دیارلسو|څوارلس|څوارلسو|پنځلس|پنځلسو|شپاړس|شپاړسو|اوو(?:ه ?)?لس|اوو(?:ه ?)?لسو|یونیم|دوه ?نیم)")
# After "کلن" (years old), what isn't a person: a plan, a contract, a sentence ...
PS_YEARS = rf"(?:{PS_YOUNG} ?کلن(?:ه|ې|ۍ)?|عمر(?: یې)? {PS_YOUNG} (?:کاله|کال))(?! (?:پلان|تړون|دور|بند|سزا|پروګرام|منصوب|تګلار|جګړ|جنګ|واک|حکومت))"
PS_GIRL = "(?:ماشوم(?:ه|ې|انې)|نجلۍ|نجون(?:ې|و)|جین(?:ۍ|ې)|جینک(?:ۍ|و)|جون(?:ې|و)|پېغل(?:ه|ې|و))"
PS_CHILD = f"(?:ماشوم(?:ان|انو)?|هلک(?:ان|انو)?|کوچني(?:ان|انو)|بچي(?:ان|انو)?|بچو|{PS_GIRL})"
PS_WOMAN = "(?:ښځ(?:ه|ې|و|ینه|ینو)|زنان(?:ه|و)|مېرمن(?:ې|و|ه)?|ناوې|تور ?سر(?:ې|و|ه)|طالب(?:ې|ات)|مقتول(?:ه|ې)|کونډ(?:ه|ې|و))"
# Not "خور شوی" (spread), "اوبه خور" (irrigation), "په لور" (towards) and "لور چترال" (Lower Chitral).
PS_WOMEN = (r"(?:مور|م[ېی]ند(?:ې|و)|(?<!اوبه )(?<!اوبو )خور(?! (?:شو(?:ی|ې|ي|ل|ه|له)?|کړ(?:ی|ې|ي|ل|ه|له)?|دی|ده|دي|وو)(?![^\W\d]))|خ(?:و|وې)یند(?:ې|و)|خوېند(?:ې|و)|لور(?:ګانې|ګانو)|لوڼ(?:ه|ې|و)"
            "|(?<!په )لور(?! (?:چترال|دیر|کرم))|والد(?:ه|ې)|خاوند|مېړه|مېړونه|نږور|نږند(?:ه|ې)|اینګور|خواښ(?:ه|ې)|اوښۍ|ور(?:ې|ی)?ندار(?:ه|ې)?|ورېر(?:ه|ې)|خورځ(?:ه|ې)|خورز(?:ه|ې)"
            "|چنغل(?:ه|ې)?|چنغول)")
# Not "ورور ولي" (brotherhood) and "تره ګر" (a terrorist).
PS_MEN = ("(?:پلار|پلرونه|والد(?:ین|ینو)?|ورور(?! ?ول)|ورو(?:ڼ|ن)(?:ه|و)|زوی|زوئ|زامن|زامنو|ځوی|ځوئ|ځامن|ځامنو|تره(?! ?ګر)|ماما|وراره|ورېرونه|خوریی|خورېی|خسر|سخر|زوم(?:ان|انو)?"
          r"|اوښی|لېور(?:ونه)?|نیکه|سخرګن\w*|تربور(?:ان|انو)?|خپلوان(?:و)?|کورنۍ غړ(?:ي|و))")
PS_KIN = f"(?:{PS_WOMEN}|{PS_MEN})"
PS_FEMALE = f"(?:{PS_WOMAN}|{PS_GIRL})"
# Not "ویشت" alone, twenty.
PS_KILLED = (r"(?:قتل\w*|قاتل\w*|وژل\w*|ووژل\w*|وواژه|وژن\w*|ووژن\w*|وژونک\w*|مړه? (?:کړ\w*|و?موند\w*)|مړی|جسد\w*|لاش|تشدد|وویشت\w*|ویشت[لی]\w*|ډز\w*|حلال(?:ه|ې)? کړ\w*|ذبح\w*|ووهل\w*"
             r"|وواه\w*|و?ټکول\w*|و?ډبول\w*|و?سوځول\w*|و?سوزول\w*|چاړ(?:ه|ې|و)|چاقو\w*|ګوزار\w*|(?:غاړه|مرۍ|ستونی|پوز(?:ه|ې)|غوږ(?:ونه)?)(?: \S+){0,3} \w*(?:خپه|پرې)"
             r"|لاس (?:پورته|اوچت)\w*)")
PS_TAKEN = r"(?:اغوا\w*|اختطاف\w*|یرغمال\w*|و?تښتول\w*|و?تښتېدل\w*|تښتون\w*|بې ?درک\w*|لا ?درک\w*|لاپته|ورک(?:ه|ې)? (?:شو\w*|دی|ده|دي)|بازیاب\w*)"
PS_HARMED = rf"(?:قتل\w*|قاتل\w*|وژل\w*|ووژل\w*|وواژه|وژن\w*|مړ|مړه|مړی|مړو|مړینه|مړینې|پ(?:ه ?)?حق \w*رسېد\w*|ساه (?:یې )?ورکړ\w*|جسد\w*|لاش|ډوب\w*|و?سوځ\w*|و?سوزېد\w*|{PS_TAKEN})"
PS_DEAD = r"(?:قتل\w*|وژل\w*|ووژل\w*|مړ|مړه|مړی|پ(?:ه ?)?حق \w*رسېد\w*|جسد\w*|لاش|ډوب\w*)"
PS_PUPIL = r"(?:(?:زده ?کوونک|زده ?کونک|طالب ?علم|شاګرد)\w*|طالب(?:ه|ې|انې|ات))"
PS_FILMED = "(?:ویډیو(?:ګانې|ګانو|ز)?|عکس(?:ونه|ونو)?|انځور(?:ونه|ونو)?|تصویر(?:ونه|ونو)?)"
PS_QUARREL = r"(?:شخړ\w*|جنجال\w*|لانج\w*|جهګړ\w*|جګړ\w*|تنازع\w*|تاوتریخوال\w*|تشدد|ناچاق\w*|اختلاف\w*|ستونز\w*|خپګان)"
PS = {
    "sexual violence": (
        # Not "ایمر جنسي" (emergency) and "انټیلي جنسي" (of intelligence), which many write apart.
        r"(?<!ایمر )(?<!انټیلي )جنسي|بد ?فعلي|بد ?اخلاقي|زنا|ریپ|هراسان\w*|هراسم[ېی]?نټ|ځورو[نلو]\w*|ورسره (?:یې )?(?:زیاتی|تېری)|فحش|فحاشي|عصمت دري|بې ?ناموس\w*|بې ?سیرت\w*",
        r"بې ?عفت\w*|نازیبا|د عزت لوټ\w*|جسم پلورن\w*",
        # "زیاتی" alone is mostly "more" or "unfair", "تېری" an attack of an army.
        rf"(?:{PS_CHILD}|{PS_WOMAN})(?: \S+){{0,5}} (?:زیاتی|تېری|زبردستي|ځورول\w*|تنګول\w*|بدنام\w*|(?:ناوړه|بد) (?:چلند|سلوک|حرکت)|بد ?سلوک\w*|بد ?تمیز\w*|بې ?عزت\w*|غیر ?فطري|جام(?:ې|و) \w*(?:شلول|وېست|وایست)\w*)",
        r"زیاتي (?:نه پس|وروسته|ښکار|کیس|هڅ\w*|کوښښ|ملزم\w*)",
        rf"(?:ناوړه|شخصي|نازیبا|بربنډ\w*|لوڅ\w*|قابل اعتراض|غیر ?اخلاقي|پټ\w*) (?:{PS_FILMED}|کیمر\w+)",
        rf"(?:{PS_WOMAN}|{PS_CHILD})(?: \S+){{0,3}} {PS_FILMED}(?: \S+){{0,4}} (?:وایرل|خپ[راو]\w*|شریک\w*)|{PS_FILMED}(?: \S+){{0,8}} بلیک ?میل\w*",
        rf"بلیک ?میل\w*(?: \S+){{0,8}} {PS_FILMED}"),
    "family and honor": (
        # "سوره" is also a chapter of the Quran and "غږ" a voice, so only in the words of these customs.
        r"(?:غیرت|غېرت|ناموس) په (?:نوم|نامه|خاطر|اساس|وجه|بنیاد|سر)|ناموسي|کارو ?کاري|سوره (?:په )?(?:رسم|دود)|سوره (?:کې |کښې )?ورکړ\w*|غږ (?:رسم|دود|قانون|کولو په تور)",
        r"په بدو (?:کې|کښې) (?:\S+ )?ورک\w*|وټه ?سټه|ژغ|ولور|جهېز",
        r"تېزاب\w*(?: \S+)? (?:حمل\w*|برید\w*|و?پاش\w*|و?شیند\w*|(?:ور ?)?و?اچ\w*|و?سوځ\w*|و?غورځ\w*)|(?:ناروا|ناجائز\w*|ناجایز\w*|نامشروع) (?:اړیک\w*|تعلق\w*)",
        r"(?:جبري|زور|زوره|زوري|د مینې|پسند|خوښې|خپله خوښه|کم عمرۍ|د ماشومانو|کورټ)(?: \S+)? (?:واده|ودون\w*|نکاح|میرج)|چایلډ میرج",
        r"(?:واده|نکاح|کوژد\w*)(?: \S+){0,3} (?:انکار|شخړ\w*|جنجال\w*)|رشت(?:ه|ې)(?: \S+){0,3} (?:تنازع\w*|شخړ\w*|جنجال\w*|انکار|نه ورکو\w*)|(?:له کوره|د کور نه) و?تښت\w*",
        r"(?:نجلۍ|جینۍ|جینې|ماشومه|ماشومې) (?!ته )(?:\S+ ){0,2}(?:ورکول|ورکړ)\w*|و?تښت\w* جوړ(?:ه|ې)|زلم\w*(?: \S+){0,3} واده(?: \S+){0,4} (?:قتل|\w*وژل)\w*",
        # Not "کورنۍ جګړه", a civil war.
        rf"(?:کورنۍ|خانداني|ګهرېلو|د کور|کور دننه) {PS_QUARREL}(?<!کورنۍ جګړه)(?<!کورنۍ جګړې)|(?:کورنۍ|خانداني|ګهرېلو) (?:معامل|مسئل)\w*",
        rf"(?:ښځه|ښځې|مېرمن\w*|خاوند|مېړه)(?: \S+){{0,3}} (?:خاوند|مېړه|ښځه|ښځې|مېرمن\w*)(?: \S+){{0,3}} {PS_QUARREL}",
        rf"(?:{PS_WOMEN}|{PS_WOMAN})(?: \S+){{0,6}} {PS_KILLED}|(?:قتل|وژن\w*|ووژل\w*|وواژه|وویشت\w*|ویشت[لی]\w*|تشدد)(?: \S+){{0,4}} (?:{PS_WOMEN}|{PS_WOMAN})|مقتول(?:ه|ې)|(?:{PS_WOMEN}|{PS_FEMALE})(?: \S+){{0,4}} مرموز\w*",
        rf"{PS_KIN}(?: \S+){{0,2}} (?:لخوا|له خوا|له لاسه|لاسه)(?: \S+){{0,6}} {PS_KILLED}|{PS_KIN} په (?:\S+ )?(?:ډز|فیر|چاړ|چاقو)\w*(?: \S+){{0,3}} (?:{PS_KIN}|{PS_FEMALE}|{PS_CHILD})",
        rf"{PS_KIN} (?!او )(?:\S+ ){{0,3}}خپل(?:ه|ې)? (?:\S+ ){{0,2}}(?:{PS_WOMEN}|{PS_MEN}|{PS_WOMAN}|{PS_CHILD})(?: \S+){{0,6}} {PS_KILLED}",
        rf"خپل(?:ه|ې|و)? (?!خپلوان)(?:\S+ ){{0,2}}(?:{PS_WOMEN}|{PS_MEN}|{PS_WOMAN}|{PS_CHILD})(?: \S+){{0,6}} {PS_KILLED}",
        rf"خپل(?:ه|ې)? (?:ټول(?:ه|ې)? )?کورنۍ(?: \S+){{0,4}} {PS_KILLED}|{PS_KIN}(?: \S+){{0,3}} (?:ظلم\w*|ګواښ\w*|یو بل (?:\S+ ){{0,3}}{PS_KILLED})",
        rf"{PS_WOMAN}(?: \S+){{0,3}} {PS_KIN}(?: \S+)? خلاف|{PS_KIN} (?:(?:مشر|کشر|سکه|سکني|یو|بل) )?{PS_KIN}(?: \S+){{0,5}} {PS_KILLED}",
        rf"{PS_WOMAN}(?: \S+){{0,6}} {PS_TAKEN}|{PS_TAKEN}(?: \S+){{0,3}} {PS_WOMAN}|{PS_FEMALE}(?: \S+){{7,50}} (?:اغوا|اختطاف|بې ?درک|لا ?درک|لاپته|بازیاب)\w*",
        rf"(?:اغوا|اختطاف|بې ?درک|لا ?درک|لاپته|بازیاب)\w*(?: \S+){{4,50}} {PS_FEMALE}"),
    "faith": (
        # Not "د عدالت د توهین", contempt of court. "احمدي" is a common surname.
        r"(?:مذهب\w*|دین\w*|قرآن\w*|رسالت|پیغمبر\w*|نبي|اسلام|صحاب\w*|مقدس\w*|مقدساتو|سپېڅل\w*)(?: \S+){0,4} (?:سپکاو\w*|توهین|بې ?حرمت\w*)|(?<!عدالت د )توهین په (?:تور|الزام)",
        r"(?:سپکاوی|توهین)(?: \S+)? (?:مذهب|رسالت|قرآن|صحابه|پیغمبر)|بې ?حرمتي|ګستاخ\w*|قرآن(?: \S+){0,4} (?:و?سوځ\w*|شهید\w*)",
        r"مذهبي (?:جذب|احساس)\w*(?: \S+){0,2} (?:مجروح|ټپي|و?پار)\w*|(?<!\d)295 ?-? ?(?:سي|اې|اے|بي|الف|C|A|B)|کفر (?:تور|الزام|فتو\w*)|مرتد|قادیاني\w*|احمدیان\w*|احمدیه",
        r"احمدي (?:ډاک?[ټت]ر|سوداګر|ځوان|کس|ټولن\w*|مشر|عبادت\w*)",
        r"مذهب (?:په زور |یې )?(?:بدل\w*|پرېښود\w*|اوښت\w*)|(?:په زور|جبري|زور) (?:\S+ )?(?:مسلمان|مذهب)\w*|اسلام (?:یې )?(?:قبول\w*|ومان\w*|ومنل\w*|راوړ\w*)|نو ?مسلم\w*",
        r"نوي مسلمان\w*"),
    "children": (
        r"نا ?بالغ\w*|ماشوم(?:ه|ې)|نوي? زېږ\w*|تازه زېږېدل\w*|شیدې رودونک\w*|تي رودونک\w*|(?:کم(?:ه|ې)?|لږ) ?عمر(?:ه|ې|و|ي)?",
        r"د ماشومانو (?:مزدور\w*|مشقت|قاچاق\w*|پلور\w*|ځورون\w*)|چایلډ (?:لیبر|پورن\w*)",
        rf"{PS_YEARS}(?: \S+)? (?:{PS_CHILD}|{PS_MEN}|{PS_WOMEN}|زده ?کوونک\w*|طالب\w*|شاګرد\w*|ځوان|ملازم\w*)",
        rf"{PS_YOUNG} (?:کالو|کلونو|میاشتو|میاشتې|ورځو|اونیو|هفتو)(?: \S+)? {PS_CHILD}",
        rf"{PS_YEARS} (?:\S+ ){{0,12}}(?:{PS_HARMED}|ژوبل\w*|ټپي\w*|زخمي\w*)",
        # Whose age stands after the death: "a youth died, his name is given as Hamid, 13 years old".
        rf"{PS_DEAD}[\s\S]{{0,250}}(?:نوم|هویت|و?پېژند\w*|مقتول)(?: \S+){{0,4}} {PS_YEARS}",
        rf"{PS_CHILD}(?: \S+){{0,7}} (?:{PS_HARMED}|تشدد|شهید\w*|ظلم\w*|ز[نڼ][ځز]یر\w*|سوال ک\w*|و?خرڅ\w*|و?پلور\w*|لاندې (?:شو|شول|شوو|شوی|شوې|شوي|راغل\w*))",
        rf"(?:{PS_HARMED}|تشدد)(?: \S+){{0,3}} {PS_CHILD}|{PS_PUPIL}(?: \S+){{0,4}} {PS_TAKEN}|{PS_PUPIL}(?: \S+){{0,8}} {PS_DEAD}|{PS_DEAD}(?: \S+){{0,4}} {PS_PUPIL}",
        rf"(?:سکول|ښوونځ|مدرس)\w*(?: \S+){{0,8}} {PS_PUPIL}(?: \S+){{0,4}} {PS_HARMED}|(?:سکول|ښوونځ|ټیوشن|مدرس)\w*(?: \S+){{0,3}} (?:چت|د[ېی]وال)(?: \S+){{0,3}} \w*(?:ل[وو][ېی][دځ]|رانسکور|نړ[ېی]د)\w*",
        rf"{PS_CHILD}(?: \S+){{0,3}} (?:کوهي|ویال(?:ه|ې)|نهر|سیند|ډنډ) (?:ته|کې) \w*(?:لو[ېی]د|غورځ[ېی]د)\w*|(?:کوچن(?:ي|ی|ۍ)|وړ(?:ه|ې|وکی|وکې)) (?:{PS_WOMEN}|{PS_MEN})(?: \S+){{0,6}} {PS_HARMED}",
        rf"(?:استاد|ښوونک|قاري|مولوي|ملا)\w*(?: \S+){{0,6}} {PS_PUPIL}(?: \S+){{0,4}} (?:تشدد|و?وهل|وواه|و?ټکول)\w*",
        rf"مور(?: \S+){{0,4}} (?:زامن|زامنو|ځامن|ځامنو|لوڼ\w*|بچ\w*)(?: \S+){{0,5}} (?:{PS_HARMED}|زهر)"),
    "self-harm": (
        r"خود ?کشي\w*|ځان ?وژن\w*|ځان ?وژل\w*|ځان ?سوځ\w*",
        r"ځان(?:ونه)?(?: \S+){0,3} (?:وواژه|ووژل\w*|مړ کړ\w*|وویشت\w*|ویشت[لی]\w*|وسوځ\w*|غرغره|په دار|په غاړه|زهر\w*|اور|سیند ته|نهر ته|دریاب ته)",
        r"ځان(?: \S+)? (?:ډز|فیر)\w* (?:و?کړ|کول)\w*|ځان(?:ونه)?(?: \S+){0,4} (?:و?غورځ(?:و|ا)|واچ[ول])\w*",
        r"(?:سیند|نهر|دریاب|ویال(?:ه|ې)|کوهي|پله?|چت|برج|ټاور|اورګاډي|ټرین|ریل)(?: \S+){0,2} (?:و?دانګ\w*|ټوپ\w*)",
        r"زهر (?:\S+ )?و?(?:خوړل|څښل|څښ)\w*|زهرجن\w* (?:ګول\w*|درمل\w*|دوا\w*)|خپل ژوند(?: \S+){0,3} (?:پای|خاتمه|ختم\w*|و?اخیست\w*)",
        r"ژوند (?:ډیوه|ډېوه|څراغ|خراغ)(?: \S+)? \w*(?:مړه?|وژ)\w*|\w*[ځز]وړند\w* (?:مړی|جسد|لاش)|(?:مړی|جسد|لاش|پک(?:ه|ې|ي)|رسۍ)(?: \S+){0,4} \w*[ځز]وړند\w*"),
    "health and identity": (
        r"ایچ ?آیي? ?وي|HIV|AIDS|ایډز|ایدز|خواجه ?سرا\w*|ټرانس ?ج[نېی]نډر\w*|هیجړ\w*|مخنث\w*|هم ?جنس\w*|اسقاط|(?:حمل|ماشوم)(?: \S+)? (?:ضایع|سقط)|حمل(?: \S+)? غورځ\w*",
        r"جنس(?:یت)? (?:بدل|تبدیل)\w*",
        r"(?:ذهني|رواني|دماغي|عصبي|نفسیاتي)(?: \S+)? (?:ناروغ\w*|مریض\w*|معذور\w*|توازن|اختلال\w*|روغتون\w*|هسپتال\w*|وارډ\w*)",
        r"(?:ذهني|دماغي|نفسیاتي) (?:مسئل|ستونز|علاج|درملن)\w*|ل[یې]ونتون|پاګل ?خان\w*"),
}
# A word for a woman, a child or somebody of a small faith is enough when the Article reports a crime or a case in court.
PERSON = {
    "en": (
        r"\b(?:wom[ae]n|girls?|(?:house)?wi(?:fe|ves)|husband|brides?|daughters?|sisters?(?! (?:compan|concern|organi))|mothers?|\w+-in-law|nieces?|aunts?|widows?|divorcees?|fianc\w+|couple(?! of)|females?|lad(?:y|ies)(?! (?:constable|police|reading|dufferin|willingdon))|maids?|pregnant)\b",
        r"\b(?:minors?|child(?:ren)?|boys?|kids?|teens?|infants?|bab(?:y|ies))\b|(?-i:\b[A-Z][a-z]+), (?:[1-9]|1[0-7]),(?! ?\d)",
        r"\b(?:christians?|hindus?|sikhs?|shi'?(?:a|ite)s?|minorit(?:y|ies)|pastors?)\b"),
    "ur": (
        r"خاتون|خواتین|عورت(?:یں|وں)?|دوشیزہ|بیوی|بیویوں|اہلیہ|زوجہ|شوہر(?:وں)?|خاوند|بیٹی|بیٹیوں|بیٹیاں|بہن(?:وں|یں|وئی)?|دلہن(?:وں|یں)?|والدہ|ماں|ماؤں|ساس|بہو|بھابھ?ی|(?<!خشک )(?<!قحط )سالی|سسرال\w*|منگیتر|بیوہ|عزیزہ",
        r"ملازمہ|ملزمہ|مقتولہ|متوفیہ|مغویہ|مدعیہ|حاملہ|طلاق|خلع|نکاح",
        rf"لڑک(?:ی|یوں|یاں|ا|ے|وں)|طالب(?:ہ|ات)|بچ(?:ہ|ے|وں)(?! گ[اےی]\b)|ننھ(?:ا|ی|ے)|{UR_YOUNG} ?سالہ(?! {UR_SPAN})",
        r"مسیحی(?:وں)?|عیسائی(?:وں)?|ہندو(?:وں|ؤں)?|(?<!دکھ )سکھ(?:وں)?|شیعہ|اہل ?تشیع|اقلیت\w*|پادری(?:وں)?|چرچ(?:ز|وں)?|گرجا ?گھر\w*|گورو?دوار(?:ہ|ے)|مندر(?:وں)?"),
    "sd": (
        # Not "مائي ڪلاچي", a road.
        rf"{SD_WOMAN}|{SD_WOMEN}|مائي(?! ڪلاچي)|بيواهه?|طلاق|خلع|نڪاح|ڳورهاري|حامله|ملازم(?:ه|ا)|ٽڪ ?ٽاڪر\w*|ساهر(?:ا|ن|يجن)",
        rf"{SD_CHILD}|ٻالڪ|معصوم|{SD_YOUNG} ?(?:ورهين|ورهيه|ورهيا|سالا|ساله)(?! {SD_SPAN})",
        r"مسيحي\w*|عيسائي\w*|هندو|سک (?:برادري|واپاري|نوجوان|ڌرم|شهري|همراهه)|شيع[اه]|شيعن|اقليت\w*|پادري\w*|(?:ڪولهي|ڀيل|ميگهواڙ|باگڙي)(?:ن|ون)?"),
    "ps": (
        # Not "واده تیراه", a valley.
        rf"{PS_WOMAN}|{PS_WOMEN}|{PS_GIRL}|کونډ(?:ه|ې|و)|ملزم(?:ه|ې)|طلاق|خلع|نکاح|واده(?! تیراه)|حامله|امیندواره|ټک ?ټاک\w*",
        rf"{PS_CHILD}|{PS_YEARS}",
        r"عیسای\w*|مسیحي\w*|هندو(?:ان|انو)?|س(?:ی|ې)?که?ان(?:و)?|شیعه|شیعه ?ګان\w*|اهل ?تشیع|اقلیت\w*|پادري\w*"),
}


UNSEEN = "\u00ad\u0640\u200b\u200d\u200e\u200f\u2060\ufeff"  # soft hyphen, stretching sign and others that can stand inside a word
MAP = str.maketrans({**dict.fromkeys(UNSEEN, ''), 'ي': 'ی', 'ى': 'ی', 'ك': 'ک', 'ه': 'ہ', 'ة': 'ہ', 'ۃ': 'ہ', 'ھ': 'ھ', '\u200c': ' ', '\u00a0': ' ', '’': "'", '‘': "'", '\u2010': '-'})
# Sindhi and Pashto have a letter table of their own, and more digits that writers mix.
MAPS = {lang: {**letters, **str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩\u200c", "01234567890123456789 ", UNSEEN)} for lang, letters in names.LETTERS.items()}


def normal(lang, text):
    text = re.sub(r"[\u064B-\u065F\u0670]", "", unicodedata.normalize("NFKC", text)).translate(MAPS.get(lang, MAP))
    if lang in MAPS:
        text = re.sub(r"[^\S\n]+", " ", text)  # two spaces between words are usual there
    # Many Sindhi words may end in "ءَ" ("ڇوڪريءَ") or not. Not "پيءُ", father: without it, that is "drink" and the P of "SP".
    return re.sub(r"(?<!\bپ)يء(?![^\W\d])", "ي", text) if lang == "sd" else text


def any_of(lang, lines):
    """One pattern for the lines of a list. In English at any place in a word unless the line says otherwise. In the others whole
    words: no letter touches it on either side, but "12سالہ" is usual."""
    if lang == "en":
        return re.compile("|".join(lines), re.I)
    lines = "|".join(lines) if lang not in MAPS else normal(lang, "|".join(lines))  # so the lists can have the usual spelling
    of = "د?" if lang == "ps" else ""  # "د", of, is often written as part of the next word
    return re.compile(rf"(?<![^\W\d]){of}(?:{lines})(?![^\W\d])")


RE = {lang: {group: any_of(lang, lines) for group, lines in words.items()} for lang, words in (("en", EN), ("ur", UR), ("sd", SD), ("ps", PS))}
PERSON = {lang: any_of(lang, lines) for lang, lines in PERSON.items()}
LEAD, ABROAD = ({lang: any_of(lang, lines) for lang, lines in words.items()} for words in (LEAD, ABROAD))


def at_home(text):
    """Whether the headline or the first line names a place in Pakistan. A country named beside it, such as the one a river comes
    from, then isn't where it happened."""
    lines = [line for line in text[:LEAD_LENGTH].split("\n") if line.strip()][:2]
    return "district" in checks and any(m["counted"] in checks["district"].gaz.units for line in lines
                                        for m in candidates.mentions(checks["district"].gaz, checks["district"].cfg, line, ""))


def in_lead(lang, text, home):
    lead = text[:LEAD_LENGTH]
    return bool(LEAD[lang].search(lead)) and (home or not ABROAD[lang].search(lead) or at_home(text))


def held(lang, text, event_type, home=False):
    """Whether the report stays at its district. None in a language without a word list: then no tehsil is shown either. home: whether
    the place model takes it for news from an area of Pakistan. It can know one that at_home() doesn't, such as by a river."""
    if lang not in RE:
        return None
    text = normal(lang, text)
    return (any(words.search(text) for words in RE[lang].values())
            or lang in LEAD and in_lead(lang, text, home)
            or event_type in ("crime", "courts-and-accountability") and bool(PERSON[lang].search(text)))


def version(lang):
    return PROOF.get(lang, "0")


def words_version(lang):
    return WORDS.get(lang, "0")


checks = {}


def load(gaz, cfg, tehsil_names):
    """What proven() needs for the languages in PROOF: the place list with its settings, and the file with the tehsils' names."""
    checks.update(tehsil=Tehsils(gaz, cfg, tehsil_names), district=Districts(gaz, cfg))


def proven(source, lang, title, body, dateline, options):
    """The smallest area that the text names beyond doubt as its Main place. First a tehsil, if it lies in the district that the
    model found likeliest, else that district. A language whose districts show the surest only needs both, or its districts lose
    every Article without a tehsil. In a language that names place (see names.py), its one option is what the text names,
    unless it is a looser answer (looser.py), which is never beyond doubt."""
    if lang in names.WORDS:
        area, likely = options[0]
        return area if likely == 1 else None
    if lang not in PROOF or not checks:
        return None
    gaz = checks["district"].gaz
    top, likely = max(options, key=lambda o: o[1])
    likeliest = gaz.district_of(top)  # an area larger than a district stays what it is
    if likeliest not in gaz.units:  # abroad, or all of Pakistan
        return None
    title, text, cut_off = split(source, title, body, dateline, links=False)
    tehsil = checks["tehsil"].proven(lang, title, text, f"{dateline or ''}\n{cut_off}", top if likely >= SURE else None, ENOUGH[lang])
    if tehsil and within(gaz.units, tehsil, likeliest):
        return tehsil
    return likeliest if checks["district"].named(title, text, likeliest) else None


def read(source, lang, title, body, dateline, options, event_type):
    likeliest = max(options, key=lambda o: o[1])[0]
    home = "district" in checks and likeliest in checks["district"].gaz.units and likeliest not in KASHMIR_UNITS
    return proven(source, lang, title, body, dateline, options), held(lang, f"{title}\n{drop_links(body)}", event_type, home)
