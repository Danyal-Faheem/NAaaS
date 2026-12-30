#!/usr/bin/env python3
"""Correct HDX's file of Pakistan's areas by our own table, area_changes.tsv. build_boundaries.py and gazetteer/build.py both
read the result, so that the shapes, the area list and the place list can't disagree.

A row of the table changes one field of a tehsil: its "parent" (the district), its "name", or "joins", which makes it part of
another tehsil of its district. The old value must be what HDX has. The districts and divisions are then drawn anew from
their tehsils. Those that no row touches must come out as HDX has them, or this stops. "date" is that of the source, "checked" the day on which we
took the change over.

Needs shapely (2.2.0). Usage: python -I tools/correct_areas.py HDX.geojson.zip CORRECTED.geojson.zip
"""
import collections
import hashlib
import json
import os
import sys
import zipfile

from shapely import normalize, unary_union
from shapely.geometry import mapping, shape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from area_changes import changes, retired  # noqa: E402

LINES = "pak_adminlines.geojson"
SAME = 1e-9  # square degrees, about 10 square metres


def around(properties, level):
    """The fields that say in which larger areas something lies."""
    return {k: v for k, v in properties.items() if any(k.startswith(f"adm{n}_") for n in range(level + 1))}


def main(hdx, out):
    source = zipfile.ZipFile(hdx)
    data = {level: json.loads(source.read(f"pak_admin{level}.geojson")) for level in (1, 2, 3, 4)}
    tehsils = {f["properties"]["adm4_pcode"]: f for f in data[4]["features"]}
    districts = {f["properties"]["adm3_pcode"]: f for f in data[3]["features"]}
    changed = set()
    for r in changes():
        tehsil = tehsils[r["id"]]["properties"]
        if r["field"] == "parent":
            assert tehsil["adm3_pcode"] == r["old"], r
            changed |= {tehsil["adm3_pcode"], tehsil["adm2_pcode"]}
            tehsil.update(around(districts[r["new"]]["properties"], 3))
            changed |= {tehsil["adm3_pcode"], tehsil["adm2_pcode"]}
        elif r["field"] == "name":
            assert tehsil["adm4_name"] == r["old"], r
            tehsil["adm4_name"] = r["new"]
        elif r["field"] == "joins":
            whole = tehsils[r["new"]]
            assert whole["properties"]["adm3_pcode"] == tehsil["adm3_pcode"], r
            whole["geometry"] = mapping(normalize(unary_union([shape(whole["geometry"]), shape(tehsils.pop(r["id"])["geometry"])])))
        else:
            raise SystemExit(f"unknown field: {r}")
    # What build_boundaries.py writes into the area list
    version = {"sha256": hashlib.sha256(open(hdx, "rb").read()).hexdigest(), "corrected": max(r["checked"] for r in changes()),
               "retired": retired()}
    data[4]["features"] = list(tehsils.values())
    for level in (3, 2):
        parts = collections.defaultdict(list)
        for f in tehsils.values():
            parts[f["properties"][f"adm{level}_pcode"]].append(shape(f["geometry"]))
        for f in data[level]["features"]:
            area = f["properties"][f"adm{level}_pcode"]
            if area not in parts:  # Siachen, which HDX divides no further
                continue
            before, now = shape(f["geometry"]), normalize(unary_union(parts[area]))
            off = before.symmetric_difference(now).area
            if off > SAME and area not in changed:
                raise SystemExit(f"{area} isn't the sum of its tehsils: {off} square degrees differ")
            f["geometry"] = mapping(now)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, content in [*((f"pak_admin{level}.geojson", json.dumps(data[level], ensure_ascii=False).encode()) for level in data),
                              (LINES, source.read(LINES)), ("version.json", json.dumps(version).encode())]:
            z.writestr(zipfile.ZipInfo(name, (2026, 12, 29, 0, 0, 0)), content, zipfile.ZIP_DEFLATED)  # the same bytes on every run
    print(f"{len(tehsils)} tehsils; with another outline: {', '.join(sorted(changed))}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
