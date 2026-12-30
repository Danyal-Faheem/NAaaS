"""Which area the map counts an Article at, from the Main place model's probabilities.

Kept apart from the models' results on purpose: a change here is applied to the stored probabilities, so no model runs again.
"""
from . import cases
from .candidates import SPECIAL_LABEL

KASHMIR_UNITS = ("XJK.001", "XJK.004")
TEHSIL = 4
# What each level shows in each news language, from 1 (province) to 4 (tehsil). "which": "all" Articles that reach the cut-off,
# or only the "surest" of them, whose text names the area itself or a place that can only be there. "tested": whether a test
# reached the language's mark. An untested level shows the surest only; levels 1 to 3 of a language whose test is still to come
# are the exception.
# A level that isn't here failed its test or is off, and its Articles move up. "for": the [run, evidence.version()] it was
# checked with; with other models, another place list or another check of the text it is off until that was checked too.
# "not_from": Sources it leaves out.
# "reach", at level 3: how sure the text model must be that the matter lies in more than one district. If it is sooner the province
# than the whole country, the Article counts in the province. Without it, or without that answer, the place alone decides.
# "in" holds what differs inside an area: a province that failed, or a tehsil with a doubtful border.
# Articles in a language that isn't here are listed but never placed, typed or counted, even when its models already work
# through them: that comes first, so that a language is never shown half done.
PROVISIONAL = {"which": "all", "cutoff": 0.8, "tested": False}
PASSED = {**PROVISIONAL, "tested": True}  # 29 December 2026: 84% of 61 deadly events in the right district
NAMED = {"which": "surest", "cutoff": 0.8, "tested": False}  # names alone place these languages, so the cut-off decides nothing
LOOSER = 0.75  # the probability that the answers of looser.py are stored with, below every cut-off
# What is shown of them: "area" for areas, "country" for Pakistan as a whole. Only what passed its reading. About says
# what is on. Switched off by hand with python -m naaas.hide.
LOOSER_ON = {"sd": ["area", "country"], "ps": ["area"]}
DISPLAY = {lang: {"levels": dict.fromkeys("123", level)} for level, langs in ((PROVISIONAL, ("en", "ur")),
           *(({**NAMED, "looser": on}, (lang,)) for lang, on in LOOSER_ON.items())) for lang in langs}
DISPLAY["en"]["levels"]["3"] = PASSED  # only districts were tested
# 30 December 2026: of a sample of what this shows, AI models that didn't know how it was chosen found the tehsil right in 132 of 144
# English and 174 of 185 Urdu Articles. No person has checked that, so tehsils stay "not tested". Where the text proves
# the tehsil, the model needn't be sure of it, but where it gave the tehsil next to nothing, just 13 of 21 were right.
for lang, run in (("en", "f2822b489b9f"), ("ur", "398869d77529")):
    DISPLAY[lang]["levels"]["4"] = {**NAMED, "cutoff": 0.05, "for": [run, "5"]}
# News of the whole Punjab that is told from Lahore. 30 December 2026: right in 49 of 53 Articles by the same kind of reading. Other
# cities, and Pakistan as a whole, failed theirs or had too few.
LAHORE = "PAK.004.005.002"
DISPLAY["ur"]["in"] = {LAHORE: {"3": {**PROVISIONAL, "reach": 0.95}}}
SPECIAL = 0.5  # what "Outside Pakistan" and the other special values need. A text without a name leaves only them to choose from
RULE = 6  # raise when the code below changes where an Article is shown


def within(units, area, outer):
    """Whether an area is another one or lies in it. Only the parents say so: an id tells where its area was when it got it."""
    while area != outer and area in units:
        area = units[area]["parent"]
    return area == outer


def languages(which, display=DISPLAY):
    """The news languages in which every Article gets a place ("all"), or only those whose text names one ("surest")."""
    settled = {lang: any(level["which"] == "all" for level in rule["levels"].values()) for lang, rule in display.items() if rule["levels"]}
    return [lang for lang, every in settled.items() if every == (which == "all")]


def allowed(units, display=DISPLAY, hidden=(), made=None, looser_off=()):
    """{language: {area: its level's setting}} for the areas that may be shown. hidden: [language or "all", level, area or
    None], what was switched off by hand, with the smaller levels. made: {language: [run, evidence.version()]}, what its results
    are made with. looser_off: [language or "all", "area" or "country"], the looser answers that were switched off by hand. An
    area is only shown inside one that is, and never where the areas file says not to count it."""
    parts = {}
    for unit in units.values():
        parts[unit["parent"]] = parts.get(unit["parent"], 0) + 1
    out = {}
    for lang, rule in display.items():
        shows = out[lang] = {}
        for area, unit in sorted(units.items(), key=lambda u: u[1]["level"]):
            level, parent = unit["level"], unit["parent"]
            state = rule["levels"].get(str(level))
            for outer in sorted(rule.get("in", {}), key=lambda a: units[a]["level"]):  # the smallest area has the last word
                if within(units, area, outer):
                    state = rule["in"][outer].get(str(level), state)
            off = any(of in (lang, "all") and level >= lowest and (not outer or within(units, area, outer)) for of, lowest, outer in hidden)
            repeats = level == TEHSIL and parts[parent] == 1  # it is its whole district
            checked = state and state.get("for") in (None, (made or {}).get(lang))
            if checked and unit.get("counted", True) and not off and not repeats and (not parent or parent in shows):
                shows[area] = state
                if off := {what for of, what in looser_off if of in (lang, "all")} & {*state.get("looser", ())}:
                    shows[area] = {**state, "looser": [what for what in state["looser"] if what not in off]}
    return out


