"""Check that this worker offers the same places and gives the same answers as the models did when they were trained.

Needs data/parity/ (Article text, never in git), with the uncompressed models' answers. v3.jsonl is for the place model and English's
text model: the title, the body and the places offered in training. v4.jsonl is for the text model of the other languages: the title,
and the body without the links to other stories. The compressed models differ on a few Articles.
Prints counts only.
Usage: python tools/check_parity.py [--limit N per language]
"""
import argparse
import json
import time

import numpy as np

from naaas import candidates, placement
from naaas.models import KINDS, REACH, TextModel
from naaas.run import DATA, FILES, check_areas, on_map, path, places, text_model

ap = argparse.ArgumentParser()
ap.add_argument("--limit", type=int, default=60)
args = ap.parse_args()

files = FILES["en"]
PLACES = ("gazetteer", "resolver_config", "place_model", "place_tokenizer")
assert [files[k] for k in PLACES] == [FILES["ur"][k] for k in PLACES], "English and Urdu no longer place with the same files"
gaz, cfg, place = places(*(files[k] for k in PLACES))
check_areas(gaz.units, on_map()["areas"])
print({lang: [v for k, v in f.items() if k.endswith("_model") or k in ("gazetteer", "names")] for lang, f in FILES.items()})


def sample(name, lang):
    rows = [json.loads(line) for line in open(f"{DATA}/parity/{name}.jsonl", encoding="utf-8")]
    return [r for r in rows if r["lang"] == lang][:args.limit]


def tell(lang, mine, same, started, more=""):
    print(f"{lang}: {len(mine)} Articles, same", ", ".join(f"{k} {v}" for k, v in same.items()), more,
          f"| {(time.time() - started) / len(mine):.2f} s per Article", flush=True)


for lang in ("en", "ur"):
    mine = sample("v3", lang)
    shows = placement.allowed(gaz.units)[lang]
    same, gap, started = dict.fromkeys(("places offered", "place", "shown area"), 0), [], time.time()
    for r in mine:
        options = candidates.options(gaz, candidates.rank(gaz, candidates.mentions(gaz, cfg, r["title"], r["body"])))
        p = [[i, float(v)] for (i, _), v in zip(options, place(r["title"], r["body"], [label for _, label in options]))]
        want = r["place"]
        same["places offered"] += [i for i, _ in p] == [i for i, _ in want]
        same["place"] += max(p, key=lambda o: o[1])[0] == max(want, key=lambda o: o[1])[0]
        same["shown area"] += len({placement.shown_area(gaz.units, o, shows) for o in (p, want)}) == 1
        gap.append(max(abs(v - dict(want).get(i, 0)) for i, v in p))
    tell(lang, mine, same, started, f"| place probability differs by {np.median(gap):.3f} (median), {max(gap):.3f} (most)")
for lang, files in FILES.items():
    text = text_model(files["text_model"], files["text_tokenizer"])
    mine = sample({"models/event-kind.v3.onnx": "v3", "models/event-kind.v4.onnx": "v4"}[files["text_model"]], lang)
    asked = {"event": TextModel.EVENTS, "kind": KINDS, "reach": REACH}
    same, started = dict.fromkeys((k for k in asked if k in mine[0]), 0), time.time()
    for r in mine:
        got = dict(zip(asked, text(f"{r['title']}\n{r['body']}" if "headline" in text.reads else r["body"])))
        for k in same:
            same[k] += asked[k][int(np.argmax(got[k]))] == r[k]
    tell(lang, mine, same, started)
