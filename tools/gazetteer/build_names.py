"""Build the names of places for a news language without a place model: names.<lang>.v<n>.json for the worker.

python build_names.py --lang sd --areas data/boundaries/areas.v5.json --open-names names-other-languages.csv \
    --own names.sd.tsv --out data/gazetteer/names.sd.v3.json

Names of provinces, divisions and districts come from the open lists (Wikidata, Wikipedia titles, CLDR; the rows that may be
used). Everything else, and every correction, is set by hand in names.<lang>.tsv, which wins. No name of a tehsil or town
comes from a list unseen: many are ordinary words or people's names.
"""
import argparse
import csv
import hashlib
import itertools
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "worker"))
from naaas.names import key  # noqa: E402

FORMS = re.compile(r"\[([^\]]*)\]")


def forms(text):
    """'رت[و/ي] ديرو' is 'رتو ديرو' and 'رتي ديرو'."""
    parts = FORMS.split(text)
    choices = [part.split("/") if i % 2 else [part] for i, part in enumerate(parts)]
    return ["".join(c) for c in itertools.product(*choices)]


def main():
    ask = argparse.ArgumentParser()
    for name in ("--lang", "--areas", "--open-names", "--own", "--out"):
        ask.add_argument(name, required=True)
    got = ask.parse_args()
    areas = {a["id"]: a for a in json.load(open(got.areas, encoding="utf-8"))["areas"]}
    found = {}
    listed = [(a["id"], name) for a in areas.values() for name in [a["names"].get(got.lang), *a["spellings"].get(got.lang, [])] if name]
    with open(got.open_names, encoding="utf-8", newline="") as f:
        listed += [(r["id"], r["name"]) for r in csv.DictReader(f)
                   if r["id"] in areas and r["language"] == got.lang and r["decision"] in ("usable", "proposed") and not r["licence"].startswith("ODbL")]
    for area, name in sorted(listed, key=lambda x: areas[x[0]]["level"]):  # a district wins over the division named after it
        if areas[area]["level"] <= 3:
            found[key(got.lang, name)] = [area, "sure"]
    own, about = {}, {"abroad": [], "home": [], "general": []}
    with open(got.own, encoding="utf-8") as f:
        for line in f:
            if line.strip() and not line.startswith("#"):
                area, use, names = line.rstrip("\n").split("\t")
                if use in about and area == "-":  # words that say what an Article is about, not names of places
                    about[use] += [form for text in names.split("|") for form in forms(text)]
                    continue
                if use not in ("sure", "cue", "level", "town", "-") or area not in areas and area not in ("-", "OUT"):
                    raise SystemExit(f"not understood: {area} {use}")
                for text in names.split("|"):
                    for form in forms(text):
                        name = key(got.lang, form)
                        if own.setdefault(name, [area, use]) != [area, use]:
                            raise SystemExit(f"two areas for {form}: {own[name][0]} and {area}")
    found.update(own)
    out = {"lang": got.lang, "inputs": {os.path.basename(p): hashlib.sha256(open(p, "rb").read()).hexdigest()
                                        for p in (got.areas, got.open_names, got.own)},
           **{use: sorted(set(some)) for use, some in about.items() if some}, "names": dict(sorted(found.items()))}
    with open(got.out, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=0)
        f.write("\n")
    print(got.lang, len(found), "names,", len(own), "set by hand")


if __name__ == "__main__":
    main()
