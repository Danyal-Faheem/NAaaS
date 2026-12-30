#!/usr/bin/env python3
"""Check the finished map shapes, and the Admin area list if given.

Fails if the Line of Control is missing, misplaced or drawn anywhere else, if the point for an area's name lies outside
it, if a province, division or district has no Urdu name or shares one with another area of its level, or if the tehsils' names
(tools/name_shapes.mjs writes them) or any area's parent in the shapes aren't those of the area list.

Usage: python3 -I tools/check_boundaries.py web/public/geo/v2 [data/boundaries/areas.v5.json]
"""
import json
import os
import re
import sys

NEAR = 0.01  # degrees, about 1 km


def points(g):
    if not g:
        return []
    c = g['coordinates']
    depth = {'LineString': 0, 'MultiLineString': 1, 'Polygon': 1, 'MultiPolygon': 2}[g['type']]
    for _ in range(depth):
        c = [x for part in c for x in part]
    return [tuple(p) for p in c]


def contains(point, g):
    """Whether the point is in the shape: an odd number of edges lies to one side of it."""
    x, y = point
    inside = False
    for polygon in [g['coordinates']] if g['type'] == 'Polygon' else g['coordinates']:
        for ring in polygon:
            for (ax, ay), (bx, by) in zip(ring, ring[1:]):
                if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
                    inside = not inside
    return inside


def check_areas(layer, areas):
    drawn = {f['properties']['id']: (level, f['properties']['parent'])
             for level, name in enumerate(('provinces', 'divisions', 'districts', 'tehsils'), 1) for f in layer[name]}
    listed = {a['id']: (a['level'], a['parent']) for a in areas}
    if wrong := sorted(i for i in drawn.keys() | listed.keys() if drawn.get(i) != listed.get(i)):
        sys.exit(f'{len(wrong)} areas have another level or parent in the shapes than in the area list, such as {wrong[0]}')


def check_names(layer, areas):
    listed = {a['id']: {k: v for k, v in {'ur': a['name_ur'], **a.get('names', {})}.items() if v} for a in areas if a['level'] == 4}
    if listed != {f['properties']['id']: f['properties']['names'] for f in layer['tehsils']}:
        sys.exit("the tehsils' names in the shapes are not those of the area list: run tools/name_shapes.mjs")
    spelling = {}
    for level, name in enumerate(('provinces', 'divisions', 'districts'), 1):
        rows = [a for a in areas if a['level'] == level]
        seen = {}
        for a in rows:
            # Spaces and vowel marks don't tell two names apart.
            key = re.sub('[\\s\u064b-\u0652\u0670]', '', a['name_ur'] or '')
            if not key:
                sys.exit(f'{a["id"]} {a["name_en"]} has no Urdu name')
            if key in seen:
                sys.exit(f'{a["name_en"]} and {seen[key]} ({name}) share the Urdu name {a["name_ur"]}')
            seen[key] = a['name_en']
            if spelling.setdefault(key, a['name_ur']) != a['name_ur']:
                sys.exit(f'{a["name_en"]} is spelt both {a["name_ur"]} and {spelling[key]}')
    print(f'Urdu names present and distinct for {sum(a["level"] < 4 for a in areas)} provinces, divisions and districts')


def main(folder, areas_path=None):
    layer = {n: json.load(open(os.path.join(folder, n + '.geojson')))['features']
             for n in ('provinces', 'divisions', 'districts', 'tehsils', 'kashmir', 'lines')}
    counts = {n: len(f) for n, f in layer.items()}
    if (counts['provinces'], counts['divisions'], counts['districts'], counts['tehsils']) != (7, 38, 163, 574):
        sys.exit(f'unexpected area counts: {counts}')
    empty = [n for n, fs in layer.items() for f in fs if not points(f['geometry'])]
    if empty:
        sys.exit(f'empty shapes in {empty}')
    # Each level's outline must run along the borders of the next, or the lines shift as the map changes level.
    names = ('provinces', 'divisions', 'districts', 'tehsils')
    for upper, lower in zip(names, names[1:]):
        inner = {p for f in layer[lower] for p in points(f['geometry'])}
        loose = [p for f in layer[upper] for p in points(f['geometry']) if p not in inner]
        if loose:
            sys.exit(f'{len(loose)} points of {upper} are not on the borders of {lower}, such as {loose[0]}')
    outside = [f['properties']['id'] for n in names for f in layer[n] if not contains(f['properties']['point'], f['geometry'])]
    if outside:
        sys.exit(f'the point for the name is outside the area in {outside}')
    parents = {f['properties']['id'] for f in layer['districts']}
    if any(f['properties']['parent'] not in parents for f in layer['tehsils']):
        sys.exit('a tehsil has no district')
    near_side = {p for f in layer['provinces'] if f['properties']['id'] in ('XJK.002', 'XJK.003') for p in points(f['geometry'])}
    far_side = {p for f in layer['kashmir'] for p in points(f['geometry'])}
    edge = near_side & far_side
    control = {p for f in layer['lines'] if f['properties']['kind'] == 'control' for p in points(f['geometry'])}
    siachen = {p for p in edge if p[1] > 34.98 and p[0] > 76.7}  # north of the Line of Control's end point

    def near(p, others):
        return any(abs(p[0] - q[0]) < NEAR and abs(p[1] - q[1]) < NEAR for q in others)

    missing = [p for p in edge - siachen if not near(p, control)]
    stray = [p for p in control if not near(p, edge)]
    print(f'{counts}; edge points {len(edge)}, without the line {len(missing)}; line points {len(control)}, off the edge {len(stray)}')
    if len(edge) < 50 or missing or stray:
        sys.exit('the Line of Control does not follow the edge')
    if areas_path:
        areas = json.load(open(areas_path, encoding='utf-8'))['areas']
        check_areas(layer, areas)
        check_names(layer, areas)
    else:
        print('Urdu names not checked: no area list given')


if __name__ == '__main__':
    main(*sys.argv[1:])
