# API

Read-only JSON over HTTP. The web app calls it under `/api`. Terms follow [GLOSSARY.md](../GLOSSARY.md).

## What is counted

- **Source-report:** one Source, one shown Admin area, one Event type, one Publication date (Pakistan time), however many Articles.
- Each Article is counted once, at the **lowest Admin area shown** for it. Totals for a larger area are the plain sum of what lies inside it, so the parts plus "Not specified" always equal the whole.
- **Not specified:** the part of an area's count placed at that area but in none of its parts.
- Four special values are not Admin areas and never add to one: `PAKISTAN_WIDE`, `OUTSIDE_PAKISTAN`, `INDIAN_ADMINISTERED_KASHMIR`, `UNPLACED`.

## Filters

The same query parameters work on `/api/counts`, `/api/change` and `/api/articles`:

| Parameter | Meaning |
|---|---|
| `from`, `to` | Publication dates, `YYYY-MM-DD`, both inclusive, Pakistan time. Default: all processed days |
| `event` | Event type id, repeatable: only Articles of these types. `NO_EVENT` stands for the Articles that report none and those that are only listed, so every Article is under exactly one. `none` alone gives no Article |
| `not_event` | Event type id or `NO_EVENT`, repeatable: all Articles but these |
| `source` | Source key, repeatable: only these Sources. `none` alone gives no Article |
| `not_source` | Source key, repeatable: all Sources but these |
| `lang` | A news language, from `languages` in `/api/meta`: Articles written in it, and Articles whose headline we have translated into it |
| `within` | An Admin area, repeatable: Articles counted in any of them or inside them. The web app sends the areas in view on the map |
| `mentioned` | An Admin area: Articles that name it, or a place in it, but are counted somewhere else |
| `area` | An Admin area id or a special value. Includes everything inside the area |
| `events_only` | `true` is the same as `not_event=NO_EVENT`. Default `false` |
| `q` | Words in the headline as the publisher wrote it: at most 100 characters and 6 words, with two letters or digits at least. All must be there, each as the beginning of a word (a single letter or digit as the whole word). Two words are also found written as one. Case, accents and the ways keyboards write an Urdu letter make no difference, nor does the hyphen in M-2. A list of words keeps out Articles about sensitive subjects, and misses some. Reports on one named case, such as "the X Y murder case", are kept out together. English, Urdu, Sindhi and Pashto have such a list, so nothing in other languages is found, nor an Article that wasn't checked yet or wasn't compared with the others, nor one while a copy of it in another Source, or another version of it in its own, is kept out or unchecked. The copy needn't be in `also` or `earlier` |
| `subject` | A Subject id from `/api/meta`, one only: headlines with the words that this Subject has in the language they are written in. It leaves out the same Articles as `q`, and with `q` both must hold |
| `exclude_outside_pakistan` | `true` leaves Outside Pakistan out of totals and lists. Default `false`. No effect when `area` is given |

The web app sends `exclude_outside_pakistan=true` whenever no area is chosen, so foreign news is not in the default view. The page address doesn't carry it.

`area`, `within` and `mentioned` take a tehsil that is listed in `/api/meta`. `mentioned` with a tehsil leaves out the Articles that are kept at the district because of what they or their copies in other Sources report, and those not checked for that yet.

The page address uses the same names, with these differences the API never sees:

- `ui` is the portal's language: `en`, `ur`, `sd` (Sindhi), `ps` (Pashto), `pnb` (Punjabi in the Shahmukhi script) or `bal` (Balochi).
- `lang` may also be `all`. The app then sends no `lang`. Without `lang`, the app asks for the portal's own language, or for all languages when `q` is in letters that this language's headlines aren't in, or when `subject` can't be found in them. With a `source` in another language it asks for that language, or for all languages when several are named.
- `subject` takes the place of `q` when an address has both.
- `days` is `2`, `7` or `all`, for a range that moves on with the news. The app sends `from`, counted back from `last_day` in `/api/meta` (or from today, should an Article be dated later), and no `to`, so that a page left open past midnight still hears of new Articles. Without `days`, `from` and `to` the range is 7 days, on every page. `from` or `to` takes the place of `days`.
- `level=district`, on place pages only, shows every district in the table of places. No request changes with it.

