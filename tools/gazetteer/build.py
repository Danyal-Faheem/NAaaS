#!/usr/bin/env python3
"""Build the place list ("gazetteer"): every name the worker can match, and the Admin area each name points to.

Reads the pinned inputs listed in README.md. Writes one JSON file with units (the Admin areas), keys (folded names, each
with its candidate areas) and pending (areas that have no polygon yet). It holds no polygons and no Article text.

GeoNames places belong to the HDX area whose polygon contains them. Wikidata items are linked by link_wikidata() and
link_places(). Names are never guessed: a link by name needs exactly one candidate. place_repairs.tsv corrects single places.
"""
import argparse
import collections
import csv
import datetime
import hashlib
import io
import json
import os
import re
import sys
import zipfile

from shapely.geometry import Point, shape
from shapely.strtree import STRtree

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", *path) for path in ((), ("..", "worker"))]
from area_changes import retired  # noqa: E402
from naaas.placement import within  # noqa: E402
from naaas.textnorm import ARABIC_SCRIPT, fold_phrase, strip_urdu_level  # noqa: E402  the worker's own folding

csv.field_size_limit(10**7)

ENGLISH_LEVEL_WORDS = {"district", "tehsil", "division", "taluka", "taluk"}
# Sources of Urdu names. A new one-word key from these is ambiguous unless the flag list clears it.
URDU_SRC = {"wikidata_ur", "wikidata_ur_bare", "wikidata_ur_alt", "wikidata_ur_alt_bare", "wikidata_place_ur",
            "wikidata_place_ur_bare", "wikidata_place_ur_alt", "wikidata_place_ur_alt_bare", "geonames_altv2_ur"}
TOWN_CLASSES = {"Q515", "Q3957", "Q123705"}  # city, town, neighborhood: towns even without a population figure
NAME_FIRST_DEG = 0.5  # about 50 km


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def load_hdx(zip_path):
    z = zipfile.ZipFile(zip_path)
    units, polys = {}, {lvl: [] for lvl in (1, 2, 3, 4)}
    for lvl in (1, 2, 3, 4):
        feats = json.loads(z.read(f"pak_admin{lvl}.geojson"))["features"]
        for f in feats:
            p = f["properties"]
            pc, nm = p[f"adm{lvl}_pcode"], p[f"adm{lvl}_name"]
            if pc in units:
                # HDX reuses one pcode for a single-level unit at admin1 and admin2 (Siachen). Keep the higher level.
                assert units[pc]["level"] < lvl, f"duplicate pcode {pc}"
                continue
            parent = p.get(f"adm{lvl - 1}_pcode") if lvl > 1 else None
            units[pc] = {"pcode": pc, "level": lvl, "name_en": nm, "parent": parent, "adm1": p.get("adm1_pcode")}
            polys[lvl].append((pc, shape(f["geometry"])))
    return units, polys


_TREES = {}


def _tree(polys, lvl):
    if lvl not in _TREES:
        geoms = [g for _, g in polys[lvl]]
        _TREES[lvl] = (STRtree(geoms), geoms, [pc for pc, _ in polys[lvl]])
    return _TREES[lvl]


def locate(polys, lvl, lon, lat):
    """Unit pcode whose polygon covers the point; nearest polygon within 0.02 degrees otherwise."""
    tree, geoms, pcs = _tree(polys, lvl)
    pt = Point(lon, lat)
    for i in tree.query(pt):
        if geoms[i].covers(pt):
            return pcs[i], 0.0
    near = [i for i in tree.query(pt.buffer(0.02))]
    best, best_d = None, None
    for i in near:
        d = geoms[i].distance(pt)
        if best_d is None or d < best_d:
            best, best_d = pcs[i], d
    if best_d is not None and best_d <= 0.02:
        return best, best_d
    return None, best_d


def load_wikidata(path):
    snap = json.load(open(path, encoding="utf-8"))
    assert snap.get("format") == "v2", "expects the admin-area Wikidata snapshot, format v2"
    return snap, snap["items"]


def parse_point(s):
    m = re.match(r"Point\(\s*(-?[\d.]+)\s+(-?[\d.]+)\s*\)", s)
    return (float(m.group(1)), float(m.group(2))) if m else None


def strip_en(label):
    """Folded English label with a leading or trailing level word ("District", "Tehsil", ...) removed."""
    toks = fold_phrase(label).split()
    while toks and toks[0] in ENGLISH_LEVEL_WORDS:
        toks = toks[1:]
    while toks and toks[-1] in ENGLISH_LEVEL_WORDS:
        toks = toks[:-1]
    return " ".join(toks)


def name_variants(labels):
    out = set()
    for lab in labels:
        for v in (fold_phrase(lab), strip_en(lab)):
            if v:
                out.add(v)
    return out


