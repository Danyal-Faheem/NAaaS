"""Does a text name a place in Pakistan? Asked of publishers abroad, whose other news we don't keep.

places.json holds the names of provinces, divisions, districts and tehsils, in the language and in Urdu
(tools/build_area_names.py). The country's own name is not among them. Never prints text.
"""
import json
import os
import re
import unicodedata

# Letters that differ only by the language's own spelling
LETTERS = str.maketrans({'ك': 'ک', 'ڪ': 'ک', 'ګ': 'گ', 'ي': 'ی', 'ى': 'ی', 'ې': 'ی', 'ۍ': 'ی', 'ئ': 'ی', 'ه': 'ہ', 'ھ': 'ہ',
                         'ۀ': 'ہ', 'ۂ': 'ہ', 'ة': 'ہ', 'ټ': 'ٹ', 'ډ': 'ڈ', 'ړ': 'ڑ', 'ڼ': 'ن', 'ں': 'ن', 'ݨ': 'ن', 'ږ': 'ژ',
                         'ښ': 'ش', 'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ؤ': 'و'})
WORD = re.compile(r'[^\W\d_]+')
LONGEST = 4  # words in a name

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'places.json'), encoding='utf-8') as f:
    PLACES = {lang: frozenset(names) for lang, names in json.load(f).items()}


def fold(text):
    """One spelling for all: no marks, no spaces, the Urdu letter for each language's own form of it."""
    text = unicodedata.normalize('NFC', text).translate(LETTERS)
    return ''.join(c for c in text if c.isalpha())


def names_a_place(lang, text):
    names = PLACES[lang]
    words = [fold(w) for w in WORD.findall(''.join(c for c in text if unicodedata.category(c) not in ('Mn', 'Cf')))]
    for i in range(len(words)):
        for n in range(1, LONGEST + 1):
            if ''.join(words[i:i + n]) in names:
                return True
    return False
