# Changelog

The versions of NAaaS, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org).

## Unreleased

- Published both models on [Hugging Face](https://huggingface.co/collections/danyalfaheem/naaas-6b351d2b9e38459c936613c6), with model cards, figures and code examples.
- Updated certifi and urllib3 in the collector, and pytest in the tests, to versions without known security problems.

## [2.0.0] - 2026-12-30

NAaaS, built anew: live news from 73 sites, on a map that goes down to the tehsil, in six languages.

### Added

**Live news**
- A collector that reads 73 news sites in English, Urdu, Sindhi and Pashto every 30 minutes and fetches older news in between.
- Politeness built in: it obeys robots.txt, spaces out its requests and leaves a site alone that turns it away.
- Stored pages packed into one compressed file per Source, with a checked second copy.

**AI that reads the news**
- A model that finds where a story happened: MuRIL, fine-tuned on 14,640 articles.
- A model that tells 13 kinds of events apart: mmBERT, whose newest version learned from more than 54,000 articles.
- A place list of Pakistan's provinces, divisions, districts, tehsils and towns, with their English and Urdu names.
- Rules that place Sindhi and Pashto news by the names in its opening.
- A story moves up to the larger area when its exact place isn't clear.

**The map**
- Provinces, divisions, districts and tehsils that change as you zoom.
- A symbol for each kind of event, in the colour of its group.
- A satellite view.
- A list of news that follows the map.

**The portal**
- Six languages: English, Urdu, Sindhi, Pashto, Punjabi and Balochi, with right-to-left layouts.
- A page for every place, with a trend, its kinds of events, its Sources and the areas inside it.
- What stands out: places that far more Sources than usual report on.
- A comparison of any period with the one before it.
- Your places: keep places and see what's new in each.
- Search in places and headlines, with eight ready-made searches in English and Urdu.
- Filters for Event types, Sources, days and languages.
- One entry for a story that several Sources carry, and for the versions of one Source's report.
- Links to any view, and CSV downloads.
- A layout for phones with the map in charge.

**For developers**
- The whole portal with two weeks of sample news, started by one command.
- A documented API.
- More than 2,500 automated tests.

### Changed

- The parts are now a collector, a worker, an API and a website, on PostgreSQL. They run on one laptop.

### Removed

- The first version's code, with Kafka, Spark and the Go API. It lives on in the [`FYP` branch](https://github.com/Danyal-Faheem/NAaaS/tree/FYP).

## [Pilot 1.0.0] - 2026-12-30

A small version of 2.0.0 for hosting: two months of news in English and Urdu, in one Node process without a database. It has a [branch](https://github.com/Danyal-Faheem/NAaaS/tree/pilot) and a [changelog](https://github.com/Danyal-Faheem/NAaaS/blob/pilot/CHANGELOG.md) of its own.

## 1.0.0 - 2023-07-26

The final-year project that started it all, built from August 2022 to July 2023. It was never released under a number. Its code is in the [`FYP` branch](https://github.com/Danyal-Faheem/NAaaS/tree/FYP).

[2.0.0]: https://github.com/Danyal-Faheem/NAaaS/releases/tag/v2.0.0
[Pilot 1.0.0]: https://github.com/Danyal-Faheem/NAaaS/releases/tag/pilot-v1.0.0
