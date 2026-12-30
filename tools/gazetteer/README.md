# Place list builder

`build.py` makes the place list ("gazetteer") that the worker matches names against. `check.py` tests a built list with the worker's own resolver. Both use the worker's folding code (`worker/naaas/textnorm.py`), so a name is folded the same way when the list is built and when an Article is read.

- `aliases.json`: names set by hand, which win over every source, each with its reason. Also the lists that say how a name must stand to count:
  - `needs_a_cue`: directly beside a word for its level ("Yasin valley"), or near another place that fits. Those in `counts_in_a_list` also before or after a place of their province in a list.
  - `in_small_letters`: English names that count in small letters too. `not_beside_a_letter`: abbreviations that may be part of a longer one.
  - `also`: other places of the same name, which win when the text or its dateline names their district.
  - `accepted_conflicts`: names set by hand that hide another place of that name, or contradict `place_repairs.tsv`, each with its reason. The build stops at any other.
- `place_repairs.tsv`: single towns and villages that a source puts in the wrong district, with the right area, or `-` to leave the place out.
- `foreign_rules.json`: rules for places outside Pakistan and for Indian-administered Kashmir.

## Inputs

None of these are in the repository. The build records the sha256 of each in the list's `inputs`.

| Option | File | What it is | Licence | sha256 |
|---|---|---|---|---|
| `--hdx-zip` | `corrected.geojson.zip` | made by `tools/correct_areas.py` from [HDX COD-AB Pakistan](https://data.humdata.org/dataset/a64d1ff2-7158-48c7-887d-6af69ce21906), valid 2024-09-11, in the file of 2026-12-18: areas and polygons | CC BY-IGO 3.0 | HDX's own: `ae98370d142a166647e786f9c6011ce8ccabe210d8746cb0d23c2dfb1fc8d5ec` |
| `--wikidata` | `pk_admin_wikidata.v2.json` | Wikidata provinces, divisions, districts and tehsils, fetched 2026-12-15 | CC0 | `2a3e4efe94dab2d158ec94029907119f495570480db6622267c76095db656043` |
| `--places-wikidata` | `pk_places_wikidata.v3.json` | Wikidata cities, towns and villages in Pakistan, fetched 2026-12-15 | CC0 | `c6e248a18b4298563007b2f35511de1828e497d9c6fc2c7b3335786228c45df4` |
| `--countries-wikidata` | `countries_wikidata.v4.json` | Wikidata countries, fetched 2026-12-15 | CC0 | `e51ec2f045a11e8f50a86d3adeee66329e99998c8110d0a36643b82494194ec9` |
| `--geonames-pk` | `PK.zip` | [GeoNames](https://download.geonames.org/export/dump/) places in Pakistan, 2026-12-14 | CC BY 4.0 | `b78054bda96af24fae06d0a06202d0fac66098a96de50a31cf46565267bbb26f` |
| `--geonames-cities` | `cities15000.zip` | GeoNames cities of the world, 2026-12-14 | CC BY 4.0 | `aab88c3c2783548dc9513f79beb4a926937abad0f355615441b0d6331aa738e5` |
| `--geonames-altv2` | `alternateNamesV2.zip` | GeoNames alternate names; only the Urdu ones are used | CC BY 4.0 | `d00885fafff094353dc7169b936844e925dd4086d02dac362669dbcfcd34892f` |
| `--words` | `web2` | Webster's Second word list, as shipped with macOS and BSD in `/usr/share/dict`; marks names that are English words | public domain | `be41ad97963bf8dabedd5871d5d691596175269d540956b0f9965a885c2bbab9` |
| `--urdu-bare-flags` | `urdu_bare_flags.json` | this project's own: one-word Urdu names that collected news used mostly as a place | – | `a88a08bb54a5b1a0e1dc278d531b75ccfc3f0c610b131c5935ba7693d5ecd04c` |
| `--tehsil-names` | `sure-names.csv` | this project's own table of names of tehsils and towns ([below](#names-that-can-prove-a-tehsil)); they only fill gaps | mixed, see below | `30479fa3cc7f7aac9f125ca123bc410766bd66d8329e0307e93264939c43a211` |
| `--old-gazetteer` | `gazetteer.v2.json` | this project's own second list; its names keep their ambiguity flag | – | `00c81568b51d03e4fa9a378d299fa533b32c6d73ff43a9de5bf3f9b16e7d4c4b` |

HDX, GeoNames and Wikidata change all the time, so a new download won't match these. Keep the pinned files. Each Wikidata file holds the queries that made it.

## Build and check

Python 3.13 with shapely 2.2.0; about 30 seconds. With the inputs in `$IN`:

```sh
python -I tools/correct_areas.py $IN/pak_admin_boundaries.geojson.zip $IN/corrected.geojson.zip
python -I tools/gazetteer/build.py \
  --hdx-zip $IN/corrected.geojson.zip --wikidata $IN/pk_admin_wikidata.v2.json \
  --places-wikidata $IN/pk_places_wikidata.v3.json --countries-wikidata $IN/countries_wikidata.v4.json \
  --geonames-pk $IN/PK.zip --geonames-cities $IN/cities15000.zip --geonames-altv2 $IN/alternateNamesV2.zip \
  --words $IN/web2 --urdu-bare-flags $IN/urdu_bare_flags.json --old-gazetteer $IN/gazetteer.v2.json \
  --aliases tools/gazetteer/aliases.json --foreign-rules tools/gazetteer/foreign_rules.json \
  --place-repairs tools/gazetteer/place_repairs.tsv --tehsil-names data/borders/sure-names.csv --out gazetteer.json
python -I tools/gazetteer/check.py gazetteer.json data/gazetteer/resolver_config.v3.json data/gazetteer/gazetteer.v7.json
```

HDX's file is first corrected by our own table, `tools/area_changes.tsv`: three tehsils in another district, two drawn in halves. `moved-places.v8.csv` lists every place that changed its district by that, with the reason and its source.

Version 8 of the list has sha256 `3d8681e43c8631766b1aec326a51d07a19ca706951afe9c607a9f9e13c353c75`. A rebuild has the same areas, names and candidates in the same order; its own sha256 differs, because the file also records the build time. Version 7 was `189705516332b3345c9af36e32bdb1ad3cb6c6aad824e830e9b11e42d4dc2aca`, version 6 `cdd845daacc4696e60062204a7ba4e536de6a95d95a1926a27ea75c696084960`, and version 5 `26879e2a9f9df82c73ed3deb3c3b0ede853ed18f3b49b9907db2ec090013edc5`, built before the last two options existed.

The resolver's words (`resolver_config.v3.json`: cues, words of organisations and roads) are set by hand and aren't in the repository either. Version 7 of the list needs version 2 of them. Version 3 has four more cues, the words for a taluka and a subdivision.

## Names for Sindhi and Pashto

No model places these two languages, so the worker matches names alone. `build_names.py` makes their files, one per language, with the worker's own folding (`worker/naaas/names.py`). In force are version 3 for Sindhi and version 2 for Pashto (`run.FILES`).

```sh
python tools/gazetteer/build_names.py --lang sd --areas data/boundaries/areas.v5.json \
  --open-names $IN/names-other-languages.csv --own tools/gazetteer/names.sd.tsv --out data/gazetteer/names.sd.v3.json
```

- `--open-names`: names of provinces, divisions and districts from Wikidata, Wikipedia titles and CLDR, sha256 `998bf360c29515868c94f1a00017fe6b80b072b222ab885970bd3a5406b7a168`. Not in the repository. Rows under ODbL are skipped.
- `--own`: `names.sd.tsv` and `names.ps.tsv`, set by hand from how papers write the names. They win over the open lists, and only they have tehsils and towns, each in one district.

Each line is an area, how its names count, and the names, separated by tabs:

| Use | The name counts |
|---|---|
| `sure` | alone |
| `cue` | beside its level ("district", "city"), or when the opening also names its province, division or district, or a place inside it |
| `town` | as with `cue`, and also when it is all that a dateline names: a small town whose name is also a word or a person |
| `level` | beside its level, or when the opening also names a place inside it |
| `-` | never: a person, a word, or a longer name that hides another. With the area `OUT` it is a place abroad |

Three more lines have the area `-` and hold words instead of places. By them the worker recognises news that is only about events abroad: `abroad` (other countries, their people and leaders), `home` (what has to do with Pakistan) and `general` (research, gadgets). `~` at the end stands for any ending. A file without them, such as the Pashto one, leaves no news out.

The same input gives the same file, byte for byte.

## Names that can prove a tehsil

`build_tehsil_names.py` makes `tehsil-names.v5.json`: which tehsil each name of a tehsil or town can prove, and what the text must name beside it. The top of the script explains the fields.

```sh
python tools/gazetteer/build_tehsil_names.py --take-from $STUDY/borders --tables data/borders \
  --place-list data/gazetteer/gazetteer.v8.json --out data/gazetteer/tehsil-names.v5.json
```

- `--take-from`: the tables of our study of borders and names, not in the repository. The script copies the columns it uses to `--tables`. Leave it out to build from the copies, whose sha256 are in `docs/data-manifest.sha256`.
- `sure-names.csv` has the names, `never-alone.csv` those that prove nothing, `cleared-names.csv` the tehsils that became districts, `tehsils.csv` the tehsils themselves.
- `confirmed-names.csv` says for every name which source has it besides our place list: `census`, `wikidata`, `yearbook` (the Statistical Year Book 2025 of Azad Kashmir), `look` (a spelling matched by eye to the tehsil's own name) or `none`. A name with `none` is marked `unconfirmed`. It proves no tehsil, but it still speaks against others. The table comes from a later check, so `--take-from` doesn't copy it: put it into `--tables` first. The script stops if a name has no row there.
- The tables are older than the corrections of the areas, so the script counts the names of a tehsil's second half for the whole.
- What the tables leave open is set by hand in the script, with the reason.
- The names come from HDX, Wikidata (CC0), GeoNames (CC BY 4.0), the census of 2023 and the news. None comes from OpenStreetMap, but it helped to choose between spellings of about 100 Urdu names. It is credited for that.

The same input gives the same file, byte for byte.
