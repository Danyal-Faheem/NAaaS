"""Build the names that can prove a tehsil: tehsil-names.v5.json for the worker (worker/naaas/tehsils.py).

python tools/gazetteer/build_tehsil_names.py --tables data/borders --place-list data/gazetteer/gazetteer.v8.json \
    --out data/gazetteer/tehsil-names.v5.json

The names come from the tables of the study of borders and names. They tell for each name of a
tehsil or town how it counts and what else bears it. --take-from FOLDER first copies the columns we use from there to --tables.
confirmed-names.csv is from a later check and must be in --tables already: which source has each name, other than our place list.
Villages, neighbourhoods and union councils aren't used: too many of them share their name.

Each name in the result has
  tehsil   the area that it proves
  kind     "tehsil", "other name" (of the tehsil) or "town"
  needs    "", "no other district", "district" (the tehsil's own, and no other) or "tehsil" (that word beside the name)
  shared   what else bears it: "", "town" (or a larger area, or another meaning that the news knows), "village", "word" (or a
           person) or "abroad"
  unsure   true if the place list marks it as an ambiguous word or also has it as a place abroad
  word     true if it is an ordinary word, a clan or a person as well, or a short name in English. Then it isn't taken for a
           second place
  unconfirmed  true if no independent source has the name for this tehsil. Then it doesn't prove the tehsil, but still counts
           against others
  became   if the tehsil is a district by now: "same" on the same ground, "larger" together with others
Then follow the spellings of districts that the place list lacks, and the tehsils that now belong to another district.
"""
import argparse
import collections
import csv
import hashlib
import json
import os
import sys