def link_wikidata(items, polys, units, class_level, stats, conflicts):
    """Link admin-area items to HDX units, in this order. A name link needs exactly one unit; several are a conflict.
      0. exact name: the one HDX unit at the class's level called exactly what the item's main English label says, if
         the item's coordinate is within NAME_FIRST_DEG of it. Several districts have a coordinate just over a
         neighbour's border (Peshawar District's lies in Nowshera), so the name has to win there.
      1. coordinate: the HDX unit at the class's level whose polygon contains the point
      2. name: one HDX unit at that level whose name equals a folded English label or altLabel (English level
         words stripped at either end)
      3. P131 (located in): the same name test, restricted to HDX units below the parent item's linked unit
    Returns {qid: (pcode, method)}."""
    children = collections.defaultdict(list)
    for pc, u in units.items():
        if u["parent"]:
            children[u["parent"]].append(pc)

    def descendants(pc):
        out, stack = [], list(children.get(pc, []))
        while stack:
            x = stack.pop()
            out.append(x)
            stack.extend(children.get(x, []))
        return out

    by_name = collections.defaultdict(list)
    for pc, u in units.items():
        by_name[(u["level"], fold_phrase(u["name_en"]))].append(pc)

    link, pending = {}, []
    for qid in sorted(items):
        it = items[qid]
        lvls = [class_level[c] for c in it["cls"] if c in class_level]
        if not lvls:
            stats["skipped_no_class"] += 1
            continue
        lvl = min(lvls)
        it["_lvl"] = lvl
        pt = next((p for p in (parse_point(c) for c in sorted(it["coord"])) if p), None)
        if pt:
            exact = {pc for lab in it["en"] for n in {fold_phrase(lab), strip_en(lab)}
                     for pc in by_name.get((lvl, n), [])}
            if len(exact) == 1:
                pc = next(iter(exact))
                if dict(polys[lvl])[pc].distance(Point(*pt)) <= NAME_FIRST_DEG:
                    moved = locate(polys, lvl, *pt)[0]
                    if moved and moved != pc:
                        stats[f"name_beat_coord_L{lvl}"] += 1
                    link[qid] = (pc, "exact_name")
                    stats[f"exact_name_L{lvl}"] += 1
                    continue
            pc, _ = locate(polys, lvl, *pt)
            if pc:
                link[qid] = (pc, "coord")
                stats[f"coord_L{lvl}"] += 1
                continue
            stats["coord_outside_polygons"] += 1
        pending.append(qid)

    names_of = {qid: name_variants(items[qid]["en"] + items[qid]["en_alt"]) for qid in pending}
    rest = []
    for qid in pending:
        lvl = items[qid]["_lvl"]
        cands = sorted({pc for n in names_of[qid] for pc in by_name.get((lvl, n), [])})
        if len(cands) == 1:
            link[qid] = (cands[0], "name")
            stats[f"name_L{lvl}"] += 1
        else:
            if len(cands) > 1:
                conflicts["name_several_units"] += 1
            rest.append(qid)

    progress = True
    while progress:
        progress = False
        for qid in list(rest):
            it = items[qid]
            lvl = it["_lvl"]
            parents = [link[p][0] for p in it["parent"] if p in link]
            if not parents:
                continue
            found = {pc for pu in parents for pc in descendants(pu)
                     if units[pc]["level"] == lvl and fold_phrase(units[pc]["name_en"]) in names_of[qid]}
            if len(found) == 1:
                link[qid] = (found.pop(), "p131")
                stats[f"p131_L{lvl}"] += 1
                rest.remove(qid)
                progress = True
            elif len(found) > 1:
                conflicts["p131_several_units"] += 1
    stats["unlinked"] = len(rest)
    return link


def place_kind(cls, pop, floor):
    """A town by population or by class. Anything else is a village, which the resolver accepts only with a cue, because
    village names are often common words or shared by many villages."""
    if pop is not None and pop >= floor:
        return "pk_town", "population"
    if TOWN_CLASSES & set(cls):
        return "pk_town", "class"
    return "pk_village", "gated"


def load_repair_rows(path):
    return csv.DictReader(open(path, encoding="utf-8", newline=""), delimiter="\t")


def load_repairs(path, units):
    """place_repairs.tsv: {"gn:<geonameid>" or "wd:<qid>": the area the place belongs to, or None to leave the place out}."""
    out = {}
    for row in load_repair_rows(path):
        area = None if row["area"] == "-" else row["area"]
        assert area is None or area in units, f"no such area: {row}"
        assert row["source"] not in out, f"twice in the table: {row}"
        out[row["source"]] = area
    return out


def load_tehsil_names(path):
    """Rows of the table of confirmed tehsil names that can count on their own, or beside their own district."""
    out, joined = [], retired()
    for r in csv.DictReader(open(path, encoding="utf-8")):
        alone = r["counts"].startswith("alone")
        with_district = r["counts"].startswith("the text must also name the district")
        assert alone or with_district or r["counts"].startswith("only when tehsil or taluka"), r
        if r["kind"] in ("tehsil", "other name") and (alone or with_district) or r["kind"] == "town" and alone:
            out.append({"name": r["name"], "tehsil_id": joined.get(r["tehsil_id"], r["tehsil_id"]), "cue": not alone,
                        "kind": "pk_town" if r["kind"] == "town" else "admin"})
    return out


