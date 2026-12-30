"""What a body text must have to count as one. Counts and reasons only; never prints text.

  * Every language but English: Arabic-letter share below 0.5 drops the body (Aaj's video pages yield English text).
  * Sindhi Sources: a body with hardly any of Sindhi's own letters is in another language, such as Urdu. They made up
    at least 0.047 of the letters in each of 56 Sindhi Articles, and none in 10,234 Urdu ones.
  * Pashto Sources: the same with Pashto's own letters. At least 0.067 of the letters in each of 111 Pashto Articles
    of four publishers, and none in 316 Urdu ones.
  * Balochi Sources: the same with the hamza that Balochi writes as a word of its own (a case ending). At least 0.12
    of the words in each of 52 Balochi Articles, at most 0.007 in the 316 Urdu ones.
  * APP: bodies under 300 characters count as empty (photo captions).
  * Dawn: pages whose story container holds no story (videos, cartoons, quizzes) have no text.
  * Pakistan Today: the E-paper section is dropped (matched on a URL path segment starting with e-paper).
  * Publishers outside Pakistan: a body that names no place in Pakistan is dropped (places.py).
"""
import re
from urllib.parse import urlsplit

import extract as X
from places import names_a_place
from sources import SOURCES

ABROAD = {s['key'] for s in SOURCES if s.get('abroad')}
DAWN_CREDIT = re.compile(r'^\s*Published in Dawn\b.*$', re.M)
PT_EPAPER = re.compile(r'/e-?paper', re.I)
# Whole lines that are the site's own furniture, not the Article
DROP_LINES = {
    'independent_urdu': re.compile(r'^(انڈپینڈنٹ اردو کا واٹس ?ایپ|اس سیکشن میں متعلقہ حوالہ)'),
    'pakistan_today': re.compile(r'^No comments yet\. Be the first to join the discussion!$'),
    'aaj_english': re.compile(r'^For the latest news, follow us\b'),
    'sindh_voice': re.compile(r'^Sign in to your account$'),
    'voice_of_sindh': re.compile(r'^https?://\S+$'),
    'chitral_today': re.compile(r'^Related?:$'),
    'juraat': re.compile(r'^(شیئر کریں|٭+)$'),
    'baakhabar': re.compile(r'^(A password will be e-mailed to you|Recover your password)\.$'),
    'sabah_news': re.compile(r'^Advertisement$'),
    'frontier_post': re.compile(r'^F\.P\. Report$'),
    'awam_quetta': re.compile(r'^ویمن یونیورسٹی کوئٹہ ٹینڈر'),  # an old notice, on pages whose own text is a picture
    'quetta_voice': re.compile(r'^(You May Also Like$|Quetta Voice is an English Daily covering)'),
    'daily_ittehad': re.compile(r'^(Subscribe to Updates$|Get the latest creative news from FooBar|Related Posts$|'
                                r'Daily Ittehad is your go-to source)'),
    'propakistani': re.compile(r'^(Stay Connected with ProPakistani|Get the latest tech news, telecom insights|'
                               r'See more ProPakistani stories)'),
    'daily_6am': re.compile(r'^(- )?(© \d{4} – Daily 6 ?AM Newspaper|Subscribe to Updates$|Get the latest creative news from FooBar)'),
    'daily_independent': re.compile(r'^Independent report$', re.I),
    'mithankot': re.compile(r'^یہ خبر بھی پڑھیں'),
}
SINDHI_LETTERS = set('ٻڀٺٽٿڃڄڇڌڍڏڊڙڦڪڳڱڻ')
PASHTO_LETTERS = set('ټډړږښګڼېۍځڅ')
BALOCHI_HAMZA = re.compile(r'(?<!\S)ء[\u064b-\u0650]*(?=[\s،۔:]|$)')  # with its vowel sign, if it has one
# "CITY, (UrduPoint / Pakistan Point News - date) Text" becomes "CITY: Text", a dateline the readers know
URDUPOINT_TAG = re.compile(r',?\s*\(\s*(?:UrduPoint\s*/\s*Pakistan Point News|ا\u064f?ردو پوائنٹ)\b[^)]*\)\s*')


def clean_body(source, body):
    drop = DROP_LINES.get(source)
    if drop:
        body = '\n'.join(line for line in body.split('\n') if line.strip() and not drop.match(line.strip()))
    if source in ('urdupoint_en', 'urdupoint_ur'):
        body = URDUPOINT_TAG.sub(': ', body)
    return body


def apply_gates(source, lang, url, body):
    """Return (body_text_or_empty, gate_reason). gate_reason is 'ok' when the body is kept."""
    body = clean_body(source, (body or '').strip()).strip()
    if source == 'dawn' and not DAWN_CREDIT.sub('', body).strip():
        return '', 'gate_dawn_no_story'
    if not body:
        return '', 'empty'
    if lang != 'en':
        share = X.arabic_ratio(body)
        if share is None or share < 0.5:
            return '', f'gate_{lang}_arabic_below_0.5'
    if lang == 'sd' and sum(ch in SINDHI_LETTERS for ch in body) < 0.02 * sum(ch.isalpha() for ch in body):
        return '', 'gate_sd_not_sindhi'
    if lang == 'ps' and sum(ch in PASHTO_LETTERS for ch in body) < 0.02 * sum(ch.isalpha() for ch in body):
        return '', 'gate_ps_not_pashto'
    if lang == 'bal' and len(BALOCHI_HAMZA.findall(body)) < 0.04 * len(body.split()):
        return '', 'gate_bal_not_balochi'
    if source == 'app' and len(body) < 300:
        return '', 'gate_app_under_300_chars'
    if source == 'pakistan_today' and PT_EPAPER.search(urlsplit(url or '').path or ''):
        return '', 'gate_pt_epaper_section'
    if source in ABROAD and not names_a_place(lang, body):
        return '', 'gate_abroad_no_place_in_pakistan'
    return body, 'ok'