An unknown value, or a `from` after `to`, returns 422 with `{"detail": "..."}`.

## Endpoints

### `GET /api/meta`

```json
{
  "first_day": "2026-12-15", "last_day": "2026-12-28",
  "boundary_version": {"name": "HDX COD-AB Pakistan", "valid_on": "2024-09-11", "licence": "CC BY-IGO 3.0", "corrected": "2026-12-29"},
  "languages": [{"id": "en", "placed": true, "surest": false, "looser": [], "tested": true, "searched": true, "translated": null},
                {"id": "sd", "placed": true, "surest": true, "looser": ["area"], "tested": false, "searched": true, "translated": null},
                {"id": "pnb", "placed": true, "surest": false, "looser": [], "tested": false, "searched": false, "translated": {"from": "2026-12-22", "to": "2026-12-28", "articles": 2100}}],
  "event_types": [{"id": "terrorism", "name": "Terrorism and militancy"}],
  "specials": [{"id": "PAKISTAN_WIDE", "name": "Pakistan-wide"}],
  "subjects": [{"id": "roads", "languages": ["en", "ur"]}],
  "sources": [{"id": "geo", "name": "Geo News", "lang": "en", "first_day": "2026-12-15",
               "last_collected_at": "2026-12-28T15:00:00Z", "state": "ok", "note": null,
               "missing": [{"from": "2026-12-20", "to": "2026-12-27"}]}],
  "articles": {"processed": 9000, "waiting": 120, "failed": 0},
  "gaps": [{"from": "2026-12-19", "to": "2026-12-28"}],
  "areas": [{"id": "PAK.004", "level": 1, "name": "Punjab", "names": {"ur": "پنجاب", "sd": "پنجاب"}, "parent": null},
            {"id": "PAK.004.007.004.005", "level": 4, "name": "Taxila", "names": {"ur": "ٹیکسلا"}, "parent": "PAK.004.007.004",
             "shown": {"en": ["surest", false], "ur": ["surest", false]}}],
  "retired": {},
  "not_shown": {"PAK.004.007.004.004": "PAK.004.007.004", "PAK.004.007.002.004": "PAK.004.007.002"},
  "pending": [{"id": "PENDING:TALAGANG", "name": "Talagang", "level": 3, "names": {"ur": "تلہ گنگ"}, "also": ["Tala Gang"], "leads_to": "PAK.004.007.002.004",
               "named_on": "2026-04-15", "source": "https://ecp.gov.pk/…"}]
}
```

- `level`: 1 province or territory, 2 division, 3 district, 4 tehsil. A tehsil is listed only while at least one news language shows it, so there may be none at all, and `level` 4 says whether readers have tehsils.
- `areas[].shown`, of tehsils only: for each news language that shows the tehsil, which of its Articles count there (`all`, or the `surest` only) and whether that placing passed a test. In a language that isn't named, news of the tehsil is counted in its district. Tehsils can go off again; an area that isn't listed any more answers 422, and the web app then loads `areas` again.
- `areas[].parent`: the area around it. This is the only thing that says where an area lies: an id is kept when an area moves, so its digits may name another district.
- `retired`: areas that the map no longer has, each with the one that it leads to, for old links. `not_shown`: tehsils that no news language shows, each with its district. The API answers 422 for the ids of both.
- `pending`: official areas that the map doesn't draw yet. They have no counts and answer 422 as well. `leads_to` is the area whose page tells of one: the tehsil that it is, or the smallest area that holds it all; that tehsil may be in `not_shown`, which then leads on to its district. `also`: other names to find it by. `named_on` and `source`: an official text that names it.
- `boundary_version.corrected`: the day of our last correction of the areas.
- `areas[].names`: the area's name in the other portal languages, by language id. A language without a name is left out; the Urdu name, or else `name`, can stand in for it.
- `languages`: those with a Source, and those we have translated headlines into.
  - `placed` is false when nothing places the language. Its Articles are listed, but they are on no map and in no count.
  - `surest` is true when only the Articles whose text names their place beyond doubt have one. The others are listed with `place` and `event` null, and are in no count. An Article recognised as only about events abroad counts as Outside Pakistan, as in the other languages.
  - `looser` lists what a second, looser rule adds to them, for Articles that report an event and whose text doesn't name their place beyond doubt: `area` for a province, division or district, `country` for Pakistan as a whole. Empty where nothing is added. It is right less often. The Articles themselves don't say which rule placed them.
  - `tested` is true when the placing of its Articles in districts passed a test against an independent record of events. About names those languages, and those it isn't true for.
  - `searched` is true when `q` looks in its headlines. It is false for a language without a list of words for sensitive subjects, since its Articles can't be checked for them.
  - `translated` is null, or says which days' headlines a model has translated into the language, and how many. This is for languages in which we found no news site that we may collect. Those Articles keep their own Source, link, language, place and Event type, so they are counted as usual and `placed` is true.
