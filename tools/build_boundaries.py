#!/usr/bin/env python3
"""Build the map shapes and the Admin area list from HDX COD-AB Pakistan, corrected by correct_areas.py, the gazetteer and Wikidata.

Shapes carry the gazetteer's own area ids (P-codes), so no name matching is needed. An area's Urdu name is the label of
its own Wikidata item (area_items.tsv, checked by hand) unless area_names_ur.json gives another. Writes:
  <raw>/{provinces,divisions,districts,tehsils,kashmir,lines}.geojson   full detail; tools/simplify.sh shrinks them
  <areas>                                                        area list loaded into the database

Usage: python3 -I tools/build_boundaries.py CORRECTED.geojson.zip gazetteer.json wikidata.json RAW_DIR AREAS.json
"""
import csv
import json
import os
import re
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
LEVEL_FILES = {1: 'provinces', 2: 'divisions', 3: 'districts', 4: 'tehsils'}
NOT_COUNTED = ('XJK.001', 'XJK.004')  # Siachen and Indian-administered Jammu and Kashmir: hatched, no counts
DISPLAY = {'PAK.002': 'Islamabad Capital Territory', 'XJK.002': 'Azad Jammu and Kashmir',
           'XJK.003': 'Gilgit-Baltistan'}
ADMINISTERED = ('XJK.002', 'XJK.003')  # Azad Jammu and Kashmir, Gilgit-Baltistan
NEIGHBOURS = {'IRN', 'AFG', 'IND', 'CHN', 'XJK'}
LEVEL_WORD = re.compile(r'^(ضلع|صوبہ|تحصیل|تعلقہ)\s+|\s+(ضلع|ڈویژن|تحصیل|تعلقہ|تعلقعہ|تالوکا|تلکا)$')


def bare(label):
    """An Urdu label without its level word, note ('، کوہستان', '(2019ء سے)'), vowel marks and Arabic letter forms."""
    label = re.sub(r'\s*[،(].*|[\u064b-\u0652]', '', label).replace('ي', 'ی').replace('ك', 'ک')
    return LEVEL_WORD.sub('', label.strip())


def urdu_names(wikidata):
    with open(os.path.join(HERE, 'area_items.tsv'), encoding='utf-8') as f:
        out = {r['area']: bare(wikidata['items'][r['wikidata_item']]['ur'][0]) for r in csv.DictReader(f, delimiter='\t')}
    with open(os.path.join(HERE, 'area_names_ur.json'), encoding='utf-8') as f:
        out.update((area, o['name']) for area, o in json.load(f).items() if area != '_doc')
    return out


def pending(units, named):
    """The Pending areas of pending_areas.json, each with the area that its page leads to and that counts its news: the one
    area of our map that it is, or the smallest that holds all it is made of."""
    with open(os.path.join(HERE, 'pending_areas.json'), encoding='utf-8') as f:
        rows = json.load(f)['areas']

    def around(area):
        return [area, *(around(units[area]['parent']) if units[area]['parent'] else ())]

    for r in rows:
        if parts := r.pop('made_of'):
            r['leads_to'] = next(a for a in around(parts[0]) if all(a in around(part) for part in parts))
        del r['names_from']
        # Two of them are also names in the place list, which says itself where their news counts
        if named.get(r['id'], r['leads_to']) != r['leads_to']:
            raise SystemExit(f"{r['id']}: its news counts in {named[r['id']]}, but its page is {r['leads_to']}")
    return rows