def shown_area(units, options, shows, source=None, named=None, held=None, reach=None):
    """Start at the most likely option and move up to the first area that may be shown and that the options are sure of.

    options: [(id, probability)]. shows: allowed() for the Article's language. named: the smallest area that the text names
    beyond doubt as its Main place. held: whether what it reports keeps it out of tehsils.
    reach: the probability of each of models.REACH, or None.
    An Article too unsure even for its province is Unplaced, and so is one with a special value that less than SPECIAL speaks
    for. In a language that shows the surest Articles only, both are None instead: listed, not counted. Only news that its
    text shows to be from abroad is left out there too, and a looser answer is shown where the language's setting has it.
    """
    best, likely = max(options, key=lambda o: o[1])
    settled = any(rule["which"] == "all" for rule in shows.values())
    if best in SPECIAL_LABEL:
        if settled and likely < SPECIAL:
            return "UNPLACED"
        country = best == "PAKISTAN_WIDE" and any("country" in rule.get("looser", ()) for rule in shows.values())
        return best if settled or shows and best == named == "OUTSIDE_PAKISTAN" or country else None
    if best in KASHMIR_UNITS:
        return "INDIAN_ADMINISTERED_KASHMIR" if settled else None
    area = best
    while area:
        rule = shows.get(area)
        inside = round(sum(p for i, p in options if within(units, i, area)), 5)  # 0.7 + 0.1 must reach 0.8
        looser = rule and "area" in rule.get("looser", ())
        if (rule and units[area]["level"] < TEHSIL and inside >= (LOOSER if looser else rule["cutoff"])
                and (rule["which"] == "all" or looser or named and within(units, named, area))):
            return wider(units, area, rule, reach) or tehsil(units, options, area, shows, source, named, held) or area
        area = units[area]["parent"]
    return "UNPLACED" if settled else None


def wider(units, district, rule, reach):
    """The province, if the text is sure enough to be about more than this district and not sooner about the whole country."""
    if "reach" not in rule or not reach or round(reach["province"] + reach["country"], 5) < rule["reach"] or reach["country"] > reach["province"]:
        return None
    province = district
    while units[province]["parent"]:
        province = units[province]["parent"]
    districts = [area for area, unit in units.items() if unit["level"] == TEHSIL - 1 and within(units, area, province)]
    return province if len(districts) > 1 else None  # Islamabad: the text speaks of a province that wasn't chosen


def tehsil(units, options, district, shows, source, named, held):
    """The tehsil that an Article of this district may be shown at, or None. So a tehsil only ever divides its district's
    count. Without evidence (named and held not worked out) there is none."""
    likely = {i: p for i, p in options if i in units and units[i]["level"] == TEHSIL and units[i]["parent"] == district}
    if held is not False:
        return None
    for area in sorted(likely, key=lambda i: (i != named, -likely[i]))[:2]:  # what the text proves, then what the model finds likeliest
        rule = shows.get(area)
        if rule and source not in rule.get("not_from", ()) and (rule["which"] == "all" or named == area) and likely[area] >= rule["cutoff"]:
            return area


# The Articles that a tehsil is the result of, and are shown at another place than they should be. "Compared" is with any rule: a
# new one would otherwise send them all to their districts until their turn came. The part in brackets is planned for one tehsil at
# a time, so it finds the few Articles by index; planned as a whole, it would read all of them, after every claim.
UNSETTLED = f"""
select found.* from areas s cross join lateral (
  select a.id, w.place from extractions e join articles a on a.id = e.article_id
  cross join lateral (select case when a.held is false and a.compared is not null and a.compared <> 'unreadable'
      and not exists (select 1 from articles c where c.copy_group = a.copy_group and c.held is not false)
    then s.id else s.parent end as place) w
  where e.shown_id = s.id and a.shown_id is distinct from w.place for update of a skip locked) found
where s.level = {TEHSIL}"""


def settle(conn):
    """Which Articles are marked, once the other reports of a case have a say (cases.py), and where an Article is shown, once its
    copies have one. shown_area() goes by the Article alone, and a copy can leave out the word that told. So one stands at its
    tehsil only while it was compared with other Sources' news and every Article of its copy group was checked and isn't held;
    otherwise at the district.

    It looks at every Article whose own result is a tehsil, whatever happened before, and writes only what is wrong. Each
    step that changes a result, a mark, a text or a pair ends with it, in the same transaction, so no reader sees what is in
    between and a crash leaves nothing half done. It waits for no other worker: a row that one holds, or a change it hasn't
    stored yet, is seen to by the next comparison, within a minute."""
    conn.execute("set local jit = off")  # the planner expects far more Articles, and compiling for them takes 25 times as long as the work
    cases.settle(conn)
    if wrong := conn.execute(UNSETTLED).fetchall():
        conn.execute("update articles a set shown_id = n.place from unnest(%s::bigint[], %s::text[]) as n (id, place) where a.id = n.id",
                     tuple(map(list, zip(*wrong))))