def link_places(places, extra_parents, polys, units, admin_link, repairs, stats, max_depth=6):
    """Link populated places to the area that contains them. Returns {qid: (pcode, method)}.

    1. coordinate: the HDX adm4 unit (tehsil) whose polygon holds the point, else adm3 (district), by
       locate(). The coordinate is kept even when P131 disagrees, unless `repairs` corrects the place or leaves it out.
    2. P131 chain (depth-capped): the first ancestor that is an admin item in admin_link, or a populated item with a
       coordinate link. extra_parents holds the second hop for parents that are neither populated nor admin items.
    Items with neither are left out. Names are not used, because many villages share one.
    """
    coord_pc, left_out = {}, set()
    for qid, it in places.items():
        if "wd:" + qid in repairs:
            if repairs["wd:" + qid]:
                coord_pc[qid] = repairs["wd:" + qid]
            else:
                left_out.add(qid)
            continue
        pt = next((p for p in (parse_point(c) for c in sorted(it["coord"])) if p), None)
        if not pt:
            continue
        pc, _ = locate(polys, 4, *pt)
        if pc is None:
            pc, _ = locate(polys, 3, *pt)
        if pc:
            coord_pc[qid] = pc
            stats[f"coord_L{units[pc]['level']}"] += 1
        else:
            stats["coord_outside_polygons"] += 1

    def parents_of(q):
        return (places[q]["parent"] if q in places else []) + extra_parents.get(q, [])

    def chain(q, depth):
        if depth == 0:
            return None
        for p in parents_of(q):
            if p in admin_link:
                return admin_link[p][0]
            if p in coord_pc:
                return coord_pc[p]
            if p in places or p in extra_parents:
                got = chain(p, depth - 1)
                if got:
                    return got
        return None

    def unit_ancestors(pc):
        out, cur = set(), units.get(pc, {}).get("parent")
        while cur:
            out.add(cur)
            cur = units.get(cur, {}).get("parent")
        return out

    link = {}
    for qid in places:
        if qid in left_out:
            continue
        p131 = chain(qid, max_depth)
        if qid in coord_pc:
            link[qid] = (coord_pc[qid], "coord")
            stats["linked_coord"] += 1
            if p131 and p131 != coord_pc[qid] and p131 not in unit_ancestors(coord_pc[qid]):
                stats["coord_p131_disagree"] += 1
        elif p131:
            link[qid] = (p131, "p131")
            stats["linked_p131"] += 1
        else:
            stats["unlinked"] += 1
    return link


def read_altnames_ur(zip_path, pk_ids):
    """GeoNames alternateNamesV2 rows with isolanguage 'ur' for geonameids in pk_ids: {geonameid: set(names)}.
    Only the name and language columns are used; the preferred, short, colloquial and historic flags are ignored."""
    z = zipfile.ZipFile(zip_path)
    name = next(n for n in z.namelist() if n.endswith(".txt") and "iso" not in n.lower())
    out, stats = collections.defaultdict(set), collections.Counter()
    with z.open(name) as f:
        for raw in io.TextIOWrapper(f, encoding="utf-8", newline=""):
            parts = raw.rstrip("\r\n").split("\t")
            if len(parts) < 4:
                continue
            stats["rows"] += 1
            if parts[2] != "ur":
                continue
            stats["ur_rows"] += 1
            if parts[1] in pk_ids:
                out[parts[1]].add(parts[3])
                stats["ur_pk_rows"] += 1
    return out, dict(stats)


