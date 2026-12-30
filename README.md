<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" width="260" alt="NAaaS">
  </picture>
</p>

<h1 align="center">Pakistan's news, on one map</h1>

<p align="center">
  37,000 headlines from 39 news sites. 15,000 of them tied to a place, all of them searchable.<br>
  In English and Urdu, from the whole country down to your tehsil.
</p>

<p align="center">
  <a href="#zoom-in-on-what-matters">Features</a> ·
  <a href="#run-it-in-a-minute">Run it</a> ·
  <a href="docs/pilot.md">Hosting guide</a> ·
  <a href="CHANGELOG.md">Changelog</a> ·
  <a href="https://github.com/Danyal-Faheem/NAaaS">Full version</a> ·
  <a href="https://github.com/Danyal-Faheem/NAaaS/issues">Contact</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/headlines-37%2C000-16527d" alt="37,000 headlines">
  <img src="https://img.shields.io/badge/news_sites-39-16527d" alt="39 news sites">
  <img src="https://img.shields.io/badge/places-626-16527d" alt="626 places">
  <img src="https://img.shields.io/badge/languages-English_%C2%B7_Urdu-b8123f" alt="English and Urdu">
  <img src="https://img.shields.io/badge/packages_to_install-0-2e8b57" alt="No packages to install">
</p>

<p align="center">
  <img src="docs/images/zoom.gif" width="880" alt="Zooming from all of Pakistan through divisions and districts to the tehsils around Lahore and Faisalabad, while the list of news follows">
</p>

What happened in your district this week? With NAaaS you know at a glance.

It takes the news of 39 Pakistani sites, works out where each story happened and what kind of event it is, and brings it all together on one map. Two language models, fine-tuned by us on Pakistani news, do the reading. You do the exploring.

This is the pilot: every feature below, on the news of 1 November to 29 December 2026. The [full version](https://github.com/Danyal-Faheem/NAaaS) adds live news, four more languages and satellite pictures.

## Zoom in on what matters

Start with the whole country and keep going: 7 provinces and territories, 38 divisions, 163 districts, 418 tehsils. The bigger the circle, the more news. Its symbol tells you what that area is talking about, whether that's politics, a storm or a protest.

The list beside the map follows you. Move to Lahore, and it's Lahore's news.

## Two languages, one switch

Choose Urdu and all of NAaaS turns Urdu: the menus, the map, the names of places, the reading direction and the news itself. Urdu is set in proper Nastaliq, the way people read it in print.

<p align="center">
  <img src="docs/images/urdu.png" width="880" alt="NAaaS in Urdu, with the map, the filters and the news from right to left">
</p>

## A page for every place

All 626 places have a page of their own. See what's making news there, what kind of news it is, how it changed from day to day and which sites reported it.

<p align="center">
  <img src="docs/images/place.png" width="880" alt="The page of Punjab with what stands out, its Event types and its latest news">
</p>

## Everything it does

### Find it

- **One search box.** Type a word from a headline or the name of any place, in English or Urdu. Suggestions appear as you type.
- **Ready-made searches.** Closed roads, fog and snow, weather warnings, earthquakes, power and gas cuts, prices, schools and polio, each one click away.
- **Filters that work together.** Combine 13 Event types, 39 Sources, any range of days and both languages.

<p align="center">
  <img src="docs/images/search.png" width="880" alt="A search for fog: 47 headlines, most of them in Punjab">
</p>

### Understand it

- **What stands out.** NAaaS spots when far more news sites than usual report on a place, and puts it at the top.
- **Then and now.** Put a few days, a week or a whole month next to the period before it, for each kind of event.
- **One story, one entry.** When several sites carry the same story, you see it once, with all their names.
- **Updates included.** When a site publishes a story again, you get the newest version, with the earlier ones a click away.

### Take it with you

- **Every view is a link.** Zoom, filter, search, then press Share. Whoever opens the link sees what you see.
- **Made for phones too.** The map stays in charge on a small screen, with the news right below it.
- **Straight to the source.** Every headline opens the original story on the publisher's own site.

<p align="center">
  <img src="docs/images/phone-en.png" width="270" alt="NAaaS on a phone in English">
  &nbsp;&nbsp;
  <img src="docs/images/phone-ur.png" width="270" alt="NAaaS on a phone in Urdu">
</p>

## Ridiculously light

No database. No framework on the server. No build step. No packages to install.

NAaaS is a single Node process that keeps two months of news in memory. On a laptop, half of all answers are back within 2 milliseconds, and the whole site packs into less than 5 MB.

## Private by design

No account, no cookies, no analytics, no ads. The page loads nothing from anyone else's servers, fonts and map included. Your choice of language stays in your own browser.

## Run it in a minute

You need [Node](https://nodejs.org) 22 or newer.

```sh
git clone --branch pilot --single-branch https://github.com/Danyal-Faheem/NAaaS.git
cd NAaaS
npm start
```

Open <http://localhost:8080>. That's all.

Want it online? The [hosting guide](docs/pilot.md) has the steps for Google Antigravity, with a prompt that you can paste.

## What's inside

| File | What it does |
|---|---|
| `server.mjs`, `api.mjs` | The whole server |
| `news.json.gz` | The news: headline, link, publisher, time, place and Event type |
| `page/` | The website, ready to serve |
| `contact.txt`, `removed.txt` | Whom readers can write to, and stories to take off the site |

## Credits

The news belongs to its publishers. NAaaS shows headlines, or the opening line of a post that has none, and links to the originals. The articles themselves stay with their publishers. Should something be corrected or taken down? [Open an issue](https://github.com/Danyal-Faheem/NAaaS/issues).

Boundaries: [HDX COD-AB](https://data.humdata.org/dataset/cod-ab-pak), CC BY-IGO 3.0, simplified and corrected in a few places. They don't imply official endorsement or acceptance. Symbols: [Phosphor Icons](https://phosphoricons.com), MIT. Fonts: Noto Nastaliq Urdu and Noto Naskh Arabic, SIL Open Font License. Map: [MapLibre GL JS](https://maplibre.org), BSD 3-Clause. Interface: [React](https://react.dev), MIT. The licences are in [`page/licences`](page/licences).

<p align="center">
  <sub>Built by <a href="https://github.com/Danyal-Faheem">Danyal Faheem</a></sub>
</p>
