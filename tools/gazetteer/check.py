#!/usr/bin/env python3
"""Check a built place list with the worker's own resolver. Fails if a name leads to the wrong area.

Every division and district must be found by its English name in a sentence. The names below, which went wrong before,
and every name of aliases.json must lead where they should. One that is marked ambiguous must lead nowhere on its own, and
to its area behind a word for its level. A name of several places must lead to each of them beside its district. With an older list as well, the Admin areas must be the same in both.

Usage: python3 -I tools/gazetteer/check.py gazetteer.json resolver_config.json [older_gazetteer.json]
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'worker'))
from naaas import resolve  # noqa: E402
from naaas.placement import within  # noqa: E402
from naaas.textnorm import fold_phrase  # noqa: E402

EXPECTED = {  # text: English name of the area, or None for no place
    'Karachi': 'Karachi', 'Peshawar': 'Peshawar', 'Swabi': 'Swabi', 'Karak': 'Karak', 'Dera Ismail Khan': 'D. I. Khan',
    'DG Khan': 'Dera Ghazi Khan', 'Lower Dir': 'Dir Lower', 'Kohistan': 'Hazara', 'ضلع پشاور': 'Peshawar',
    'مردان': 'Mardan', 'کوہاٹ': 'Kohat', 'سکھر': 'Sukkur', 'حیدرآباد': 'Hyderabad', 'خاران': 'Kharan', 'واشک': 'Washuk',
    'کرک': 'Karak', 'نوشہرہ': 'Nowshera', 'وہاڑی': 'Vehari', 'اپر چترال': 'Chitral Upper', 'لوئر دیر': 'Dir Lower',
    'جنوبی وزیرستان': 'Dera Ismail Khan', 'ضلع حب': 'Hub', 'حب الوطنی': None,  # the last one means patriotism
    # words, abbreviations and roads that look like places
    'مکین': None, 'علاقہ مکین': None, 'تحصیل مکین': 'Makin', 'لدھا': None, 'تحصیل لدھا': 'Ladha', 'صادق آباد': 'Sadiqabad',
    'بی جی بی': None, '128 جی بی': None, 'جی بی': 'Gilgit Baltistan', 'کے پی ٹی': None, 'کے پی': 'Khyber Pakhtunkhwa',
    'کوہاٹ روڈ': None, 'تھانہ سرگودھا روڈ': 'Faisalabad', 'سکھر ایکسپریس': None, 'a tank': None, 'Tank': 'Tank',
    'the federal capital': 'Islamabad', 'upper chamber': None, 'بادامی باغ': 'Lahore', 'باغ': None, 'ضلع باغ': 'Bagh',
    'Mastung': 'Mastung', 'مستونگ': 'Mastung', 'Bara tehsil': 'Bara', 'Lahore High Court': None, 'Karachi Kings': None,
    'Deputy Commissioner Naseerabad': 'Nasirabad',
}


def main(list_path, config_path, older_path=None):
    cfg = json.load(open(config_path, encoding='utf-8'))
    gaz = resolve.Gazetteer(list_path, cfg)
    units, bad = gaz.units, []
    aliases = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'aliases.json'), encoding='utf-8'))

    def written(name):  # aliases.json holds English names in small letters, which don't count in a text
        return name.title() if name.isascii() else name

    def found(name):
        text = f'Two killed in {name} on Monday' if name.isascii() else f'{name} میں دو افراد جاں بحق'
        mentions = []
        resolve.resolve_segment(gaz, text, 'H', None, cfg, mentions, False)
        return [m['counted'] for m in resolve.finalise(gaz, mentions)]

    for area, u in units.items():
        if u['level'] not in (2, 3) or u['name_en'] == 'Islamabad':  # Islamabad counts as a territory
            continue
        word = {2: 'division', 3: 'district'}[u['level']]
        got = found(f'{u["name_en"]} {word}')
        if not any(within(units, g, area) for g in got):
            bad.append(f'{u["name_en"]} {word}: {got}')
    for name, want in EXPECTED.items():
        got = [units[g]['name_en'] if g in units else g for g in found(name)]
        if got != ([want] if want else []):
            bad.append(f'{name}: {got}, not {want}')
    names = [(a['key'], a['target']) for a in aliases['aliases']]
    names += [(name, group['target']) for group in aliases['names_by_area'] for name in group['names']]
    words = {2: ('division', 'ڈویژن'), 3: ('district', 'ضلع'), 4: ('tehsil', 'تحصیل')}
    for name in sorted({fold_phrase(n) for n, target in names if 'drop' not in target} | {fold_phrase(n) for n in aliases['needs_a_cue']}):
        entry = gaz.keys[name]
        if not entry['ambiguous']:
            continue
        if any(c['level'] == 1 or 'level' not in c for c in entry['candidates']):  # no word for a province stands beside its name
            continue
        best = min(entry['candidates'], key=lambda c: (c['level'] != 3, c['level']))
        english, urdu = words[best['level']]
        got = found(f'{written(name)} {english}' if name.isascii() else f'{urdu} {name}')
        if best['id'] not in got or found(written(name)):
            bad.append(f'{name}: {found(written(name))} alone and {got} behind a cue, not {best["id"]}')
    for group in aliases['also']:
        for name in group['names']:
            for other in gaz.keys[fold_phrase(name)]['also']:
                district = other['id'] if units[other['id']]['level'] == 3 else units[other['id']]['parent']
                label = units[district]['name_en']
                got = found(f'{written(name)}, {label} district')
                if other['id'] not in got:
                    bad.append(f'{name} beside {label}: {got}, not {other["id"]}')
    for name, target in names:
        got = found(written(name))
        if gaz.keys[fold_phrase(name)]['ambiguous'] or 'drop' in target:
            good = not got
        elif 'name' in target:
            good = [(units[g]['level'], units[g]['name_en']) if g in units else g for g in got] == [(target['level'], target['name'])]
        else:  # abroad, a special place, or an area without a polygon, which counts under another
            good = len(got) == 1
        if not good:
            bad.append(f'{name}: {got}, not {target}')
    print(len(names), 'names of aliases.json')
    if older_path:
        older = json.load(open(older_path, encoding='utf-8'))
        if older['units'] != units:
            bad.append('the Admin areas differ from the older list')
        old, new = older['keys'], gaz.keys
        print(f'keys: {len(old)} before, {len(new)} now, {len(new.keys() - old.keys())} added, '
              f'{len(old.keys() - new.keys())} removed, {sum(old[k] != new[k] for k in old.keys() & new.keys())} changed')
    if bad:
        sys.exit('\n'.join(bad))
    print('every name leads to its area')


if __name__ == '__main__':
    if len(sys.argv) not in (3, 4):
        sys.exit(__doc__)
    main(*sys.argv[1:])
