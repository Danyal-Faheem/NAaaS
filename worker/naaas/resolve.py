"""Gazetteer lookup and resolution of place mentions.

A mention is a run of word tokens matched against gazetteer keys. Mentions come either from gazetteer
n-gram scanning (the way the worker uses it) or from a name tagger's location spans (unused today).
"""
import collections
import re

from .textnorm import fold_phrase, fold_token, paragraphs, sentence_spans, word_spans

LEVEL_WORDS = {"division": 2, "ڈویژن": 2, "district": 3, "ضلع": 3, "tehsil": 4, "تحصیل": 4, "taluka": 4, "taluqa": 4, "subdivision": 4,
               "تعلقہ": 4, "تعلقه": 4}  # تعلقہ (tehsil) with the Arabic-heh spelling too
SUB = ("sub", "سب")  # a sub-division, which is two words here, is no division but about as large as a tehsil
MAX_WINDOW = 4
MARK = re.compile(r"[.۔,،:؛;!?؟()–—|\n]")  # what stands on the other side doesn't belong to a name
JOINED = re.compile(r"\s*(?:[,،]?\s*(?:and|&|اور)|[,،/]|or|یا)\s*", re.I)  # between two names of a list
OUT = "OUTSIDE:"
# Names of letters in Urdu. "کے پی" is part of a longer abbreviation beside one: کے پی ٹی, بی جی بی. "کے" is left out: it also means "of".
LETTERS = "اے بی سی ڈی ای ایف جی ایچ آئی جے ایل ایم این او پی کیو آر ایس ٹی یو وی ڈبلیو ایکس وائی زیڈ"
# Whole abbreviations, after which the province is named: آئی جی کے پی, the head of its police. Not آئی ایس کے پی, a militant group.
WHOLE = ("آئی جی", "اے آئی جی", "ڈی آئی جی", "سی ٹی ڈی", "پی ٹی آئی", "پی ڈی ایم اے", "پی پی پی", "اے این پی", "جے یو آئی", "سی ایم")
DASH = re.compile(r"\s+[-–—]\s")


