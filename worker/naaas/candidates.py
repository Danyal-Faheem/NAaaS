"""The places an Article could be about: gazetteer matches in the title and body, ranked, plus the special values.

Same rules as the training set (at most 8 places, ranked by headline-and-lead mentions, then body mentions, then first
position). Options carry the label the Main place model reads, for example "Lahore, Lahore, Punjab".
"""
from . import resolve as rs

KEEP = 8
SPECIAL_LABEL = {"PAKISTAN_WIDE": "Pakistan-wide", "OUTSIDE_PAKISTAN": "Outside Pakistan",
                 "INDIAN_ADMINISTERED_KASHMIR": "Indian-administered Kashmir", "UNPLACED": "Unplaced"}


def named_in(gaz, cfg, dateline):
    """The areas that a dateline names, except provinces, which are too large to say which town of a name is meant."""
    if not dateline.strip():
        return ()
    found = []
    rs.resolve_segment(gaz, dateline, "D", None, cfg, found, False)
    ids = {m["counted"] for m in rs.finalise(gaz, found)} & gaz.units.keys()
    return sorted(i for i in ids if gaz.level_of(i) > 1 or gaz.units[i]["name_en"] == "Islamabad")


def mentions(gaz, cfg, title, body, dateline=""):
    """The places that the names in the title and body lead to. dateline: what was cut off before the body. It says which place a
    name of the text means, where the text leaves that open, but its own names aren't among the results."""
    found, hints = [], named_in(gaz, cfg, dateline)
    if title.strip():
        rs.resolve_segment(gaz, title, "H", None, cfg, found, False, hints)
    if body.strip():
        rs.resolve_segment(gaz, body, "B", None, cfg, found, False, hints)
    return rs.finalise(gaz, found, hints)


def rank(gaz, resolved):
    """Distinct places, best first: [{id, lead, body, first}]. `lead` counts the headline and first paragraph."""
    places = {}
    for r in resolved:
        pid = r["counted"]
        if not (pid.startswith("OUTSIDE:") or pid in gaz.units or pid == "INDIAN_ADMINISTERED_KASHMIR"):
            continue
        p = places.setdefault(pid, {"id": pid, "lead": 0, "body": 0, "first": None})
        if r["seg"] == "H" or r["para"] == 0:
            p["lead"] += 1
        if r["seg"] == "B":
            p["body"] += 1
        pos = (0 if r["seg"] == "H" else 1, r["a"])
        if p["first"] is None or pos < p["first"]:
            p["first"] = pos
    return sorted(places.values(), key=lambda p: (-p["lead"], -p["body"], p["first"]))


def label(gaz, pid):
    if pid.startswith("OUTSIDE"):
        return SPECIAL_LABEL["OUTSIDE_PAKISTAN"]
    if pid in SPECIAL_LABEL:
        return SPECIAL_LABEL[pid]
    return ", ".join(gaz.units[x].get("name_en") or "" for x in [pid] + gaz.ancestors(pid))


def options(gaz, ranked):
    """[(id, label)] for the Main place model. Places sharing a label merge into the first one."""
    # "Outside Pakistan" is always offered: the gazetteer can't list every foreign place an Article may name.
    ids = [p["id"] for p in ranked[:KEEP]] + ["PAKISTAN_WIDE", "OUTSIDE_PAKISTAN", "UNPLACED"]
    out = {}
    for pid in ids:
        out.setdefault(label(gaz, pid), "OUTSIDE_PAKISTAN" if pid.startswith("OUTSIDE") else pid)
    return [(pid, lab) for lab, pid in out.items()]
