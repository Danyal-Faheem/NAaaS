#!/usr/bin/env python3
"""Mark the tehsils that may be counted in the area list, and give tehsils their Urdu names.

Both come from tehsils.tsv, one row per tehsil: id, name_en, counted, reason (why it isn't counted), name_ur, source, licence.
A tehsil is counted if official lists or other maps confirm its name and place, unless it is named like its district: most
news about that one says only the name, so it stays with the district. No reader of Urdu has checked the names. One we doubt is left out, and the
page shows the English name instead.

Usage: python3 -I tools/build_tehsils.py AREAS_IN.json AREAS_OUT.json
"""
import csv
import json
import os
import sys


def main(areas_in, areas_out):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tehsils.tsv'), encoding='utf-8') as f:
        rows = {r['id']: r for r in csv.DictReader(f, delimiter='\t')}
    with open(areas_in, encoding='utf-8') as f:
        data = json.load(f)
    tehsils = [a for a in data['areas'] if a['level'] == 4]
    if {a['id'] for a in tehsils} != set(rows):
        sys.exit('tehsils.tsv and the area list hold different tehsils')
    for a in tehsils:
        row = rows[a['id']]
        a['name_ur'] = row['name_ur'] or None
        a['counted'] = row['counted'] == 'yes'
    seen = {}
    for a in tehsils:
        if a['name_ur'] and seen.setdefault((a['parent'], a['name_ur']), a['id']) != a['id'] and a['counted']:
            sys.exit(f"{a['name_en']} shares its Urdu name with another tehsil of its district")
    with open(areas_out, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False)
    print(f"{len(tehsils)} tehsils, {sum(a['counted'] for a in tehsils)} may be counted, {sum(bool(a['name_ur']) for a in tehsils)} have an Urdu name")


if __name__ == '__main__':
    main(*sys.argv[1:])