def line_kind(p, geometry):
    """'control', 'international' or None (not drawn).

    The Line of Control is the edge between the areas Pakistan administers and Indian-administered Jammu and Kashmir.
    HDX's own 'armistice' line is not it: that one runs between Pakistan and the whole of Kashmir, along the Punjab and
    Khyber Pakhtunkhwa borders. The outer edges of Indian-administered Kashmir are left out.
    """
    a, b = p['a_pcode'] or '', p['b_pcode'] or ''
    if not geometry:
        return None
    if p['level'] == 1:
        pair = {a, b}
        return 'control' if 'XJK.004' in pair and pair & set(ADMINISTERED) else None
    if p['line_type'] != 'International boundary':
        return None
    if a == 'PAK' and b in NEIGHBOURS:
        return 'international'
    # Gilgit-Baltistan's borders with Afghanistan and China; east of 78 E the line belongs to Ladakh.
    west = min(x for x, _ in points(geometry))
    return 'international' if a == 'XJK' and b in ('AFG', 'CHN') and west < 78 else None


def points(geometry):
    c = geometry['coordinates']
    return c if geometry['type'] == 'LineString' else [pt for part in c for pt in part]


def main(hdx, gaz_path, wd_path, raw_dir, areas_path):
    gaz = json.load(open(gaz_path, encoding='utf-8'))
    units = gaz['units']
    ur = urdu_names(json.load(open(wd_path, encoding='utf-8')))
    os.makedirs(raw_dir, exist_ok=True)
    z = zipfile.ZipFile(hdx)
    seen, kashmir = set(), []
    for level, name in LEVEL_FILES.items():
        feats = []
        for f in json.loads(z.read(f'pak_admin{level}.geojson'))['features']:
            pcode = f['properties'][f'adm{level}_pcode']
            if pcode in seen:  # HDX repeats Siachen's code at level 2; the higher level keeps it
                continue
            seen.add(pcode)
            if units[pcode]['level'] != level:
                raise SystemExit(f'{pcode}: level {level} in the shapes, {units[pcode]["level"]} in the gazetteer')
            if pcode.startswith(NOT_COUNTED):
                if level == 1:
                    kashmir.append({'type': 'Feature', 'properties': {'id': 'INDIAN_ADMINISTERED_KASHMIR'},
                                    'geometry': f['geometry']})
                continue
            feats.append({'type': 'Feature', 'geometry': f['geometry'], 'properties': {
                'id': pcode, 'name': DISPLAY.get(pcode, units[pcode]['name_en']), 'parent': units[pcode]['parent']}})
        dump(raw_dir, name, feats)
        print(name, len(feats))
    dump(raw_dir, 'kashmir', kashmir)
    lines = [{'type': 'Feature', 'properties': {'kind': kind}, 'geometry': f['geometry']}
             for f in json.loads(z.read('pak_adminlines.geojson'))['features']
             if (kind := line_kind(f['properties'], f['geometry']))]
    dump(raw_dir, 'lines', lines)
    print('kashmir', len(kashmir), 'lines', len(lines))

    areas = [{'id': p, 'level': u['level'], 'name_en': DISPLAY.get(p, u['name_en']),
              'name_ur': ur.get(p), 'parent': u['parent']}
             for p, u in sorted(units.items()) if not p.startswith(NOT_COUNTED)]
    made_from = json.loads(z.read('version.json'))
    version = {'name': 'HDX COD-AB Pakistan', 'valid_on': '2024-09-11', 'licence': 'CC BY-IGO 3.0',
               'sha256': made_from['sha256'], 'corrected': made_from['corrected']}
    named = {p['id']: p['counts_under'] for p in gaz['pending'].values()}
    with open(areas_path, 'w', encoding='utf-8') as f:
        json.dump({'boundary_version': version, 'areas': areas, 'retired': made_from['retired'], 'pending': pending(units, named)}, f,
                  ensure_ascii=False, indent=0)
    for level in (1, 2, 3, 4):
        rows = [a for a in areas if a['level'] == level]
        print(f'level {level}: {len(rows)} areas, {sum(1 for a in rows if a["name_ur"])} with an Urdu name')


def dump(raw_dir, name, feats):
    with open(os.path.join(raw_dir, name + '.geojson'), 'w', encoding='utf-8') as f:
        json.dump({'type': 'FeatureCollection', 'features': feats}, f, ensure_ascii=False)


if __name__ == '__main__':
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    main(*sys.argv[1:])