class Gazetteer:
    def __init__(self, path, cfg):
        g = __import__("json").load(open(path, encoding="utf-8"))
        self.keys = g["keys"]
        self.units = g["units"]
        self.pending = g["pending"]
        self.special = g["special_ids"]
        self.maxlen = max(len(k.split()) for k in self.keys)
        self.cue = {fold_phrase(w) for w in cfg["resolution"]["place_cue_words"]}
        self.qual = {fold_phrase(w) for w in cfg["resolution"]["qualifier_foreign_words"]}
        self.org = {fold_phrase(w) for w in cfg["resolution"]["org_suffix_words"]}
        self.letters = {fold_token(w) for w in LETTERS.split()}
        self.whole = {fold_phrase(w) for w in WHOLE}
        self.level_cue = self.cue - {fold_phrase(w) for w in ("village", "گاؤں", "chak", "چک", "علاقہ")}
        self.level_words = {fold_phrase(k): v for k, v in LEVEL_WORDS.items()}
        self.village_words = {fold_phrase(w) for w in ("village", "گاؤں", "chak", "چک")}
        self.pakistan_words = {fold_phrase(w) for w in ("Pakistan", "پاکستان")}
        self.stats = collections.Counter()

    def levels(self, words):
        """The level that each word of a text stands for, or None."""
        found = [self.level_words.get(w) for w in words]
        return [4 if level == 2 and k and words[k - 1] in SUB else level for k, level in enumerate(found)]

    # ----- hierarchy helpers -----
    def ancestors(self, pc):
        out, cur = [], self.units.get(pc, {}).get("parent")
        while cur:
            out.append(cur)
            cur = self.units.get(cur, {}).get("parent")
        return out

    def counted(self, pid):
        if pid.startswith("PENDING:"):
            for v in self.pending.values():
                if v["id"] == pid:
                    return v["counts_under"]
        return pid

    def level_of(self, pid):
        if pid in self.units:
            return self.units[pid]["level"]
        if pid.startswith("PENDING:"):
            return self.level_of(self.counted(pid))
        return 0  # specials, foreign

    def is_place_in_pk(self, pid):  # Admin area, pending area, or Indian-administered Kashmir
        return pid in self.units or pid.startswith("PENDING:") or pid == "INDIAN_ADMINISTERED_KASHMIR"

    def related(self, a, b):
        """True if a and b are equal, or one contains the other (nested)."""
        if a == b:
            return True
        ca, cb = self.counted(a), self.counted(b)
        return ca == cb or ca in self.ancestors(cb) or cb in self.ancestors(ca)

    def province_of(self, pid):
        """Every area's province. A place abroad is itself."""
        return [pid, *self.ancestors(pid)][-1]

    def district_of(self, pid):
        """The district of a tehsil. Every other area is itself."""
        return self.units[pid]["parent"] if pid in self.units and self.level_of(pid) == 4 else pid

    # ----- candidate choice -----
    def elsewhere(self, entry, others):
        """For a name that means different places in different parts of the country: the one that the rest of the Article speaks
        for, or None. others: the ids of the Article's other names.

        A place is close if they name its district, something in it, or its division. A name that mostly means one place means
        another one only if all other names are near that one, so a list of towns changes nothing. One that mostly means a place
        abroad needs only that no other place abroad is named. An ambiguous name means the one place that is close, or else the
        only one in a province that is named."""
        here = [o for o in others if o in self.units]

        def near(c):
            home = self.district_of(self.counted(c["id"]))
            return [o for o in here if self.related(o, home)]

        def close(c):
            return any(self.level_of(o) > 1 or o == c["id"] for o in near(c))

        if entry["ambiguous"]:
            places = entry["candidates"] + entry["also"]
            found = [c for c in places if close(c)] or [c for c in places if near(c)]
        elif entry["candidates"][0]["kind"] == "foreign":
            found = [] if any(o.startswith(OUT) for o in others) else [c for c in entry["also"] if close(c)]
        else:
            found = [c for c in entry["also"] if close(c) and len(near(c)) == len(here)]
        return found[0] if len(found) == 1 else None

    def candidates(self, key):
        entry = self.keys.get(key)
        return entry["candidates"] if entry else []

    def choose(self, cands, window_levels, qualified, context, pk_gate_ok):
        """Pick one candidate or return None (a homonym left to the caller) / ('UNPLACED',)."""
        foreign = [c for c in cands if c["kind"] == "foreign"]
        pak = [c for c in cands if c["kind"] in ("admin", "iok", "pending", "pk_town")]
        village = [c for c in cands if c["kind"] == "pk_village"] if pk_gate_ok else []
        if qualified and foreign:
            return foreign, "qualifier"
        if pak:
            pool = pak
        elif village:
            pool = village
        else:
            return foreign, "foreign_only"
        if window_levels:
            lv = [c for c in pool if c.get("level") in window_levels or self._lvl(c) in window_levels]
            if lv:
                pool = lv
        adm = [c for c in pool if c["kind"] in ("admin", "iok", "pending")]
        if adm:
            pool = adm
        best = min(self._pref(c) for c in pool)
        pool = [c for c in pool if self._pref(c) == best]
        return pool, "pref"

    def _lvl(self, c):
        return self.level_of(c["id"])

    @staticmethod
    def _pref(c):
        # district first, then division, tehsil, province; Admin areas before PK places
        order = {3: 0, 2: 1, 4: 2, 1: 3}
        base = 0 if c["kind"] in ("admin", "iok", "pending") else 10
        return base + order.get(c.get("level", 0), 9)

    def resolve_pool(self, pool, ctx_ids):
        """Homonyms: prefer the candidate related to context ids, else the lowest common parent, else Unplaced."""
        ids = []
        for c in pool:
            cid = c.get("unit", c["id"]) if c["kind"] == "iok" else c["id"]
            cid = c["id"]
            if cid not in ids:
                ids.append(cid)
        if len(ids) == 1:
            return ids[0], pool[0]
        rel = [i for i in ids if any(self.related(i, o) for o in ctx_ids)]
        if len(rel) == 1:
            return rel[0], next(c for c in pool if c["id"] == rel[0])
        # lowest common ancestor below province
        chains = [[i] + self.ancestors(i) for i in ids if i in self.units]
        if len(chains) == len(ids) and chains:
            common = [x for x in chains[0] if all(x in ch for ch in chains[1:])]
            common = [x for x in common if self.units[x]["level"] >= 2]
            if common:
                lca = common[0]
                return lca, {"id": lca, "kind": "admin", "level": self.units[lca]["level"]}
        return "UNPLACED", None


