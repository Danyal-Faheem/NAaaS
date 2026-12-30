#!/usr/bin/env python3
"""Add the areas' names in Sindhi, Pashto and Punjabi to the area list, and write the names the collector looks for.

The names come from sources with an open licence (Unicode CLDR, Wikidata, Wikipedia titles, GeoNames), one row per name:
id, level, language, name, source, decision. The first one becomes the name we show; all of them count as spellings.
No fluent reader has checked them. Balochi has none under a licence we can use, so its portal falls back to Urdu.

Usage: python3 -I tools/build_area_names.py NAMES.csv AREAS_IN.json AREAS_OUT.json collector/places.json
"""
import collections
import csv
import json
import re
import sys
import unicodedata

SOURCES = ('Unicode CLDR subdivision names', 'Wikipedia title (in Wikidata)', 'Wikidata label', 'GeoNames other name',
           'Wikidata label of the city', 'Wikidata label of the town of that name', 'GeoNames other name (of the town)')
LEVEL_WORD = re.compile(r'^(ضلع|ضلعو|تحصیل|تحصيل|تعلقو|تعلقہ)\s+|\s+(ضلع|ضلعو|تحصیل|تحصيل|تعلقو|تعلقہ|ولسوالۍ)$')
# Common words or names of people as well, or a place across the border: they show nothing about where a story happened
AMBIGUOUS = {'باغ', 'نگر', 'مری', 'کرم', 'قلات', 'کلات', 'دشت', 'حویلی', 'غازی', 'منڈا', 'ٹوپی', 'بحرین', 'جنڈ', 'نال',
             'بھاگ'}


def clean(name, lang):
    name = ''.join(c for c in unicodedata.normalize('NFC', name) if unicodedata.category(c) not in ('Mn', 'Cf'))
    name = LEVEL_WORD.sub('', ' '.join(name.replace('۔', ' ').split()))
    if lang == 'sd':  # Sindhi writes h as ه; ھ only makes a letter before it breathy
        return re.sub(r'(?<![جگڙ])ھ', 'ه', name.replace('ہ', 'ه'))
    return name.translate(str.maketrans('يىك', 'ییک')) if lang == 'pnb' else name


def main(names_csv, areas_in, areas_out, places_json):
    found = collections.defaultdict(list)
    with open(names_csv, encoding='utf-8') as f:
        for r in csv.DictReader(f):
            if r['decision'] in ('usable', 'proposed') and r['source'] in SOURCES and r['right_script'] == 'yes':
                found[r['language'], r['id']].append((r['decision'] != 'usable', SOURCES.index(r['source']), clean(r['name'], r['language'])))
    with open(areas_in, encoding='utf-8') as f:
        data = json.load(f)
    for a in data['areas']:
        spellings = {lang: list(dict.fromkeys(n for *_, n in sorted(rows))) for (lang, id_), rows in sorted(found.items()) if id_ == a['id']}
        a['names'] = {lang: names[0] for lang, names in spellings.items()}
        a['spellings'] = {lang: names[1:] for lang, names in spellings.items() if names[1:]}
    with open(areas_out, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)

    sys.path.insert(0, 'collector')
    from places import fold
    keep = lambda a, name: a['level'] == 1 or len(name) > 2 and name not in {fold(w) for w in AMBIGUOUS}
    places = {}
    for lang in ('ps', 'pnb', 'bal'):
        names = {fold(n) for a in data['areas'] for n in (a['name_ur'], a['names'].get(lang), *a['spellings'].get(lang, []))
                 if n and keep(a, fold(n))}
        if lang == 'ps':  # "from Lahore" is written Lahora, "of Quetta" Quette
            larger = {fold(n) for a in data['areas'] if a['level'] < 4 for n in (a['names'].get(lang), *a['spellings'].get(lang, [])) if n}
            names |= {n[:-1] + 'ی' if n[-1] == 'ہ' else n + 'ہ' for n in larger & names}
        places[lang] = sorted(names)
    with open(places_json, 'w', encoding='utf-8') as f:
        json.dump(places, f, ensure_ascii=False, indent=0)
    for level in (1, 2, 3, 4):
        areas = [a for a in data['areas'] if a['level'] == level]
        print(f"level {level}: {len(areas)} areas; named in", {lang: sum(lang in a['names'] for a in areas) for lang in ('sd', 'ps', 'pnb', 'bal')})
    print({lang: len(v) for lang, v in places.items()}, 'names for the collector')


if __name__ == '__main__':
    main(*sys.argv[1:])