- `subjects`: the ready-made searches, in the order in which the page offers them, and the news languages that each is offered in: those with about five headlines a week for every Subject. A Subject also finds Sindhi and Pashto headlines, too few to be shown alone, and nothing in a language that isn't `searched`. The page has the names, and passes over an id it has none for.
- `sources[].first_day`: the day from which we hold the Source properly. It is the first day we followed it, or an earlier one if its lists or its archive still gave us the days from there on. Three poor days in a row end it. Null until we have followed it for a whole day.
- `state`: `ok`, `quiet` (reached, but nothing new for 24 hours), `limited` (it asked us to slow down), `unreachable`, `blocked` (it refuses automated requests, so nothing is fetched), `paused` (our disk is nearly full, so we fetch no Articles for now) or `stopped` (our collector is off). `note` says it in a sentence.
- `missing`: runs of days on which we hold few or none of the Source's Articles, for a cause we know: our collector was off, the Source refused us, or its list stopped updating. A day leaves this list once its Articles arrive. Counts on those days are too low.
- `gaps`: runs of days on which the collector was off for 3 hours or more. Counts on those days are incomplete.
- `articles`: `waiting` includes Articles whose result came from older models or code, and those of a `surest` language, which are listed meanwhile; `failed` could not be processed.
- `event_types` keeps the glossary's order.

### `GET /api/counts`

Takes all filters. `area` sets which area's parts are returned; without it, the parts are the provinces and territories.

```json
{
  "area": null,
  "total": {"reports": 500, "articles": 900, "no_event": 310},
  "parts": [{"id": "PAK.004", "reports": 200, "articles": 380, "not_specified": 40,
             "by_event": [{"id": "crime", "reports": 90}, {"id": "health", "reports": 110}]}],
  "not_specified": {"reports": 0, "articles": 0},
  "specials": [{"id": "PAKISTAN_WIDE", "reports": 60, "articles": 110}],
  "left_out": [{"id": "OUTSIDE_PAKISTAN", "reports": 70, "articles": 240}],
  "not_placed": 35,
  "areas": [{"id": "PAK.004.005.002", "reports": 80, "articles": 120, "not_specified": 0, "by_event": []}],
  "by_event": [{"id": "crime", "reports": 90, "articles": 150}],
  "by_source": [{"id": "geo", "reports": 70, "articles": 90}]
}
```

- `not_placed` is how many Articles pass the filters but are in no count, because they are only listed: their language isn't placed, or only its surest Articles are and this isn't one, or has no result yet. It is 0 when `area`, `within` or `mentioned` is set, or when Articles that report no event are left out. With `q` or `subject` it has only what those find, so nothing in a language that isn't `searched`.
- `total` = sum of `parts` + `not_specified` + `specials`. `specials` is empty when `area` is set.
- Every count has `reports`, `articles` and `no_event`, though the example shows the last only in `total`. `no_event` is how many of the `articles` report no event, such as opinion or a preview. They are listed and never counted as Source-reports.
- With `exclude_outside_pakistan=true` and no `area`, Outside Pakistan is in none of `total`, `specials`, `by_event` and `by_source`, so the line above still holds. `left_out` gives its count under the same filters, the same as `area=OUTSIDE_PAKISTAN` would; otherwise `left_out` is empty.
- `parts` lists every child area, including those with 0. A part's `not_specified` is the share of its own reports placed no lower than itself. For a district with tehsils it is what is counted in the district only. For one without it is 0, though that district asked for by itself has no `parts`, and there the answer's `not_specified` equals its `total`. Its `by_event` has its Source-reports by Event type, in the glossary's order and without zeros; they add up to its `reports`.
- A district's `parts` are its tehsils that are listed in `/api/meta`.
- `areas` has every Admin area with Articles, at every level, in the shape of `parts`, so the map can change level without asking again. At any level, the areas drawn, the `not_specified` of all levels above and `specials` add up to `total`. With `area` set it has only the areas inside that one, at every level, and a district's figure is the same as without.

