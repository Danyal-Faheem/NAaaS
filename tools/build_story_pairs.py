"""Build data/stories/pairs.<version>.npz: what decides whether two Articles report one event.

usage: PYTHONPATH=worker python tools/build_story_pairs.py ARTICLES PAIRS WORDS AREAS OUT
ARTICLES  JSON lines, a week of news to count how common each name, figure and place is
PAIRS     JSON lines of judged pairs: {"a": Article, "b": Article, "same": true or false}
WORDS     data/similar/word-weights.v1.npy
AREAS     the place list that the Articles' places are from, such as data/gazetteer/gazetteer.v8.json
An Article has source, lang, day, title, body, main_id, event_type, kind and mentions ([[place, times at the start, ...], ...]).

Both files hold news text, so neither is in the repository. Leave out the months that models are tested on.
"""
import json
import sys
import tempfile
from collections import Counter
from datetime import date

import numpy as np

from naaas import stories
from naaas.text import model_input

SLOTS = 1 << 20
SURE, MATCH, SHARE = .9, .5, .8
PENALTY = .3


def lines(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def record(ask, number, a):
    title, body = model_input(a["source"], a["title"], a["body"], a.get("dateline"))
    places = [m[0] for m in a["mentions"] or []]
    return ask.record(number, a["source"], a["lang"], date.fromisoformat(a["day"]).toordinal(), title, body[:4000], a["main_id"] or "UNPLACED",
                      a["event_type"], a["kind"], [m[0] for m in a["mentions"] or [] if m[1]] or places)


def rarity(counts, articles):
    """What each slot counts for: the rarer the more. What was never seen counts like something seen twice."""
    out = np.full(SLOTS, np.log(articles / 2))
    for slot, n in counts.items():
        out[slot] = np.log(articles / max(n, 2))
    return out


def fit(x, y):
    """Logistic regression with a penalty on large weights, by Newton's method: (mean, scale, weights), constant."""
    mean, scale = x.mean(0), x.std(0)
    scale[scale == 0] = 1
    z = np.column_stack([(x - mean) / scale, np.ones(len(x))])
    penalty, w = np.diag([1 / PENALTY] * x.shape[1] + [0]), np.zeros(z.shape[1])
    for _ in range(50):
        p = 1 / (1 + np.exp(-z @ w))
        w -= np.linalg.solve(z.T @ (z * (p * (1 - p))[:, None]) + penalty, z.T @ (p - y) + penalty @ w)
    return np.array([mean, scale, w[:-1]]), w[-1]


def main(articles, pairs, words, areas, out):
    words = dict(zip(("en", "ur"), np.load(words)))
    with open(areas, encoding="utf-8") as f:
        areas = json.load(f)["units"]
    empty = {"features": stories.FEATURES, "same": np.ones((3, 15)), "mixed": np.ones((3, 15)), "constant": [0, 0],
             "sure": SURE, "match": MATCH, "share": SHARE}

    def classifier(**known):
        with tempfile.NamedTemporaryFile(suffix=".npz") as f:
            np.savez(f, **{**empty, **known})
            f.flush()
            ask = stories.Classifier(f.name, words)
        ask.areas = areas
        return ask
    ask, counts, week = classifier(weights=np.ones(SLOTS)), {"en": Counter(), "ur": Counter()}, lines(articles)
    other = Counter()
    for a in week:
        bags = record(ask, 0, a)[3]
        counts[a["lang"]].update(bags["names"][0].tolist())
        other.update(bags["figures"][0].tolist() + bags["places"][0].tolist())
    # A name is as rare as in the language where it is commoner.
    weights = np.minimum.reduce([rarity(c, len(week)) for c in (*counts.values(), other)]).astype(np.float16)
    ask, judged, known = classifier(weights=weights), lines(pairs), {}
    for name, mixed in (("same", False), ("mixed", True)):
        some = [p for p in judged if (p["a"]["lang"] != p["b"]["lang"]) == mixed]
        use = some or judged  # without a judged pair of two languages, the others are read as if by names
        shelf, x = stories.Shelf(), []
        shelf.add([record(ask, i, a) for i, a in enumerate(a for p in use for a in (p["a"], p["b"]))])
        for i in range(0, 2 * len(use), 2):
            (about, bags), two = shelf.article(i), shelf.article(i + 1)
            x.append(ask.describe((about if some else ("another", *about[1:]), bags), two))
        known[name], constant = fit(np.array(x, float), np.array([p["same"] for p in use], float))
        known.setdefault("constant", []).append(constant)
        print(name, len(use), "pairs,", sum(p["same"] for p in use), "the same event", "" if some else "(none of two languages)")
        print("  ", dict(zip(stories.FEATURES, known[name][2].round(2).tolist())), "constant", round(constant, 2))
    np.savez_compressed(out, **{**empty, "weights": weights, **known})


if __name__ == "__main__":
    main(*sys.argv[1:])