def scan_words(gaz, text):
    """Word tokens of text with folded forms, plus gazetteer n-gram matches (longest first, non-overlapping)."""
    spans = word_spans(text)
    toks = [fold_token(text[a:b]) for a, b in spans]
    matches, i = [], 0
    while i < len(toks):
        hit = None
        for L in range(min(gaz.maxlen, len(toks) - i), 0, -1):
            key = " ".join(toks[i:i + L])
            if key in gaz.keys:
                hit = (i, i + L, key)
                break
        if hit:
            matches.append(hit)
            i = hit[1]
        else:
            i += 1
    return spans, toks, matches


def sentence_index(text):
    idx = [0] * len(text)
    for k, (a, b) in enumerate(sentence_spans(text)):
        for p in range(a, b):
            idx[p] = k
    return idx


def resolve_segment(gaz, text, seg, mentions_char, cfg, out, tagged, hints=()):
    """Resolve matches in one segment. mentions_char: list of (char_start, char_end, label) from a tagger
    or None for arm G. Appends resolved mentions to out. hints: areas that the dateline names. They vouch for an unsure name of the
    text, and in finalise() they choose between several places of one name, but they are never places of the Article themselves."""
    spans, toks, matches = scan_words(gaz, text)
    levels = gaz.levels(toks)
    sent_of = sentence_index(text)
    para_bounds = paragraphs(text)
    capitals = any(ch.isupper() for ch in text)  # without any, small letters say nothing

    def para_of(pos):
        for k, (a, b) in enumerate(para_bounds):
            if a <= pos < b + 1:
                return k
        return -1

    if mentions_char is not None:
        loc = [(a, b) for a, b, lab in mentions_char if lab in ("location", "LOC")]
        bad = [(a, b) for a, b, lab in mentions_char if lab in ("person", "organization", "PER", "ORG")]
        keep = []
        for wi, wj, key in matches:
            a, b = spans[wi][0], spans[wj - 1][1]
            if any(a < be and b > bs for bs, be in bad):
                gaz.stats["drop_inside_person_org"] += 1
                continue
            if not any(a >= ls and b <= le for ls, le in loc):
                gaz.stats["drop_not_tagged_location"] += 1
                continue
            keep.append((wi, wj, key))
        matches = keep

    def beside_a_neighbour(n):
        """'مظفرآباد، باغ اور حویلی': the name before or after it in a list is a place of its province."""
        mine = {gaz.province_of(c["id"]) for c in gaz.candidates(matches[n][2])}
        return any(0 <= first < len(matches) - 1 and JOINED.fullmatch(text, spans[matches[first][1] - 1][1], spans[matches[first + 1][0]][0])
                   and any(gaz.province_of(c["id"]) in mine for c in gaz.candidates(matches[other][2]))
                   for first, other in ((n - 1, n - 1), (n, n + 1)))

    def in_abbreviation(wi):
        """Whether the letters that touch the name make it part of a longer abbreviation."""
        first = wi
        while first and toks[first - 1] in gaz.letters and not MARK.search(text[spans[first - 1][1]:spans[first][0]]):
            first -= 1
        return first < wi and " ".join(toks[first:wi]) not in gaz.whole

    deferred = []
    for n, (wi, wj, key) in enumerate(matches):
        a, b = spans[wi][0], spans[wj - 1][1]
        entry = gaz.keys[key]
        after = [toks[k] for k in range(wj, min(wj + 2, len(toks))) if not MARK.search(text[b:spans[k][0]])]
        before = toks[wi - 1] if wi and not MARK.search(text[spans[wi - 1][1]:a]) else ""
        if after and (after[0] in gaz.org or " ".join(after) in gaz.org):
            gaz.stats["drop_org_suffix"] += 1
            continue
        # a tank, a sale, tours. But The Nation can open with "peshawar - The governor".
        if capitals and text[a:b].islower() and not entry.get("small") and not (seg == "B" and wi == 0 and DASH.match(text, b)):
            gaz.stats["drop_small_letters"] += 1
            continue
        if entry.get("letters") and (in_abbreviation(wi) or before.isdigit() or any(w in gaz.letters or w.isdigit() for w in after[:1])):
            gaz.stats["drop_letters"] += 1
            continue
        cands = entry["candidates"]
        if any(c["kind"] == "drop" for c in cands):
            gaz.stats["drop_alias"] += 1
            continue
        lo, hi = max(0, wi - MAX_WINDOW), min(len(toks), wj + MAX_WINDOW)
        window = set(toks[lo:hi])
        # A name that is mostly something else needs the word beside it: "علاقہ مکین" are residents, "تحصیل مکین" is Makin.
        beside = {before, *after[:1]}
        cue = bool(beside & gaz.level_cue) if entry.get("beside") else bool(window & gaz.cue)
        # "ضلع ساہیوال" is the district, whatever else is named. After a name, ضلع belongs to the next one.
        settled = "also" in entry and (bool(before) and levels[wi - 1] in (2, 3) or bool(after) and after[0] != "ضلع" and levels[wj] in (2, 3))
        cue = cue or bool(entry.get("list")) and beside_a_neighbour(n)
        window_levels = {level for level in levels[lo:hi] if level}
        sent = sent_of[a]
        qualified = bool(set(toks[max(0, wi - 6):min(len(toks), wj + 6)]) & gaz.qual)
        if entry["ambiguous"] and not cue:
            # An ambiguous key without a cue goes to the same-sentence context pass below. For the tagged
            # arms that pass also needs a location tag; arm G has no tagger, so it is accepted on context alone.
            deferred.append((wi, wj, key, a, b, sent, para_of(a), window_levels, qualified))
            continue
        village_ok = cue and bool(window & gaz.village_words)
        pool, why = gaz.choose(cands, window_levels, qualified, [], village_ok)
        if isinstance(pool, list) and not pool:
            gaz.stats["drop_no_candidate"] += 1
            continue
        out.append({"key": key, "a": a, "b": b, "seg": seg, "sent": sent, "para": para_of(a),
                    "pool": pool, "why": why, "village_ok": village_ok, "ambiguous": entry["ambiguous"],
                    "window_levels": window_levels, "qualified": qualified, "cue": cue, "settled": settled})
    for wi, wj, key, a, b, sent, para, window_levels, qualified in deferred:
        # Tagged location with no cue: accept only when another Place in the same sentence relates to it.
        cands = gaz.candidates(key)
        pool, why = gaz.choose(cands, window_levels, qualified, [], False)
        if not pool:
            gaz.stats["drop_ambiguous_no_context"] += 1
            continue
        ctx = [m["pool"][0]["id"] for m in out if m["seg"] == seg and m["sent"] == sent and not m["ambiguous"]
               and m["pool"] and m["pool"][0]["id"] in gaz.units]
        ids = {c["id"] for c in pool}
        smaller = {i for i in ids if gaz.level_of(i) > 1}  # "سرحد" is the border, whatever town the report comes from
        if "also" in gaz.keys[key]:  # finalise() asks the whole Article
            out.append({"key": key, "a": a, "b": b, "seg": seg, "sent": sent, "para": para, "pool": [], "why": "elsewhere",
                        "village_ok": False, "ambiguous": True, "window_levels": window_levels, "qualified": qualified, "cue": False})
        elif any(gaz.related(i, o) for i in ids for o in ctx) or any(gaz.related(i, o) for i in smaller for o in hints):
            out.append({"key": key, "a": a, "b": b, "seg": seg, "sent": sent, "para": para, "pool": pool,
                        "why": "ambiguous_context", "village_ok": False, "ambiguous": True,
                        "window_levels": window_levels, "qualified": qualified, "cue": False})
            gaz.stats["ambiguous_accepted_context"] += 1
        else:
            gaz.stats["drop_ambiguous_no_context"] += 1


