"""Our corrections of HDX's areas, from area_changes.tsv: one changed field of one tehsil per row, with its source."""
import csv
import os


def changes():
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "area_changes.tsv"), encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


def retired():
    """The tehsils that joined another one, each with the one that it is part of now. Our older tables still name them."""
    return {r["id"]: r["new"] for r in changes() if r["field"] == "joins"}
