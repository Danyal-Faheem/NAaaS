<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" width="260" alt="NAaaS">
  </picture>
</p>

<h1 align="center">All of Pakistan's news, live on one map</h1>

<p align="center">
  73 news sites, read every 30 minutes. AI works out where each story happened, down to a single tehsil.<br>
  One portal, six languages, one laptop.
</p>

<p align="center">
  <a href="#see-the-whole-country-at-once">Features</a> ·
  <a href="#try-it-with-one-command">Try it</a> ·
  <a href="#go-live">Go live</a> ·
  <a href="#under-the-hood">Under the hood</a> ·
  <a href="CHANGELOG.md">What's new</a> ·
  <a href="https://github.com/Danyal-Faheem/NAaaS/releases">Releases</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/news_sites-73-16527d" alt="73 news sites">
  <img src="https://img.shields.io/badge/articles_collected-440%2C000%2B-16527d" alt="More than 440,000 articles collected">
  <img src="https://img.shields.io/badge/portal_languages-6-b8123f" alt="A portal in six languages">
  <img src="https://img.shields.io/badge/places-626-16527d" alt="626 places with a page of their own">
  <img src="https://img.shields.io/badge/automated_tests-2%2C500%2B-2e8b57" alt="More than 2,500 automated tests">
</p>

<p align="center">
  <img src="docs/images/satellite.png" width="880" alt="Pakistan on satellite pictures, with a circle and a symbol for the news of every province">
</p>

A storm in Gilgit, a protest in Quetta, a new road in Multan. It's all in the news somewhere, spread over dozens of sites and several languages.

NAaaS brings it together. It collects the news around the clock, works out **where** each story happened and **what kind** of event it is, and puts it on a map that anyone can read at a glance.

## See the whole country at once

Zoom in and the map keeps up: 7 provinces and territories, 38 divisions, 163 districts, 574 tehsils. The bigger the circle, the more news. Its symbol shows what an area is talking about most.

The list beside the map follows every move. Look at Murree, and you're reading Murree's news.

<p align="center">
  <img src="docs/images/zoom.gif" width="880" alt="Zooming from all of Pakistan to Punjab, Rawalpindi division and Murree, while the list of news follows">
</p>

One click swaps the plain map for satellite pictures, from the snow of the Karakoram to the Indus delta.

## Six languages, really

English, Urdu, Sindhi, Pashto, Punjabi and Balochi. Switch, and everything switches with you: menus, map, names of places, reading direction and the news itself. The news comes from publishers in English, Urdu, Sindhi and Pashto. The Punjabi and Balochi portals show machine-translated headlines, each marked as such.

<p align="center">
  <img src="docs/images/languages.png" width="880" alt="The same portal in English, Urdu, Sindhi, Pashto, Punjabi and Balochi">
</p>

## Every place has a page

626 places, from Punjab to a single tehsil, have a page of their own. See what stands out there, which kinds of events make the news, how this week compares with the last, and who reported it.

<p align="center">
  <img src="docs/images/place.png" width="880" alt="The page of Punjab: what stands out, Event types compared with the week before, and the latest news">
</p>

## Everything it does

### Stay on top of it

- **Live.** New stories every 30 minutes, day and night.
- **What stands out.** NAaaS notices when far more news sites than usual report on a place, and tells you first.
- **Your places.** Keep the places you care about and see what's new in each one since your last visit.
- **Then and now.** Put any period next to the one before it, for each kind of event.

### Cut through the noise

- **One story, one entry.** When five sites carry the same story, you see it once, with all five names.
- **Always the newest version.** Updated reports replace the old ones, with the earlier versions a click away.
- **13 kinds of events.** From politics and protest to weather, health and accidents, each with its own symbol.
- **Events only.** One tick hides opinion pieces and statements, and leaves what happened.

### Find anything

- **One search box** for places and headlines, in the language you type.
- **Ready-made searches.** Closed roads, fog and snow, weather warnings, earthquakes, power and gas cuts, prices, schools and polio.
- **Filters that work together.** Event types, Sources, days and languages, in any combination.

### Take it with you

- **Every view is a link.** Zoom, filter, search, press Share. Whoever opens it sees what you see.
- **CSV in one click.** Download the articles of any view, or a table of all districts.
- **An open API.** Everything on the screen comes from a [documented API](docs/api.md) that you can use too.
- **Made for phones.** The map stays in charge on a small screen, with the news right below it.

## Private by design

No account, no cookies, no analytics, no ads. The page loads nothing from anyone else's servers: map, fonts and satellite pictures all come from your own. What you save stays in your browser.

## Try it with one command

