"""Corrects mistakes of the text model, which it learned from its training labels.

A police shootout with robbers is Crime, not Terrorism, and so is a killing over a quarrel. Fog or snow that stops the traffic is
weather before it is a matter of public services. Terrorism
needs a trigger, such as a militant group or a bomb, and of two types that fit, Natural disaster and weather comes before
Public services.
"""
import re

RULE = "2"  # raise when the words or the code below change
TERRORISM, CRIME, WEATHER, SERVICES = "terrorism-and-militancy", "crime", "natural-disaster-and-weather", "public-services"

# In the headline: a police encounter, or robbers.
SHOOTOUT = {
    "en": re.compile(r"\b(?:police|cop|CCD) (?:encounter|shootout)|\bencounters? with (?:the )?(?:police|CCD)|\bCCD\b|\brobber|\bdacoit|\bsnatcher", re.I),
    "ur": re.compile(r"پولیس\s*مقابل|مبینہ\s*مقابل|سی\s*سی\s*ڈی|ڈاکو|ڈکیت|راہزن"),
}
# Anywhere in the text: a word for terrorism, for a group or for its weapons. Also whom such groups attack: polio teams, and people
# picked by their identity cards.
TRIGGER = {
    "en": re.compile(r"terror|militan|kh[aw]*arij|suicide|insurgen|separatis|sectarian|extremis|fitna|taliban|daesh|al.?qaeda|"
                     r"\b(?:TTP|BLA|BLF|ISKP?|IED)\b|banned|proscribed|outlawed|\bbomb|blast|explosi|grenade|rocket|drone|polio|vaccinat|identity card", re.I),
    "ur": re.compile(r"دہشت|خوارج|خارجی|خودکش|عسکریت|کالعدم|شدت\s*پسند|علیحدگی\s*پسند|فرقہ\s*وار|فتنہ|طالبان|داعش|القاعدہ|"
                     r"ٹی\s*ٹی\s*پی|بی\s*ایل|دھماک|بارود|آئی\s*ای\s*ڈی|گرنیڈ|راکٹ|ڈرون|\bبم\b|پولیو|شناختی\s*کارڈ"),
}

# In the headline: the police or another force, or armed or unknown men, or an attack on a mosque. An attack on the first is
# Terrorism also without a trigger, and the others may be, so the model's answer stays.
FORCE = {
    "en": re.compile(r"police|\bcops?\b|constable|\bASI\b|\bSHO\b|levies|\bFC\b|rangers|forces?\b|security|army|soldier|check\s?-?post|"
                     r"armed|gunm[ae]n|unidentified|unknown|target|india|\bBSF\b|martyr", re.I),
    "ur": re.compile(r"پولیس|اہلکار|کانسٹیبل|اے\s*ایس\s*آئی|انسپکٹر|ایس\s*ایچ\s*او|لیویز|ایف\s*سی|رینجرز|فورس|سی?کیورٹی|سیکورٹی|فوج|"
                     r"چیک\s*پوسٹ|چوکی|تھان[ہے]|مسلح|نا\s*معلوم|ٹارگٹ|بھارتی|ایف\s*آئی\s*اے|این\s*سی\s*سی|پارٹی\s*پر|شہید|شہادت|مسجد\s*پر"),
}

# In the headline: the two kinds of weather that were checked. Rain and floods are left to the model.
FOG_OR_SNOW = {"en": re.compile(r"\bfog|\bsnow", re.I), "ur": re.compile(r"دھند|برف\s*باری")}


def corrected(options, lang, title, body):
    """The Event type to use for this text, when the model gives each type this probability."""
    event, second = sorted(options, key=lambda name: (-options[name], name))[:2]  # the database keeps the names in another order
    if lang not in SHOOTOUT:
        return event
    if event == TERRORISM and not TRIGGER[lang].search(f"{title}\n{body}") and (
            SHOOTOUT[lang].search(title) or second == CRIME and not FORCE[lang].search(title)):
        return CRIME
    if event == SERVICES and FOG_OR_SNOW[lang].search(title):
        return WEATHER
    return event