def finalise(gaz, mentions, hints=()):
    """Choose one id per mention (homonyms by context), gate villages, then apply Not specified."""
    ctx_all = []
    for m in mentions:
        if len(m["pool"]) == 1:
            ctx_all.append(m["pool"][0]["id"])
    resolved = []
    for m in mentions:
        pool = m["pool"]
        entry = gaz.keys[m["key"]]
        if "also" in entry and not m.get("settled") and not m["qualified"]:
            others = [mm["pool"][0]["id"] for mm in mentions if mm["key"] != m["key"] and len(mm["pool"]) == 1]
            other = gaz.elsewhere(entry, others) or hints and gaz.elsewhere(entry, others + list(hints))
            pool = [other] if other else pool
        if not pool:
            gaz.stats["drop_ambiguous_no_context"] += 1
            continue
        ids_here = {c["id"] for c in pool}
        if len(ids_here) == 1:
            pid = pool[0]["id"]
            kind = pool[0]["kind"]
        else:
            same_sent = [mm["pool"][0]["id"] for mm in mentions if mm is not m and len(mm["pool"]) == 1
                         and mm["seg"] == m["seg"] and mm["sent"] == m["sent"]]
            pid, pick = gaz.resolve_pool(pool, same_sent)
            if pid == "UNPLACED" and same_sent == [] and ctx_all:
                pid, pick = gaz.resolve_pool(pool, ctx_all)
            if pid == "UNPLACED" and hints:
                pid, pick = gaz.resolve_pool(pool, list(hints))
            kind = (pick or {}).get("kind", "admin")
        if kind == "pk_village" and not m["village_ok"]:
            # Village gate: a sibling Admin area in the article under the same tehsil or district.
            ok = any(gaz.related(pid, o) or pid in gaz.ancestors(o) for o in ctx_all if o in gaz.units)
            if not ok:
                gaz.stats["drop_village_gate"] += 1
                continue
        if kind == "pk_village" or kind == "pk_town":
            pid = pid  # unit id (tehsil or district)
        if pid == "UNPLACED":
            gaz.stats["unplaced_homonym"] += 1
            continue
        if pid.startswith("OUTSIDE:"):
            pass
        cid = gaz.counted(pid)
        resolved.append({"id": pid, "counted": cid, "kind": kind, "seg": m["seg"], "sent": m["sent"],
                         "para": m["para"], "key": m["key"], "a": m["a"]})
    return resolved