You need [Docker](https://docs.docker.com/get-docker/). That's the whole list.

```sh
git clone https://github.com/Danyal-Faheem/NAaaS.git
cd NAaaS
docker compose up -d
```

Open <http://localhost:8080>. The repository comes with two weeks of real news, 11,559 headlines in English and Urdu from 38 news sites, so there's something to explore from the first second.

Rather have something you can host for free? The [`pilot` branch](https://github.com/Danyal-Faheem/NAaaS/tree/pilot) is a version in a single Node process, with two months of news and no database.

## Go live

The live module is two services, the collector and the worker. The collector runs on its own. Give it a folder to write to:

```sh
mkdir -p ~/naaas-news
cp .env.example .env      # set COLLECTOR_DATA_DIR and DB_PASSWORD, on Linux also HOST_UID and HOST_GID
docker compose -f docker-compose.live.yml up -d collector
```

It reads feeds and sitemaps every 30 minutes, fetches the last 30 days in between, and extracts the text of each article. It stays below 20 GB, and pauses while the disk has less than that free. It's a polite guest: it obeys robots.txt, spaces out its requests, and leaves a site alone that turns it away.

To place that news and show it, add the models, place lists and boundary files named in [`docs/data-manifest.sha256`](docs/data-manifest.sha256) under `data/`. They aren't part of this repository. Then start everything:

```sh
docker compose -f docker-compose.live.yml up -d
```

The live portal opens at the same address as the sample, so stop the sample first with `docker compose down`, or set `WEB_PORT`. The satellite pictures and the logos of the news sites are extras: `tools/build_satellite.py` and `tools/make_logos.py` make them.

## Under the hood

```mermaid
flowchart LR
  S["73 news sites"] -->|every 30 minutes| C["Collector"]
  C --> W["Worker<br>two fine-tuned models"]
  W --> D[("PostgreSQL")]
  D --> A["API"]
  A --> M["Map and place pages"]
```

| Part | What it does | Built with |
|---|---|---|
| [`collector/`](collector) | Finds new articles, fetches them and extracts their text | Python, Trafilatura, SQLite |
| [`worker/`](worker) | Works out where a story happened, what kind of event it is, and which reports belong together | Python, ONNX Runtime |
| [`api/`](api) | Answers everything the portal asks | FastAPI, PostgreSQL |
| [`web/`](web) | The map, the lists and the place pages | React, TypeScript, MapLibre |
| [`tools/`](tools) | Makes the map's shapes, the place lists, the satellite pictures and the logos | Python |

**The AI is ours, and you can have it.** Two language models do the reading, both fine-tuned on Pakistani news. Download them from the [NAaaS collection on Hugging Face](https://huggingface.co/collections/danyalfaheem/naaas-6b351d2b9e38459c936613c6):

- **Where it happened:** [naaas-place-muril](https://huggingface.co/danyalfaheem/naaas-place-muril) picks the main place out of all the places that a story names. It learned from 14,640 articles in English and Urdu.
- **What happened:** [naaas-events-mmbert](https://huggingface.co/danyalfaheem/naaas-events-mmbert) tells 13 kinds of events apart in English, Urdu, Sindhi and Pashto. It learned from more than 53,000 articles. The portal runs earlier versions of it.

Both are small enough for an ordinary processor. The live portal runs on one laptop and calls no outside AI service.

**Tested to the bone.** More than 2,500 automated tests watch over the collector, the worker, the API and the website. Run them all with `sh tools/test.sh`.

The words that NAaaS uses, such as Source-report and Main place, are explained in the [glossary](GLOSSARY.md).

## Where it comes from

NAaaS began in 2022 as a final-year project. That version, with Kafka, Spark and a Go API, is on the [`FYP` branch](https://github.com/Danyal-Faheem/NAaaS/tree/FYP). Version 2 was built anew from the first line. The [changelog](CHANGELOG.md) has the whole story.

## Credits

The news belongs to its publishers. NAaaS shows headlines and links to the originals. Should something be corrected or taken down? [Open an issue](https://github.com/Danyal-Faheem/NAaaS/issues).

- **Boundaries:** [HDX COD-AB Pakistan](https://data.humdata.org/dataset/cod-ab-pak), CC BY-IGO 3.0, simplified and corrected in a few places. They don't imply official endorsement or acceptance.
- **Places:** [Wikidata](https://www.wikidata.org), CC0, and [GeoNames](https://www.geonames.org), CC BY 4.0.
- **Satellite pictures:** [Sentinel-2 L2A 120m Mosaic](https://registry.opendata.aws/sentinel-s2-l2a-mosaic-120/), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), contains modified Copernicus data 2019 and 2020 processed by Sentinel Hub; several dates combined and the colours changed. Coast: [Natural Earth](https://www.naturalearthdata.com), public domain.
- **Symbols and fonts:** [Phosphor Icons](https://phosphoricons.com), MIT. Noto Nastaliq Urdu and Noto Naskh Arabic, SIL Open Font License. Their licences are in [`web/public/licences`](web/public/licences).
- **Software:** [MapLibre GL JS](https://maplibre.org), BSD 3-Clause, and [React](https://react.dev), MIT.

<p align="center">
  <sub>Built by <a href="https://github.com/Danyal-Faheem">Danyal Faheem</a></sub>
</p>
