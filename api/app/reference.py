"""Reference data that changes only when the worker restarts: areas, Event types and Source names."""
from fastapi import HTTPException

DISTRICT, TEHSIL = 3, 4


class Reference:
    def __init__(self, conn):
        areas = conn.execute("select id, level, name_en as name, names, parent, shown, leads_to from areas order by id").fetchall()
        leads_to = {r["id"]: r.pop("leads_to") for r in areas}
        self.retired = {area: successor for area, successor in leads_to.items() if successor}
        on_map = [r for r in areas if r["id"] not in self.retired]
        self.areas = {r["id"]: r for r in on_map if r["level"] < TEHSIL or r["shown"]}  # tehsils only where some news language shows them
        self.not_shown = {r["id"]: r["parent"] for r in on_map if r["id"] not in self.areas}  # the others, with their district
        self.event_types = {r["id"]: r["name"] for r in conn.execute("select id, name from event_types order by position")}
        sources = conn.execute("select id, name, lang from sources order by name").fetchall()
        self.sources = {r["id"]: r["name"] for r in sources}
        self.meta = {r["key"]: r["value"] for r in conn.execute("select key, value from meta")}
        if "runs" not in self.meta or "shown_since" not in self.meta:
            raise HTTPException(503, "Still starting")
        self.placed = self.meta.get("placed_languages", ["en", "ur"])  # every Article of these gets a place, or is Unplaced
        self.surest = self.meta.get("surest_languages", [])  # only those whose text names one; the rest are only listed, as in the others
        # What a looser rule adds to them (worker/naaas/looser.py): "area", "country" for Pakistan as a whole, both or nothing.
        self.looser = {lang: sorted({kind for a in on_map for kind in (a["shown"] or {}).get(lang, {}).get("looser", [])}) for lang in self.surest}
        # Those whose districts reached the mark of their language in a test.
        self.tested = [lang for lang in self.placed if (shown := [a["shown"][lang] for a in self.areas.values()
                       if a["level"] == DISTRICT and lang in (a["shown"] or {})]) and all(s["tested"] for s in shown)]
        # Those whose Articles are checked for sensitive subjects. The worker calls it version 0 where it has no words for that.
        self.searched = [lang for lang, version in self.meta.get("words", {}).items() if version != "0"]
        self.translated = self.meta.get("translated", {})  # languages into which we have translated headlines
        self.languages = {r["lang"] for r in sources} | set(self.translated)
        self.children = {}
        for a in self.areas.values():
            self.children.setdefault(a["parent"], []).append(a["id"])

    def shown(self, area):
        """Which news languages a tehsil is counted for: {"ur": ["surest", false]}, so which Articles, and whether that was tested."""
        return {"shown": {lang: [s["which"], s["tested"]] for lang, s in area["shown"].items()}} if area["level"] == TEHSIL else {}

    def chain(self, area):
        """The area, then its parents up to the province."""
        while area:
            yield area
            area = self.areas[area]["parent"]

    def inside(self, area):
        """The area and everything in it."""
        out = [area]
        for x in out:
            out.extend(self.children.get(x, []))
        return out