def not_specified(gaz, resolved):
    """Drop Places that are ancestors of another resolved Place in the article (Not specified rule)."""
    ids = {r["counted"] for r in resolved if r["counted"] in gaz.units}
    drop = set()
    for i in ids:
        for j in ids:
            if i != j and i in gaz.ancestors(j):
                drop.add(i)
    return [r for r in resolved if r["counted"] not in drop]


def main_place(gaz, resolved, lead_segments, pakistan_in_lead):
    """Main place per spike_config.json main_place rule. lead_segments: set of (seg, para) that form the lead."""
    def is_lead(r):
        return (r["seg"] == "S") or (r["seg"] == "B" and r["para"] == 0)

    places = [r for r in resolved if r["counted"] in gaz.units or r["counted"] == "INDIAN_ADMINISTERED_KASHMIR"]
    foreign = [r for r in resolved if r["counted"].startswith("OUTSIDE:")]
    if places:
        lead = [r for r in places if is_lead(r)]
        pool = lead if lead else places
        cnt = collections.Counter(r["counted"] for r in pool)
        first = {}
        for r in pool:
            first.setdefault(r["counted"], (r["seg"] != "S", r["a"]))
        top = max(cnt.values())
        tied_provinces = [k for k in cnt if cnt[k] == top and gaz.level_of(k) == 1]
        if len(tied_provinces) >= 2:
            # The rule for a tie. Not specified has already removed any province that contains another resolved
            # Place, so nothing in the Article picks one of these provinces. Glossary: Unplaced is a name that
            # could be several Places with nothing to choose between them. Position in the text does not decide it.
            gaz.stats["province_tie_unplaced"] += 1
            return "UNPLACED", "province_tie"
        best = sorted(cnt, key=lambda k: (-cnt[k], first[k]))[0]
        return best, "lead" if lead else "body"
    if foreign:
        return "OUTSIDE_PAKISTAN", "foreign_only"
    if pakistan_in_lead:
        return "PAKISTAN_WIDE", "country_lead"
    return "UNPLACED", "none"