def main():
    ap = argparse.ArgumentParser(description="Build the place list from the pinned inputs in README.md.")
    for name in ("hdx-zip", "wikidata", "geonames-pk", "geonames-cities", "aliases", "words", "urdu-bare-flags",
                 "old-gazetteer", "places-wikidata", "geonames-altv2", "countries-wikidata", "foreign-rules",
                 "place-repairs", "tehsil-names", "out"):
        ap.add_argument("--" + name, required=True)
    a = ap.parse_args()

    rules = json.load(open(a.foreign_rules, encoding="utf-8"))
    alias_cfg = json.load(open(a.aliases, encoding="utf-8"))
    for g in alias_cfg["names_by_area"]:
        alias_cfg["aliases"] += [{"key": n, "target": g["target"], "why": g["why"]} for n in g["names"]]
    twice = [k for k, n in collections.Counter(fold_phrase(al["key"]) for al in alias_cfg["aliases"]).items() if n > 1]
    assert not twice, f"names with two entries: {twice}"
    units, polys = load_hdx(a.hdx_zip)
    by_level_name = collections.defaultdict(list)
    for u in units.values():
        by_level_name[(u["level"], fold_phrase(u["name_en"]))].append(u["pcode"])

    # Special areas: Indian-administered J&K and Siachen (HDX XJK admin1 units) are not Admin areas.
    iok_re = re.compile(alias_cfg["iok_admin1_name_regex"])
    iok_adm1 = {u["pcode"] for u in units.values() if u["level"] == 1 and iok_re.search(u["name_en"])}
    for u in units.values():
        u["kind"] = "iok" if u["adm1"] in iok_adm1 else "admin"

    # Pending areas: the alias table names them and the Admin area they count under.
    pending = {}
    for al in alias_cfg["aliases"]:
        t = al["target"]
        if "pending" in t:
            c = t["counts_under"]
            hits = by_level_name.get((c["level"], fold_phrase(c["name"])), [])
            assert len(hits) == 1, f"counts_under missing: {c}"
            pending[fold_phrase(al["key"])] = {"pending_name": t["pending"], "counts_under": hits[0]}

    # Wikidata: link each item (coordinate, then unique name, then P131); see link_wikidata.
    wd_snap, wd_items = load_wikidata(a.wikidata)
    link_stats = collections.Counter()
    conflicts = collections.Counter()
    wd_link = link_wikidata(wd_items, polys, units, alias_cfg["wikidata_class_level"], link_stats, conflicts)
    unit_names = collections.defaultdict(lambda: {"en": set(), "ur": set(), "en_alt": set(), "ur_alt": set()})
    for qid, (pc, _method) in wd_link.items():
        it = wd_items[qid]
        unit_names[pc]["en"] |= set(it["en"])
        unit_names[pc]["en_alt"] |= set(it["en_alt"])
        unit_names[pc]["ur"] |= set(it["ur"])
        unit_names[pc]["ur_alt"] |= set(it["ur_alt"])

    # Wikidata: cities, towns and villages. An item that is also an admin area is already linked above.
    place_stats = collections.Counter()
    place_snap = json.load(open(a.places_wikidata, encoding="utf-8"))
    assert place_snap.get("format") == "v3-places", "expects the populated-place Wikidata snapshot, format v3-places"
    place_items = {q: it for q, it in place_snap["items"].items() if q not in wd_items}
    place_stats["overlap_with_admin_snapshot_skipped"] = len(place_snap["items"]) - len(place_items)
    place_stats["items"] = len(place_items)
    repairs = load_repairs(a.place_repairs, units)
    place_link = link_places(place_items, place_snap["extra_parents"], polys, units, wd_link, repairs, place_stats)

    # GeoNames populated places in Pakistan: towns and villages, linked to the tehsil (else district).
    pk_rows = _read_geonames(a.geonames_pk)
    pk_places = []
    pk_link = collections.Counter()
    unused = {s for s in repairs if s[3:] not in place_items}
    for r in pk_rows:
        if r["feature class"] != "P":
            continue
        lon, lat = float(r["longitude"]), float(r["latitude"])
        pc, _ = locate(polys, 4, lon, lat)
        if pc is None:
            pc, _ = locate(polys, 3, lon, lat)
        if "gn:" + r["geonameid"] in repairs:
            unused.discard("gn:" + r["geonameid"])
            pc = repairs["gn:" + r["geonameid"]]
            if pc is None:
                pk_link["left_out"] += 1
                continue
        if pc is None:
            pk_link["unlinked"] += 1
            continue
        pk_link["linked"] += 1
        pop = int(r["population"] or 0)
        kind = "pk_town" if pop >= alias_cfg["village_population_floor"] else "pk_village"
        names = {r["name"], r["asciiname"]}
        names |= {x for x in r["alternatenames"].split(",") if ARABIC_SCRIPT.search(x)}
        pk_places.append({"unit": pc, "kind": kind, "names": sorted(names), "population": pop,
                          "geonameid": r["geonameid"]})
    assert not unused, f"places to repair that no input has: {sorted(unused)}"
    alt_ur, alt_stats = read_altnames_ur(a.geonames_altv2, {p["geonameid"] for p in pk_places})

    # Foreign: world cities over 500k, and national capitals.
    foreign = []
    for r in _read_geonames(a.geonames_cities):
        if r["country code"] == "PK":
            continue
        pop = int(r["population"] or 0)
        if pop >= 500000 or r["feature code"] == "PPLC":
            foreign.append({"cc": r["country code"], "names": sorted({r["name"], r["asciiname"]}), "population": pop})

    words = {w.strip().lower() for w in open(a.words, encoding="utf-8", errors="ignore") if w.strip()}

    # Assemble keys: entries are (key) -> list of candidates.
    keys = collections.defaultdict(list)
    specials_id = "INDIAN_ADMINISTERED_KASHMIR"

    def add(key, entry):
        k = fold_phrase(key)
        if not k:
            return
        # Indian-administered Kashmir units and places in them are one special Place, not Admin areas.
        if units.get(entry["id"], {}).get("kind") == "iok":
            entry = dict(entry, id=specials_id, kind="iok", unit=entry["id"])
        if not any(e["id"] == entry["id"] and e["kind"] == entry["kind"] for e in keys[k]):
            keys[k].append(entry)

    def add_urdu(name, ent_id, kind, level, src):
        """Full Urdu label, plus the bare name when a level word is stripped."""
        add(name, {"id": ent_id, "kind": kind, "level": level, "src": src})
        bare = strip_urdu_level(name)
        if bare:
            add(bare, {"id": ent_id, "kind": kind, "level": level, "src": src + "_bare"})

    # Keys of an earlier list keep their ambiguity flag and are exempt from the short-altLabel rule below, so that
    # adding sources never changes how an already known name behaves.
    old_flags = {k: bool(v.get("ambiguous"))
                 for k, v in json.load(open(a.old_gazetteer, encoding="utf-8"))["keys"].items()}
    for pc, u in units.items():
        ent_id = pc
        kind = "iok" if u["kind"] == "iok" else "admin"
        add(u["name_en"], {"id": ent_id, "kind": kind, "level": u["level"], "src": "hdx"})
        for nm in sorted(unit_names.get(pc, {}).get("en", ())):
            add(nm, {"id": ent_id, "kind": kind, "level": u["level"], "src": "wikidata_en"})
        for nm in sorted(unit_names.get(pc, {}).get("en_alt", ())):
            # English altLabels of three characters or fewer are abbreviations with other meanings ("CSV" for a Dera
            # Ghazi Khan tehsil, "DMJ", "ICT"), so new ones are not keys. Those in the old list (KP, KPK, CDK) stay.
            short = len(fold_phrase(nm).replace(" ", "")) <= 3
            if short and fold_phrase(nm) not in old_flags:
                link_stats["en_alt_short_dropped"] += 1
                continue
            add(nm, {"id": ent_id, "kind": kind, "level": u["level"], "src": "wikidata_alt"})
        for nm in sorted(unit_names.get(pc, {}).get("ur", ())):
            add_urdu(nm, ent_id, kind, u["level"], "wikidata_ur")
        for nm in sorted(unit_names.get(pc, {}).get("ur_alt", ())):
            add_urdu(nm, ent_id, kind, u["level"], "wikidata_ur_alt")
    # Populated places from Wikidata. The linked unit is the Admin area they count under.
    place_kinds = collections.Counter()
    for qid, (pc, _method) in place_link.items():
        it = place_items[qid]
        pop = max(int(x) for x in it["pop"]) if it["pop"] else None
        kind, rule = place_kind(it["cls"], pop, alias_cfg["village_population_floor"])
        place_kinds[f"{kind}/{rule}"] += 1
        lvl = units[pc]["level"]
        for nm in sorted(it["en"]):
            add(nm, {"id": pc, "kind": kind, "level": lvl, "src": "wikidata_place_en"})
        for nm in sorted(it["en_alt"]):
            short = len(fold_phrase(nm).replace(" ", "")) <= 3
            if short and fold_phrase(nm) not in old_flags:
                place_stats["en_alt_short_dropped"] += 1
                continue
            add(nm, {"id": pc, "kind": kind, "level": lvl, "src": "wikidata_place_en_alt"})
        for nm in sorted(it["ur"]):
            add_urdu(nm, pc, kind, lvl, "wikidata_place_ur")
        for nm in sorted(it["ur_alt"]):
            add_urdu(nm, pc, kind, lvl, "wikidata_place_ur_alt")
    place_stats["kinds"] = dict(place_kinds)

    for p in pk_places:
        for nm in p["names"]:
            add(nm, {"id": p["unit"], "kind": p["kind"], "level": 4 if units[p["unit"]]["level"] == 4 else 3,
                     "src": "geonames_pk"})
    # GeoNames Urdu alternate names for the same places.
    for p in pk_places:
        for nm in sorted(alt_ur.get(p["geonameid"], ())):
            add(nm, {"id": p["unit"], "kind": p["kind"], "level": 4 if units[p["unit"]]["level"] == 4 else 3,
                     "src": "geonames_altv2_ur"})
    for f in foreign:
        for nm in f["names"]:
            add(nm, {"id": f"OUTSIDE:{f['cc']}", "kind": "foreign", "level": 0, "src": "geonames_cities"})

    # Overrides from the alias table (fixed table, former names, composites, drops, specials, pending).
    specials = alias_cfg["special_ids"]

    def related(a, b):
        return within(units, a, b) or within(units, b, a)

    def area_of(t):
        """The id of a target of the alias table that is an Admin area, or None."""
        if "name" not in t:
            return None
        hits = by_level_name.get((t["level"], fold_phrase(t["name"])), [])
        hits = [h for h in hits if units[h]["parent"] == area_of(t["in"])] if "in" in t else hits
        assert len(hits) == 1, f"alias target not found or ambiguous: {t}"
        return hits[0]

    # A name set by hand wins without a word. So say where it hides another place of its name, or contradicts the repairs.
    repaired = collections.defaultdict(set)
    for r in load_repair_rows(a.place_repairs):
        if r["area"] != "-":
            repaired[fold_phrase(r["name"])].add(r["area"])
    also = {fold_phrase(n): [area_of(t) for t in g["targets"]] for g in alias_cfg["also"] for n in g["names"]}
    conflicts_found = {}
    for al in alias_cfg["aliases"]:
        k, area = fold_phrase(al["key"]), area_of(al["target"])
        named = {c["id"] for c in keys.get(k, []) if c["kind"] in ("admin", "pk_town")}
        hidden = {i for i in named | repaired[k] if not area or not related(i, area)}
        if hidden := {i for i in hidden if not any(related(i, other) for other in also.get(k, []))}:
            conflicts_found[k] = sorted(f"{units[i]['name_en']} ({i})" for i in hidden)
    accepted = {fold_phrase(n) for g in alias_cfg["accepted_conflicts"] for n in g["names"]}
    if new := {k: v for k, v in conflicts_found.items() if k not in accepted}:
        raise SystemExit("aliases that hide another place of their name, or contradict place_repairs.tsv. Mend them, or write them "
                         "down in accepted_conflicts:\n" + "\n".join(f"  {k}: {', '.join(v)}" for k, v in new.items()))
    if gone := accepted - conflicts_found.keys():
        raise SystemExit(f"accepted_conflicts that are none any more: {sorted(gone)}")

    for al in alias_cfg["aliases"]:
        k = fold_phrase(al["key"])
        t = al["target"]
        keys[k] = []
        if "drop" in t:
            add(al["key"], {"id": "DROP", "kind": "drop", "level": 0, "src": "alias"})
        elif "country" in t:
            add(al["key"], {"id": f"OUTSIDE:{t['country']}", "kind": "foreign", "level": 0, "src": "alias"})
        elif "special" in t:
            # The resolver never picks kind "special". The Kashmir names get kind "iok", which it does pick.
            kind = "iok" if k in {fold_phrase(x) for x in rules["iok_alias_keys"]} else "special"
            add(al["key"], {"id": t["special"], "kind": kind, "level": 0, "src": "alias"})
        elif "pending" in t:
            add(al["key"], {"id": "PENDING:" + fold_phrase(t["pending"]).upper().replace(" ", "_"),
                            "kind": "pending", "level": 0, "src": "alias",
                            "counts_under": pending[k]["counts_under"]})
        else:
            area = area_of(t)
            add(al["key"], {"id": area, "kind": units[area]["kind"], "level": t["level"], "src": "alias"})

    # Places outside Pakistan, added in list version 4 (hence the v4 names, which are also in the output). This runs
    # after the aliases and only ever adds a candidate; it never removes or changes one.
    v4_stats, v4_src, v4_inputs = collections.Counter(), collections.Counter(), {}
    floor = rules["population_floor"]
    iok_codes = rules["iok_admin1_codes"]
    short_keep = {fold_phrase(x) for x in rules["country_altlabel_short_keep"]}
    r6_mode = rules["gated_village_only"]  # {"country": "foreign" | "suppress", "city": ...}
    v4_urdu_coll = {fold_phrase(x) for x in rules["urdu_dictionary_collisions"]}
    qual_adds, iok_adds, country_adds, city_adds = [], [], [], []
    for q in rules["qualified_phrases"]:
        qual_adds.append((q["key"], {"id": f"OUTSIDE:{q['cc']}", "kind": "foreign", "level": 0,
                                     "src": "curated_qualified"}))
    csnap = json.load(open(a.countries_wikidata, encoding="utf-8"))
    assert csnap.get("format") == "v4-countries", "expects the country Wikidata snapshot, format v4-countries"
    v4_inputs.update(countries_wikidata_sha256=sha256(a.countries_wikidata),
                     countries_wikidata_fetched_utc=csnap["fetched_utc"])
    for q in sorted(csnap["items"]):
        it = csnap["items"][q]
        ent = {"id": f"OUTSIDE:{it['iso']}", "kind": "foreign", "level": 0}
        for lab in it["en"]:
            country_adds.append((lab, dict(ent, src="wikidata_country_en")))
        for lab in it["en_alt"]:
            # Three characters or fewer (ISO codes such as KP) only from the whitelist.
            fl = fold_phrase(lab)
            if len(fl.replace(" ", "")) <= 3 and fl not in short_keep:
                v4_stats["country_altlabel_short_dropped"] += 1
                continue
            country_adds.append((lab, dict(ent, src="wikidata_country_en_alt")))
        for lab in it["ur"]:
            country_adds.append((lab, dict(ent, src="wikidata_country_ur")))
        for lab in it["ur_alt"]:
            country_adds.append((lab, dict(ent, src="wikidata_country_ur_alt")))
    v4_stats["countries_in_snapshot"] = len(csnap["items"])
    city_rows, iok_rows = [], []
    for r in _read_geonames(a.geonames_cities):
        cc = r["country code"]
        if cc == "PK":
            continue
        if r["admin1"] in iok_codes.get(cc, []):
            iok_rows.append(r)  # Indian-administered Kashmir has its own special Place; it is not foreign
        elif int(r["population"] or 0) >= floor or r["feature code"] == "PPLC":
            city_rows.append((int(r["population"] or 0), r))
    alt_v4, v4_inputs["altv2_v4_stats"] = read_altnames_ur(
        a.geonames_altv2, {r["geonameid"] for _, r in city_rows} | {r["geonameid"] for r in iok_rows})
    for r in iok_rows:
        ent = {"id": specials_id, "kind": "iok", "level": 0}
        for nm in sorted({r["name"], r["asciiname"]}):
            iok_adds.append((nm, dict(ent, src="geonames_iok_v4")))
        for nm in sorted(alt_v4.get(r["geonameid"], ())):
            iok_adds.append((nm, dict(ent, src="geonames_iok_altv2_ur")))
    city_rows.sort(key=lambda x: (-x[0], x[1]["geonameid"]))
    for pop, r in city_rows:
        ent = {"id": f"OUTSIDE:{r['country code']}", "kind": "foreign", "level": 0}
        for nm in sorted({r["name"], r["asciiname"]}):
            city_adds.append((nm, dict(ent, src="geonames_cities_v4")))
        for nm in sorted(alt_v4.get(r["geonameid"], ())):
            city_adds.append((nm, dict(ent, src="geonames_altv2_ur_foreign")))
    v4_stats.update(cities_in_layer=len(city_rows), iok_town_rows=len(iok_rows))

    def v4_put(key, entry, group):
        k = fold_phrase(key)
        if not k:
            return
        cur = keys.get(k, [])
        kinds = {c["kind"] for c in cur}
        if kinds & {"drop", "special", "pending"}:
            v4_stats[f"{group}_skip_drop_special_pending"] += 1
            return
        if entry["kind"] == "iok":
            if "iok" in kinds:
                v4_stats[f"{group}_skip_already_iok"] += 1
                return
            # The resolver ranks iok with the Pakistani places, so an iok candidate would hide a Pakistani village of
            # the same name even when the text has a village cue.
            if kinds & {"admin", "pk_town", "pk_village", "foreign"}:
                v4_stats[f"{group}_skip_iok_with_pakistani_or_foreign"] += 1
                return
            rule = "iok_new"
        else:
            if "foreign" in kinds:
                same = any(c["kind"] == "foreign" and c["id"] == entry["id"] for c in cur)
                v4_stats[f"{group}_{'same_id' if same else 'skip_second_foreign'}"] += 1
                return
            if "iok" in kinds:
                # Names in Indian-administered Kashmir never take a foreign reading.
                v4_stats[f"{group}_skip_iok_present"] += 1
                return
            # A shared name means the Pakistani place unless the text says otherwise (R1). A village needs a cue, so
            # without one the resolver falls back to the foreign place; those keys are counted apart (R6).
            if kinds & {"admin", "pk_town", "iok"}:
                rule = "R1_shared_pakistan_default"
            elif "pk_village" in kinds:
                if r6_mode.get(group, "foreign") == "suppress":
                    v4_stats[f"{group}_R6_suppressed_gated_village"] += 1
                    return
                rule = "R6_gated_village_only"
            else:
                rule = "foreign_only"
        add(key, entry)
        v4_stats[f"added_{group}_{rule}"] += 1
        v4_src[entry["src"]] += 1

    for group, adds in (("qual", qual_adds), ("iok", iok_adds), ("country", country_adds), ("city", city_adds)):
        for key, ent in adds:
            v4_put(key, ent, group)
    v4_inputs.update(foreign_rules_sha256=sha256(a.foreign_rules), foreign_population_floor=floor)

    # Official names of tehsils that no other source has. They fill gaps only: a name already in the list keeps its areas.
    cue_of_tehsil_name = {}
    for r in load_tehsil_names(a.tehsil_names):
        k = fold_phrase(r["name"])
        if keys.get(k) and k not in cue_of_tehsil_name:
            link_stats["tehsil_names_known"] += 1
            continue
        assert r["tehsil_id"] in units, f"no such area: {r}"
        add(r["name"], {"id": r["tehsil_id"], "kind": r["kind"], "level": 4, "src": "tehsil_names"})
        # A name of two tehsils needs a cue as well. One that is a tehsil and its town doesn't.
        cue_of_tehsil_name[k] = cue_of_tehsil_name.get(k, False) or r["cue"] or len({c["id"] for c in keys[k]}) > 1
    link_stats["tehsil_names_added"] = len(cue_of_tehsil_name)

    # Ambiguity flags. The resolver accepts an ambiguous name only with a cue or another Place nearby. English
    # dictionary words, the two curated lists and new one-word Urdu names are ambiguous; the curated overrides are not.
    extra_amb = {fold_phrase(x) for x in alias_cfg["english_ambiguous_extra"]}
    urdu_amb = {fold_phrase(x) for x in alias_cfg["urdu_ambiguous"]}
    override_amb = {fold_phrase(x) for x in alias_cfg["english_not_ambiguous_overrides"]}
    # One-word Urdu names that collected news used mostly as a place.
    not_amb_urdu = set(json.load(open(a.urdu_bare_flags, encoding="utf-8"))["not_ambiguous"])
    urdu_single = {k for k, cands in keys.items()
                   if cands and " " not in k and ARABIC_SCRIPT.search(k) and k not in old_flags
                   and any(c["src"] in URDU_SRC for c in cands)}
    amb = {}
    overrides_applied = 0
    for k in keys:
        single = " " not in k
        base = bool((single and k in words) or k in extra_amb or k in urdu_amb
                    or (k in urdu_single and k not in not_amb_urdu)
                    or k in v4_urdu_coll)
        if base and k in override_amb:
            overrides_applied += 1
        amb[k] = base and k not in override_amb
        if k in old_flags:
            amb[k] = old_flags[k]
    amb.update(cue_of_tehsil_name)
    # Urdu district names that collected news uses as the place nearly every time (checked on 8,557 Urdu Articles; a few
    # rare names with no other meaning are there on judgement). Everyday words and people's names keep their flag.
    for x in alias_cfg["urdu_not_ambiguous"]:
        assert fold_phrase(x) in amb, f"no such key: {x}"
        amb[fold_phrase(x)] = False
    # Read in the news for list version 6. The first are the place in nearly every use, whatever the older list says; the
    # others are mostly something else: a person, a word, a quarter of a city.
    for listed, flag in (("counts_without_a_cue", False), ("needs_a_cue", True)):
        for x in alias_cfg[listed]:
            assert fold_phrase(x) in amb, f"no such key: {x}"
            amb[fold_phrase(x)] = flag

    # How a name must stand to count: "beside" a word for its level, or in a "list" with a place of its province, not beside another of the "letters" of an abbreviation, or
    # also in "small" letters.
    marks = {"beside": alias_cfg["needs_a_cue"], "list": alias_cfg["counts_in_a_list"],
             "letters": alias_cfg["not_beside_a_letter"], "small": alias_cfg["in_small_letters"]}
    marks = {flag: {fold_phrase(n) for n in names} for flag, names in marks.items()}
    assert not (unknown := set().union(also, *marks.values()) - keys.keys()), f"no such key: {unknown}"

    ids_seen = collections.Counter()
    out_keys = {}
    for k, cands in keys.items():
        if not cands:
            continue
        out_keys[k] = {"ambiguous": amb[k], "candidates": cands}
        for flag, names in marks.items():
            if k in names:
                out_keys[k][flag] = True
        if k in also:  # see Gazetteer.elsewhere() in worker/naaas/resolve.py
            out_keys[k]["also"] = [{"id": i, "kind": "admin", "level": units[i]["level"], "src": "alias"} for i in also[k]]
        for c in cands:
            ids_seen[c["kind"]] += 1

    src_counts = collections.Counter(c["src"] for v in out_keys.values() for c in v["candidates"])
    keys_by_src = collections.Counter(s for v in out_keys.values() for s in {c["src"] for c in v["candidates"]})
    urdu_keys = [k for k in out_keys if ARABIC_SCRIPT.search(k)]
    out = {
        "built_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
        "inputs": {
            "hdx_zip_sha256": sha256(a.hdx_zip), "wikidata_snapshot_sha256": sha256(a.wikidata),
            "wikidata_fetched_utc": wd_snap["fetched_utc"], "geonames_pk_sha256": sha256(a.geonames_pk),
            "geonames_cities_sha256": sha256(a.geonames_cities), "aliases_sha256": sha256(a.aliases),
            "place_repairs_sha256": sha256(a.place_repairs), "tehsil_names_sha256": sha256(a.tehsil_names),
            "word_list": os.path.basename(a.words),
            "word_list_sha256": sha256(a.words),
            "urdu_bare_flags_sha256": sha256(a.urdu_bare_flags),
            "places_wikidata_sha256": sha256(a.places_wikidata),
            "places_wikidata_fetched_utc": place_snap["fetched_utc"],
            "geonames_altv2_zip_sha256": sha256(a.geonames_altv2),
            "attribution": "GeoNames (geonames.org), CC BY 4.0; cities15000 places (Pakistan, foreign cities and "
                           "Indian-administered Kashmir towns) and alternate names (isolanguage ur)",
            "old_gazetteer_sha256": sha256(a.old_gazetteer),
            "v4": v4_inputs,
        },
        "units": {pc: {k: v for k, v in u.items() if k != "adm1"} for pc, u in units.items()},
        "special_ids": specials,
        "pending": {v["pending_name"]: {"id": "PENDING:" + fold_phrase(v["pending_name"]).upper().replace(" ", "_"),
                                        "counts_under": v["counts_under"]} for v in pending.values()},
        "keys": out_keys,
        "stats": {
            "units_by_level": dict(collections.Counter(u["level"] for u in units.values())),
            "iok_units": sorted(iok_adm1), "wikidata_items": len(wd_items), "wikidata_link": dict(link_stats),
            "wikidata_link_conflicts": dict(conflicts), "wikidata_linked_items": len(wd_link),
            "geonames_pk_link": dict(pk_link),
            "pk_places": len(pk_places), "foreign_places": len(foreign), "keys": len(out_keys),
            "urdu_script_keys": len(urdu_keys),
            "candidate_kinds": dict(ids_seen), "ambiguous_keys": sum(1 for k in out_keys if out_keys[k]["ambiguous"]),
            "urdu_new_single_token_keys": len(urdu_single),
            "urdu_new_single_token_not_ambiguous": sum(1 for k in urdu_single if k in not_amb_urdu),
            "urdu_flag_list_size": len(not_amb_urdu),
            "ambiguity_overrides_applied": overrides_applied,
            "units_with_urdu_label": sum(1 for pc in units if unit_names.get(pc, {}).get("ur")),
            "wikidata_places": dict(place_stats), "geonames_altv2_ur": alt_stats,
            "candidate_src_counts": dict(src_counts), "keys_by_src": dict(keys_by_src),
            "foreign_v4": {"stats": dict(v4_stats), "sources_added": dict(v4_src)},
        },
    }
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print(json.dumps(out["stats"], ensure_ascii=False, indent=1))


def _read_geonames(zip_path):
    z = zipfile.ZipFile(zip_path)
    name = [n for n in z.namelist() if n.endswith(".txt") and "readme" not in n.lower()][0]
    cols = ["geonameid", "name", "asciiname", "alternatenames", "latitude", "longitude", "feature class",
            "feature code", "country code", "cc2", "admin1", "admin2", "admin3", "admin4", "population",
            "elevation", "dem", "timezone", "modified"]
    text = z.read(name).decode("utf-8")
    for row in csv.reader(io.StringIO(text), delimiter="\t", quoting=csv.QUOTE_NONE):
        if len(row) < len(cols):
            continue
        yield dict(zip(cols, row))


if __name__ == "__main__":
    main()