### `GET /api/timeline`

Takes all filters. The counts of each day, in order:

```json
{"days": [{"day": "2026-12-27", "reports": 400, "articles": 766, "no_event": 0}]}
```

- Every day from the first to the last we have results for is there, or from `from` to `to` where they are narrower. A day with nothing has zeros.
- The days add up to the `total` of `/api/counts` under the same filters.
- For markers and shading, use `/api/meta`: `sources[].first_day` is where a Source joins, and `sources[].missing` and `gaps` are the days whose counts are too low.

### `GET /api/change`

The chosen days beside as many right before them, for place pages. Takes all filters.

```json
{"change": {"now": {"from": "2026-12-23", "to": "2026-12-29"}, "before": {"from": "2026-12-16", "to": "2026-12-22"}, "sources": 59,
            "by_event": [{"id": "accident", "now": 41, "before": 26}],
            "areas": [{"id": "PAK.004", "now": 200, "before": 180}]},
 "reason": null}
```

- `from` is needed, and `to` defaults to the last day with a result. The chosen days end yesterday at the latest, since today isn't over, and are as many as from `from` to `to`: from six days ago with no `to`, they are the seven days up to yesterday.
- Only Source-reports of Sources that were collected on every day of both periods are counted: a `first_day` on or before the first day, and no day of them in `missing`. `sources` is how many of these pass `lang`, `source` and `not_source`.
- `by_event` has the Event types with a Source-report in either period, and `areas` every Admin area with one, at every level, counting everything inside it, as in `/api/counts`.
- `change` is null where there is nothing to compare, and `reason` says why: `all_days` (no `from`), `translated` (`lang` is one of translated headlines), `no_news` (none from `from` to `to`), `too_long` (more than 31 days), `before_the_site` (the days before aren't all on it), `too_few_sources` (fewer than 20 Sources were held on every day of both, whatever the filters), `no_source_chosen` (the filters leave none of them) or `waiting` (more than 5% of the Articles of one period, from the Sources compared, wait for a result).

### `GET /api/standout`

The places where many more Sources than usual report one Event type, over two days. It counts the Sources that report, not how grave a thing is. It takes none of the filters above, and all of its own parameters are optional:

| Parameter | Meaning |
|---|---|
| `to` | The second of the two days. Default, and at most: the last day with a result, never later than today in Pakistan |
| `area` | An Admin area: only its own rows and those of the areas inside it. A special value returns 422 |
| `ui` | The portal's language, for the choice of headlines. Default `en` |

```json
{"from": "2026-12-27", "to": "2026-12-28", "sources": 72, "windows": 5, "too_few_days": false, "unread": false,
 "rows": [{"area": "PAK.003.005.003", "event": "accident", "sources": 17, "articles": 17, "usual": 0.49,
           "headline": {"id": 1, "title": "...", "lang": "en", "url": "https://...", "source": "geo",
                        "published_at": "2026-12-28T09:10:00Z", "time_known": true, "day": "2026-12-28"},
           "inside": []}]}
```

- `from` is the day before `to`, or `to` itself on the first day of the site.
- The 14 days before are seven windows of two days. A window counts when all of it is in the days on the site, at most 5% of its Articles wait for a result, and it has Articles from at least half as many Sources as the two days shown. `windows` says how many count. With fewer than three, `too_few_days` is true and there are no rows.
- `unread` is true when more than 5% of the Articles of the two days shown wait for a result. The rows then stay as they are, but some may be missing, so no rows doesn't mean that nothing stands out.
- `usual` is the mean share of the Sources that reported it in those windows, times `sources`, the Sources we have now. So a new Source alone changes nothing.
- A row has at least 4 more Sources than `usual`, and at least twice as many. The largest difference comes first.
- An area counts everything inside it, so `sources` and `articles` are those of `/api/counts` with the row's `area` and `event` for the two days. News of a tehsil counts for its district, and Islamabad is one area (`PAK.002`).
- A larger area has a row only when the reports that no row inside it has counted stand out as well, by the same two limits. So a row in a district alone gives none to its division and province.
- When both a larger and a smaller area have a row for one Event type, `rows` has only that of the largest one. The others are in its `inside`, the most Sources first, in the same shape but without an `inside` of their own.
- `inside` also has the row of an area beside it, for one event in two places: when at least half of the Articles of each of the two rows also name the other's area. The row with more Sources is then the one in `rows`. An area that is under another one this way takes none itself.
- In `inside`, `headline` is null when it only says again what one above it says: in the same language, with at least half of the shorter one's words. Words that very many headlines have, such as "killed", don't count.
- Crime and Other never have a row, nor do the four special values. A row also goes when at least half of its Articles are about a sensitive subject, weren't checked for one yet, or have such a copy in another Source or such a version in their own. Then no larger area has a row by these reports either.
- `headline` is never from such an Article, nor from one with such a copy in another Source or such a version in its own. In a larger area's row it comes from the reports that no row inside it has counted. It is in the language `ui` if there is one, else in Urdu, else in English. Of those, it is the one whose Entry has the most Sources, then the newest. Several versions from one Source count as one.

### `GET /api/new`

What is new in the places that a reader keeps, for "Your places" on Pakistan's page. It takes none of the filters above:

| Parameter | Meaning |
|---|---|
| `place` | An Admin area of any level; repeat it for more, up to 8. Without one, with a ninth or with an unknown one: 422. Each counts everything inside it |
| `since` | A `mark` from this answer or from `/api/articles`. The answer has what `/api/articles` would list with it as `new_since`. Without it: everything of the last two days |
| `lang` | As above. Default: all languages |
| `ui` | The portal's language, for the choice of headlines. Default `en` |

```json
{"mark": "...", "since_known": true, "from": "2026-12-27", "to": "2026-12-29",
 "places": [{"area": "PAK.003.005.008",
             "events": [{"event": "accident", "sources": 8, "articles": 9, "last_at": "2026-12-29T03:10:00Z", "time_known": true,
                         "headline": {"id": 1, "title": "...", "lang": "en", "url": "https://...", "source": "geo",
                                      "published_at": "2026-12-29T03:10:00Z", "time_known": true, "day": "2026-12-29"}}]}]}
```

- `places` come in the order asked, each once. `events` has up to three Event types, by their Sources, then by their latest Article. Other comes last. A place without news has none.
- `from` and `to` are the first and last day covered: from the day before the mark's, as with `new_since`, to the last day with a result. An older mark still gets 14 days at most.
- `since_known` is false without `since`, and when the mark is from a database that has been built again. Then the answer is the one without `since`.
- `headline` is chosen as under `/api/standout`, from the Articles counted here. It is null for Crime, when a place above in the answer has the same headline, and when every Article is about a sensitive subject, wasn't checked for one yet, or has such a copy in another Source or such a version in its own. It is always the publisher's own, never a translated one.
- `mark` is for the next question, whatever places it asks for.

### `GET /api/articles`

Takes all filters plus `limit` (default 50, at most 200), `cursor` and `new_since`. Newest first, one item per Entry.

```json
{
  "total": 380,
  "entries": 341,
  "items": [{"id": 1, "title": "...", "lang": "en", "url": "https://...", "source": "geo",
             "published_at": "2026-12-28T09:10:00Z", "time_known": true, "day": "2026-12-28", "event": "crime",
             "place": {"id": "PAK.004.005.002", "name": "Lahore", "names": {"ur": "لاہور"}},
             "translated": null,
             "earlier": [], "also": []}],
  "next": "opaque-or-null",
  "mark": "opaque-or-null"
}
```

- `translated` is `{"lang": "pnb", "title": "..."}` when `lang` asks for a language that the Article isn't written in: the headline as a model translated it. `title` and `lang` are always the publisher's own. A translated headline is never shown without saying that a machine made it.
- An Article in a language we don't place has `place` and `event` null. (An Article that reports no event has a `place`.)
- `total` counts Articles and `entries` counts items. `limit` counts items too.
- An item is the newest Article of its Entry that passes the filters. `also` holds the others that pass them, newest first, in the same shape without `also`, one Article for each other Source: its newest. Each keeps its own `event` and `place`, because each is counted where its own result says.
- `earlier`, on an item and on each of `also`, holds the older versions of that Source's report that pass the filters, newest first: the same shape without `also` and `earlier`, plus `changed` and `order_known`. `changed` is false when headline and text are the same as in the newest version, and when the newest is just much shorter, as a printed paper's is. `order_known` is false for two of one day of which one has no hour (then `changed` is false too): don't call it the earlier one. All of them count in `total`.
- `time_known` is false when only the day can be trusted: the Source gave no time, or one later than we fetched the Article. Show `day` instead of `published_at`.
- `mark` records what the list could hold when it was read. It is given on a first page only (no `cursor`, no `new_since`).
- `new_since=<mark>` narrows the answer to Articles that are new since then: added to the database later, or still waiting to be processed then, dated no more than a day before the newest Article that list had, and not fetched from a Source's archive (so backfill is left out). Processing an Article again never makes it new. Nor is a version of a report new when the list could have held another version of it, and of several new versions only the newest counts. `total` is the number the web app shows on its "new Articles" button, which it asks for every 2 minutes while the tab is visible. A mark remembers at most 200 waiting Articles.

### `GET /api/articles.csv`

Takes all filters. The same Articles as `/api/articles`, newest first and all of them, as a CSV file with one row per Article:

`date`, `pakistan_time`, `source`, `language`, `headline`, `translated_headline`, `link`, `event_type`, `place`, `place_id`, `province`, `division`, `district`, `tehsil`, `boundaries`

- The file's name says what is inside, such as `naaas-articles-quetta-district-2026-12-24-to-2026-12-30-en.csv`: the place, one Event type or Subject if only that is asked for, the days and the news language. `map-view` stands for `within`, `filtered` for any other filter, and for a search, whose words are never in the name.
- Source-reports are the distinct combinations of `source`, `place_id`, `event_type` and `date`, leaving out rows whose `event_type` is "No event" or empty.
- `translated_headline` is empty unless `lang` asks for a language that the Article isn't written in.
- `event_type` and `place` are empty for a language we don't place. `pakistan_time` is empty when only the day is known.
- `tehsil` is empty unless the Article is counted in one. `place_id` is then the tehsil's.
- `boundaries` is the Boundary version.
- A headline that starts like a formula gets a leading apostrophe, so a spreadsheet doesn't run it.

The API never returns Article text. It answers eight requests at a time, at most two of them for files, and the others wait for their turn. A database that isn't ready answers 503, and so does a question that would take it longer than 25 s.

## Map shapes

Static files served by the web app: `/geo/v2/provinces.geojson`, `/geo/v2/divisions.geojson`, `/geo/v2/districts.geojson`, `/geo/v2/tehsils.geojson` (properties `id`, `name`, `parent`, `point`; `id` matches `areas`), `/geo/v2/kashmir.geojson` (hatched, no counts) and `/geo/v2/lines.geojson` (`kind`: `international`, or `control` for the Line of Control, drawn dashed).

- `v2` is the second version of the areas. A new version gets a folder of its own.
- `point` is where the area's circle or name goes, inside its shape: `[longitude, latitude]`.
- `tehsils.geojson` has all 574 tehsils, whether or not they are listed in `areas`, and also `names`, as in `areas[].names`. `tools/simplify.sh` makes the shapes, and `tools/name_shapes.mjs` alone adds the points and names again after the list of areas has changed.

## Logos

`/logos/<source id>.png`, 64 by 64 pixels, from `data/logos`. A Source without one answers 404. They are the publishers' trademarks and aren't in the repository.