sys.path[:0] = [os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", *path) for path in ((), ("..", "worker"))]
from area_changes import retired  # noqa: E402
from naaas.textnorm import fold_phrase  # noqa: E402

COLUMNS = {"sure-names.csv": ("language", "name", "tehsil_id", "kind", "counts", "shares_the_name_with", "why_the_condition"),
           "never-alone.csv": ("language", "name", "tehsil_id", "kind", "counts", "reason"),
           "cleared-names.csv": ("tehsil_id", "name_held", "decision", "condition_or_reason"),
           "tehsils.csv": ("id", "name_en", "district_today", "shares_name_with_own_district")}
CONFIRMED = "confirmed-names.csv"
SOURCES = {"census", "wikidata", "yearbook", "look"}  # look: a spelling matched by eye to the tehsil's own name. Else "none"
NEEDS = {"alone": "", "alone, if the text names no other district": "no other district",
         "the text must also name the district, and no other district": "district",
         "only when tehsil or taluka stands beside it": "tehsil"}  # without the remark in brackets
SHARED = {"": "", "another town or area": "town", "a well-known second meaning": "town", "something else in the news": "town",
          "villages only": "village", "a person or an ordinary word": "word", "a place abroad only": "abroad"}  # without the example
STRICTEST = ("", "no other district", "district", "tehsil")

# What the tables leave open. Language, town, its tehsil, needs, shared, and why.
BY_HAND = [
    ("en", "Qazi Ahmed", "Daulat Pur", "district", "word", "missing in the table; as Kazi Ahmed"),
    ("ur", "شرقپورشریف", "Sharak Pur", "no other district", "", "missing in the table; as شرقپور شریف"),
    ("ur", "راولاکوٹ", "Rawalakot", "", "", "cleared as a town; the table has it as a village only"),
    ("en", "Madina Town", "Faisalabad City", "district", "town", "cleared only where the text names Faisalabad"),
    ("ur", "مدینہ ٹاؤن", "Faisalabad City", "district", "town", "the same"),
    ("ur", "غلام محمد آباد", "Faisalabad City", "district", "town", "the same"),
    ("en", "Karimabad", "Ali Abad", "district", "town", "cleared only where the text names Hunza; also in Karachi"),
    ("ur", "کریم آباد", "Ali Abad", "district", "town", "the same"),
    ("en", "Matta", "Matta Shamozai", "tehsil", "village", "the whole tehsil, whose halves had other names; many villages have it"),
    ("ur", "مٹہ", "Matta Shamozai", "tehsil", "village", "the same"),
]
HELD = [("ur", "محراب پور", "two of the three Articles in which it proved a wrong tehsil without its district")]
NOT_DISTRICTS = {fold_phrase(n) for n in ("مری", "بنو", "ٹاٹا")}  # mostly the Marri tribe, 'become' and Tata
# Tehsils whose name is also an ordinary word, a clan, a person or the name of many places.
WORDS = {"Drug", "Wazir", "Chamber", "Mach", "Lakhi", "Dir", "Bhag", "Safi", "Mola", "Sui", "Mamund", "Hub", "Ali Abad",
         "Shahpur", "Ghazi", "Khar", "Gulberg Town", "Baluch", "Ambar", "Jati", "Hala", "Bela", "Nag", "Munda", "Shewa",
         "Tangi", "Topi"}
SHORT = 4  # Latin letters: a town with so few is often a word, too


def read(folder, table):
    with open(os.path.join(folder, table), encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def rows(folder, table):
    """The rows of a table. It was made when two tehsils were still drawn in halves, so the names of a second half count for the
    whole, and its own row says nothing any more."""
    joined = retired()
    return [{**r, "tehsil_id": joined.get(r["tehsil_id"], r["tehsil_id"])} if "tehsil_id" in r else r
            for r in read(folder, table) if r.get("id") not in joined]


def take(source, tables):
    """Copy the columns we use. The others hold sources and evidence, OpenStreetMap among them, whose licence we don't want here."""
    os.makedirs(tables, exist_ok=True)
    for table, columns in COLUMNS.items():
        with open(os.path.join(tables, table), "w", encoding="utf-8", newline="") as f:
            out = csv.DictWriter(f, columns, extrasaction="ignore", lineterminator="\n")
            out.writeheader()
            out.writerows(read(source, table))


def confirmed(tables, names):
    """The spellings that an independent source has, each with its tehsil, in whichever language the table lists them."""
    source = collections.defaultdict(set)
    for r in rows(tables, CONFIRMED):
        source[r["language"], fold_phrase(r["name"]), r["tehsil_id"]].add(r["source"])
    if wrong := set().union(*source.values()) - SOURCES - {"none"}:
        raise SystemExit(f"{CONFIRMED} has unknown sources: {sorted(wrong)}")
    if wrong := sorted(names.keys() - source.keys()):
        raise SystemExit(f"{CONFIRMED} doesn't have {len(wrong)} of the names: {wrong[:5]}")
    return {(name, t) for (_, name, t), found in source.items() if found & SOURCES}


def one_rule(found):
    """The row that counts for one name of one tehsil. A town's own row knows more than one for "another name", which is strict
    with every spelling that is also a word. Only where an area above has the same name, its row counts, whatever the kind."""
    above = [r for r in found if r["needs"] == "tehsil" and "same name" in r["why"]]
    known = [r for r in found if r["kind"] != "other name"]
    return max(above or known or found, key=lambda r: (STRICTEST.index(r["needs"]), r["shared"] == "town"))


def main():
    ask = argparse.ArgumentParser()
    for name in ("--tables", "--place-list", "--out"):
        ask.add_argument(name, required=True)
    ask.add_argument("--take-from")
    got = ask.parse_args()
    if got.take_from:
        take(got.take_from, got.tables)
    with open(got.place_list, encoding="utf-8") as f:
        place_list = json.load(f)
    places, units = place_list["keys"], place_list["units"]
    tehsils = {r["id"]: r for r in rows(got.tables, "tehsils.csv")}
    if wrong := [i for i in tehsils if units.get(i, {}).get("level") != 4]:
        raise SystemExit(f"not a tehsil in the place list: {wrong[:5]}")
    id_of = {name: [i for i, r in tehsils.items() if r["name_en"] == name] for name in {*WORDS, *(row[2] for row in BY_HAND)}}
    if wrong := [name for name, ids in id_of.items() if len(ids) != 1]:
        raise SystemExit(f"not the name of one tehsil: {wrong}")
    changed = collections.defaultdict(list)

    def is_larger(name):
        return any(c["kind"] == "admin" and units[c["id"]]["level"] < 4 for c in places.get(name, {"candidates": ()})["candidates"])

    found = collections.defaultdict(list)
    for r in rows(got.tables, "sure-names.csv"):
        if r["kind"] in ("tehsil", "other name", "town"):
            found[r["language"], fold_phrase(r["name"]), r["tehsil_id"]].append(
                {"kind": r["kind"], "needs": NEEDS[r["counts"].split(" (")[0]], "shared": SHARED[r["shares_the_name_with"].split(":")[0]],
                 "why": r["why_the_condition"]})
    names = {key: one_rule(same) for key, same in found.items()}

    cleared = rows(got.tables, "cleared-names.csv")
    became = {r["tehsil_id"]: ground for ground, reason in (("larger", "only beside the word tehsil"),
                                                            ("same", "bare name counts too: the new district"))
              for r in cleared if r["condition_or_reason"].startswith(reason)}
    own_names = {(lang, name) for lang, name, t in names if any(r["kind"] != "town" for r in found[lang, name, t])}
    for (lang, name, t), r in names.items():
        if became.get(t) == "larger" and (lang, name) in own_names and r["needs"] != "tehsil":
            changed["only beside the word tehsil: the new district of this name is larger"].append(name)
            names[lang, name, t] = {**r, "needs": "tehsil"}
    for lang, name, tehsil, needs, shared, _ in BY_HAND:
        changed["set by hand"].append(name)
        names[lang, fold_phrase(name), id_of[tehsil][0]] = {"kind": "town", "needs": needs, "shared": shared, "why": ""}
    for lang, name, _ in HELD:
        gone = [key for key in names if key[:2] == (lang, fold_phrase(name))]
        changed["held"] += [name] * bool(gone)
        for key in gone:
            del names[key]
    never = {(r["language"], fold_phrase(r["name"]), r["tehsil_id"]) for r in rows(got.tables, "never-alone.csv")}
    if wrong := [key for key, r in names.items() if r["needs"] != "tehsil" and key in never]:
        raise SystemExit(f"these never prove the tehsil, says never-alone.csv: {wrong}")

    sourced = confirmed(got.tables, names)
    out = collections.defaultdict(lambda: collections.defaultdict(list))
    districts = {}
    for (lang, name, t), r in sorted(names.items()):
        entry = {"tehsil": t, "kind": r["kind"], "needs": r["needs"], "shared": r["shared"]}
        place = places.get(name)
        if place and all(c["src"] == "tehsil_names" for c in place["candidates"]):
            place = None  # the list has it from these same tables, so its flag says nothing about other uses of the name
        if place["ambiguous"] or any(c["kind"] in ("foreign", "iok") for c in place["candidates"]) if place else r["shared"] in ("word", "abroad"):
            entry["unsure"] = True
        if tehsils[t]["name_en"] in WORDS if (lang, name) in own_names else lang == "en" and len(name.replace(" ", "")) <= SHORT:
            entry["word"] = True
        if t in became and (lang, name) in own_names:
            entry["became"] = became[t]
        if (name, t) not in sourced:
            entry["unconfirmed"] = True
        out[lang][name].append(entry)
        if (("same name" in r["why"] and tehsils[t]["shares_name_with_own_district"] == "yes" or "spelling of the name of its district" in r["why"])
                and not is_larger(name) and name not in NOT_DISTRICTS):
            districts[name] = units[t]["parent"]

    def words(name):
        return sorted(fold_phrase(name).split())

    moved = {}  # 'Lower Dir' there is 'Dir Lower' here
    for t, r in tehsils.items():
        for i, unit in units.items():
            if unit["level"] == 3 and i != units[t]["parent"] and words(unit["name_en"]) == words(r["district_today"]):
                moved[t] = i

    result = {"inputs": {os.path.basename(p): hashlib.sha256(open(p, "rb").read()).hexdigest()
                         for p in [*(os.path.join(got.tables, t) for t in (*COLUMNS, CONFIRMED)), got.place_list]},
              "names": out, "districts": dict(sorted(districts.items())), "moved_to": moved}
    with open(got.out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=0)
        f.write("\n")
    for why, which in changed.items():
        print(f"{why} ({len(which)}):", "; ".join(sorted(set(which))))
    for lang in out:
        print(lang, len(out[lang]), "names,", dict(collections.Counter(r["needs"] or "nothing" for all_ in out[lang].values() for r in all_)),
              sum("unconfirmed" in r for all_ in out[lang].values() for r in all_), "unconfirmed")


if __name__ == "__main__":
    main()
