# Changelog

The versions of the NAaaS pilot, newest first. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org). The full version has a [changelog](https://github.com/Danyal-Faheem/NAaaS/blob/main/CHANGELOG.md) of its own.

## [1.0.0] - 2026-12-30

The first pilot: two months of Pakistani news on one map, ready to host.

### Added

**The news**
- 37,000 headlines from 39 news sites, 1 November to 29 December 2026, in English and Urdu.
- 15,000 of them tied to a place by a language model that we fine-tuned on Pakistani news. A second one tells what kind of event each is about. All of them can be searched.

**The portal**
- A map of 7 provinces and territories, 38 divisions, 163 districts and 418 tehsils that changes as you zoom, with a list of news that follows it.
- English and Urdu, each with its own menus, map, place names and reading direction.
- A page for each of 626 places, with its kinds of events, its news per day and its Sources.
- What stands out: places that far more Sources than usual report on.
- A comparison of any period with the one before it.
- Search in places and headlines, with eight ready-made searches.
- Filters for 13 Event types, 39 Sources, days and languages.
- One entry for a story that several Sources carry, and for the versions of one Source's report.
- Links to any view, and a layout for phones.

**Hosting**
- One Node process without a database, a build step or packages to install, in less than 5 MB.
- A [hosting guide](docs/pilot.md) for Google Antigravity, with a prompt to paste.
- `contact.txt` for the contact that readers see, and `removed.txt` to take stories off the site.

### Not in the pilot

These are in the [full version](https://github.com/Danyal-Faheem/NAaaS): live news, Sindhi, Pashto, Punjabi and Balochi, the satellite view, saved places and CSV downloads of articles.

[1.0.0]: https://github.com/Danyal-Faheem/NAaaS/releases/tag/pilot-v1.0.0
