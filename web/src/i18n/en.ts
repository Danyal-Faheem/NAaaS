// All text of the interface. The other languages are typed after this file, so each must have the same keys.
// {braces} stand for values. A text that depends on a number has a form for 1 and one for the rest.

import type { Source } from '../api-types.ts';

export interface Plural {
  one: string;
  other: string;
}

export const en = {
  pageTitle: 'NAaaS: Pakistani news by place',
  placeTitle: '{place} · NAaaS',
  loading: 'Loading the map and Articles…',
  pakistan: 'Pakistan',
  portalLanguage: 'Portal language',
  draft: 'The wording of this portal is a machine draft that no fluent reader has checked yet.',
  tryAgain: 'Try again',
  close: 'Close',
  /** The keyboard's first stop, past the header, the filters and the map. */
  skip: 'Skip to the news',
  clearFilters: 'Clear filters',
  /** Sends or copies the address of what is on the screen. */
  share: { link: 'Share', copied: 'Copied' },

  // Within a sentence.
  allLanguages: 'all languages',
  languages: { en: 'English', ur: 'Urdu', sd: 'Sindhi', ps: 'Pashto', pnb: 'Punjabi', bal: 'Balochi' } as Record<string, string>,
  /** The end of a list. */
  and: '{a} and {b}',
  or: '{a} or {b}',
  news: {
    label: 'News language',
    one: '{language} news',
    all: 'All languages',
    noneYet: 'No {language} news yet',
    show: 'Show {language} news',
    showAll: 'Show all languages',
    kept: 'The news is still in {language}.',
  },

  error: {
    unreachable: 'The data service could not be reached.',
    down: 'The data service is not responding.',
    refused: 'The data service did not accept this request{detail}.',
    unknown: 'Something went wrong.',
  },

  sourceReports: { one: '{n} Source-report', other: '{n} Source-reports' },
  tally: { one: '{reports} from {n} Article', other: '{reports} from {n} Articles' },
  countsNotLoaded: 'counts not loaded',
  headline: {
    one: '{reports} in {language}',
    other: '{reports} in {language}',
  },
  /** Those that report no event are listed, but in no Source-report. */
  plusNoEvent: {
    one: '{counted}, plus {n} that reports no event',
    other: '{counted}, plus {n} that report no event',
  },
  total: '{total}, {period}.',
  /** Which days a total is of, in place of {period}. */
  period: { last: 'last {n} days', since: 'since {day}', until: 'until {day}' },
  countsMissing: 'Counts not available',
  countsLoading: 'Loading counts…',
  updating: 'Updating…',
  /** For Articles without a place, in a language that is placed only in part or not at all. */
  listedOnly: {
    total: { one: '{n} Article in {language}, not on the map yet', other: '{n} Articles in {language}, not on the map yet' },
    source: "Its Articles are only listed, not placed or counted: placing hasn't been tested on {language}.",
    about: "Articles in {language} are only listed, not placed or counted: placing hasn't been tested on them yet.",
    more: {
      one: '{counted} and {n} more Article that is only listed',
      other: '{counted} and {n} more Articles that are only listed',
    },
    article: 'Not on the map yet',
  },

  /** January to December, one word each: a range takes a date apart at its spaces. */
  months: 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec',
  range: '{from}–{to}',
  dateTime: '{date}, {time}',
  pakistanTime: '{time} Pakistan time',
  justNow: 'just now',
  ago: {
    minute: { one: '{n} minute ago', other: '{n} minutes ago' },
    hour: { one: '{n} hour ago', other: '{n} hours ago' },
  },
  unknownDate: 'unknown date',
  comma: ', ',

  // By Admin level.
  areaLabel: { 1: '{name}', 2: '{name} division', 3: '{name} district', 4: '{name} tehsil' },

  search: {
    label: 'Find a province, division or district by its name, or a word in the headlines',
    placeholder: 'Find a place or a word',
    results: 'Suggestions',
    subjects: 'Subjects',
    /** Below the name of one among other suggestions. */
    subject: 'Subject',
    /** The last suggestion, for what is typed. */
    headlines: 'Headlines with “{q}”',
    tooMany: 'A search takes at most {n} words.',
    none: 'No province, division or district found',
    first: 'First {n} of {all} areas. Type more to narrow them.',
    found: { one: '{n} area found', other: '{n} areas found' },
    level: { 1: 'province or territory', 2: 'division in {parent}', 3: 'district in {parent}', 4: 'tehsil in {parent}' },
    /** Of a Pending area: `parent` is the area that its news counts in. */
    pending: '{place}, not on our map yet: counted in {parent}',
    /** In place of the ones above, once tehsils are on. */
    withTehsils: {
      label: 'Find a province, division, district or tehsil by its name, or a word in the headlines',
      none: 'No province, division, district or tehsil found',
    },
  },
  /** By the id that the API has: what headlines can say, and nothing about now. */
  subjects: {
    roads: 'Roads closed or reopened',
    fog_snow: 'Fog and snow',
    weather: 'Weather warnings and forecasts',
    earthquakes: 'Earthquakes',
    power_gas: 'Power cuts and gas shortages',
    prices: 'Prices of food and fuel',
    schools: 'School closures, holidays and exams',
    polio: 'Polio and vaccination',
  } as Record<string, string>,

  filters: {
    title: 'Filters',
    quick: 'Quick date ranges',
    lastDays: 'Last {n} days',
    allDays: 'All days',
    showAllDays: 'Show all days',
    from: 'From',
    to: 'To',
    wrongOrder: 'The From date is after the To date.',
    eventType: 'Event type',
    source: 'Source',
    all: 'All',
    allOf: 'All {n}',
    selected: '{n} selected',
    selectAll: 'Select all',
    selectNone: 'Select none',
    /** At the end of each Event type: unticks all the others. The second is its name for a screen reader. */
    only: 'Only',
    onlyThis: 'Only {event}',
    /** The box, after the Event types, for the Articles that report none. */
    noEvent: 'No event',
    /** Closes them on a phone. The second is for while the number loads. */
    showArticles: { one: 'Show {n} Article', other: 'Show {n} Articles' },
    showList: 'Show Articles',
  },

  status: {
    ok: 'Working normally.',
    states: {
      quiet: 'Quiet',
      limited: 'Slowed down',
      unreachable: 'Not reachable',
      blocked: 'Not collected',
      stopped: 'Collector off',
      paused: 'Paused',
    },
    /** In place of the API's own notes, which are in English. */
    notes: {} as Partial<Record<Source['state'], string>>,
    collected: 'Last collected',
    never: 'Not yet',
    since: 'Collected since',
    missing: 'Missing days',
    noneMissing: 'None',
    inCountry: 'In all of Pakistan, with these filters: {tally}.',
    showOnly: 'Show only this Source',
    showAll: 'Show all Sources',
    processed: '{processed} Articles processed, {waiting} waiting.',
    processedFailed: '{processed} Articles processed, {waiting} waiting, {failed} could not be read.',
  },

  /** Out of an empty list, and to other news. */
  ways: {
    /** The keyboard's first stop on a place's page, past the header and the filters. */
    content: 'Skip to the content',
    none: 'No {language} Articles',
    allLanguages: { one: 'Show {n} in all languages', other: 'Show {n} in all languages' },
    allDays: { one: 'Show {n} from all days', other: 'Show {n} from all days' },
    /** `tally` with the language, for the totals of a searched word or a Subject. */
    tally: { one: '{reports} in {language} from {n} Article', other: '{reports} in {language} from {n} Articles' },
    /** Articles, after "Your places". */
    newOnes: { one: '{n} new', other: '{n} new' },
  },

  breadcrumb: 'Breadcrumb',

  list: {
    title: 'Articles',
    /** What the list has, for the texts below. {q} is the word that is searched. */
    articles: { none: 'No Articles', one: '{n} Article', other: '{n} Articles' },
    headlines: {
      /** `language` is those that are searched. */
      none: 'No {language} headlines with “{q}”',
      one: '{n} headline with “{q}”',
      other: '{n} headlines with “{q}”',
    },
    onSubject: { none: 'No {language} headlines on “{subject}”', one: '{n} headline on “{subject}”', other: '{n} headlines on “{subject}”' },
    inArea: '{what} in {place}',
    special: '{place}: {what}',
    /** While the list follows a map that shows only part of the country or of the chosen area. */
    inView: '{what} in view',
    eventsOnly: 'Events only',
    /** Of a language that is placed in part or not at all, where nothing is listed. */
    unmapped: {
      one: "{n} more {language} Article isn't on the map.",
      other: "{n} more {language} Articles aren't on the map.",
    },
    showThem: 'Show them',
    new: { one: '{n} new Article', other: '{n} new Articles' },
    loading: 'Loading Articles…',
    showCountry: 'Show all of Pakistan',
    /** For a tehsil, in a news language that shows none there. */
    districtOnly: '{language} news is placed in the district only.',
    showArea: 'Show {place}',
    andMore: '{names} and {n} more',
    showAllOf: 'Show all of {place}',
    moreSources: { one: '{n} more Source', other: '{n} more Sources' },
    fewerSources: 'Show fewer Sources',
    /** Beside the time of a report that its Source published more than once: its headline or text is another one now. */
    updated: 'Updated',
    earlier: { one: 'Earlier version:', other: 'Earlier versions:' },
    /** Versions of one day without an hour, so that nobody knows which came first. */
    besides: { one: 'Also published:', other: 'Also published:' },
    /** The sign on a headline that the publisher didn't write, and what introduces the publisher's own. */
    translated: 'Machine translation',
    original: "Publisher's headline:",
    place: 'Place:',
    loadingMore: 'Loading…',
    more: 'Load more',
  },

  legend: {
    title: 'Signs on the map',
    circle: 'Bigger circle: more Source-reports',
    symbol: 'Most reported Event type',
    ring: "Ring: a tehsil's Source-reports",
  },
  about: {
    open: 'About',
    title: 'About NAaaS',
    whatText:
      "NAaaS shows Pakistani news on a map, at the place where it happened. It has Articles from {n} Pakistani news sites, {languages}. The oldest are from {day}. At the moment {active} of the sites are being collected. Every Article links to the Source's own page.",
    /** For `languages` of the one above. */
    inLanguage: '{n} in {language}',
    why: 'Why is an Article counted here?',
    whyText:
      "Models read each Article in {language} and pick the place that its main news is about, not every place it names. Where the district isn't clear, the Article counts for the larger area. So two reports of the same news can stand in different places.",
    /** While no news language has passed a test. */
    untested: 'Nobody has tested yet how often the place and the Event type are right.',
    /** Numbers in `tests.ts`. */
    tested: {
      right: 'How often is the place right?',
      /** The answer in short. */
      short: 'In about 8 of 10 Articles, as far as we know.',
      read:
        'In a sample of everyday news the district was right in {en} of {enAll} English Articles and {ur} of {urAll} Urdu ones, and the Event type in {enEvents} of {enEventsAll} and {urEvents} of {urEventsAll}.',
      /** Follows the figures of a reading, those for tehsils too. */
      judged: 'AI models judged that, no person has checked it.',
      districts:
        '{language} news of deadly attacks was also compared with the records of the Uppsala Conflict Data Program ({data}): {share}% of {n} events were in the right district. The true share can be anywhere from {low}% to {high}%.',
      covers: 'Nearly all of them were in {better} and {worse}, so this says little about other provinces or other news.',
      notYet: "{language} news and the Event types haven't been compared with such records.",
    },
    /** Of the languages in which names place the surest Articles. */
    named: {
      how: 'No model that places news in {language} is good enough yet. An Article gets a place, a district at most, when the names in its headline or first lines leave no doubt. Some of the news that is only about other countries is left out.',
      /** Beside `how`, of the languages in which looser.py places more. */
      looser: {
        area: 'For {language}, a looser rule places some of the others that report an event: in the area that the text speaks of most. It is wrong more often.',
        country: 'For {language}, a looser rule places some of the others that report an event: in the country as a whole, when they are about all of it. It is wrong more often.',
        /** After `area`, of the languages in which it does both. */
        also: 'For {language}, the looser rule also places some in the country as a whole.',
      },
      rest: 'All others are only listed.',
      untested: 'Nobody has tested how often any of these places are right.',
      share: { one: '{language}: {n} of {all} Articles has a place.', other: '{language}: {n} of {all} Articles have a place.' },
    },
    counting: 'How we count',
    sourceReport:
      'A Source-report is one Source reporting one Event type in one area on one day, however many Articles it published.',
    noEvent: 'Articles that report no event are in the list, but not in the counts.',
    offMap: "News that isn't on the map",
    offMapText: 'The figures follow the filters you have set. Choose a name to list its Articles.',
    /** By the id of a special value: what is in it. */
    specials: {
      PAKISTAN_WIDE: 'About the country as a whole.',
      OUTSIDE_PAKISTAN: "Foreign news. It isn't counted in the total or shown in the list.",
      INDIAN_ADMINISTERED_KASHMIR: 'Counted in the total, but not drawn on the map.',
      UNPLACED: 'No place could be picked.',
    } as Record<string, string>,
    unnamed:
      'Some reports name only a larger area, such as a province. Once the map shows smaller areas, they are in no circle. The page of the larger area says how many there are.',
    /** Where the portal's own language has neither a Source nor translated headlines. */
    noNews: 'We found no Pakistani news site in {language} that we may collect, so this portal shows news in all languages.',
    translated: 'Translated headlines',
    translatedText:
      'We found no Pakistani news site in {language} that we may collect. As a demonstration, a language model translated headlines of a few days from other languages:',
    translatedDays: { one: '{language}: {n} Article, {days}', other: '{language}: {n} Articles, {days}' },
    translatedSign:
      "The words “{sign}” mark these headlines, and the publisher's own headline stands below. The translations can be wrong. The link still leads to the publisher's page.",
    missingText:
      "Some days are missing because our collector was off or a site didn't let us in. Low counts on those days don't mean less was reported.",
    map: 'The map',
    circle: 'The larger the circle, the more Source-reports.',
    symbolsText:
      "The most reported Event type of an area, not counting Other. It can be well under half of the area's Source-reports. Event types of a similar kind share a colour.",
    hatch: 'Indian-administered Kashmir, which has no circles.',
    control: 'The Line of Control, drawn approximately.',
    zoom: 'Zoom in for divisions, then districts, then tehsil borders. Tehsils have no counts of their own yet.',
    /** Once tehsils are on; `zoom` then takes the place of the one above. */
    withTehsils: {
      ring: "A ring marks a tehsil that has Source-reports. Its number doesn't change its size.",
      zoom: 'Zoom in for divisions, then districts, then tehsils.',
      how:
        "An Article is counted in a tehsil only if its text clearly names that tehsil, or a place that can only be there. Most Articles don't, and they are counted in the district. So is news about a tehsil named like its district, and so are most reports on sexual violence, blasphemy, children, suicide and similar matters, even when they name the tehsil. A tehsil without Articles may still have news.",
      right: 'In a sample of Articles shown at a tehsil, the tehsil was right in {en} of {enAll} English ones and {ur} of {urAll} Urdu ones.',
    },
    disclaimer:
      'The boundaries and names shown on this map do not imply official endorsement or acceptance. The dotted line represents approximately the Line of Control in Jammu and Kashmir. The final status of Jammu and Kashmir has not yet been agreed upon by the parties.',
    list: 'The list',
    follows:
      'The list follows the map and shows the news of the areas in view. News that names only a larger area is listed once all of that area is in view.',
    grouped: 'When several Sources carry nearly the same text, the list shows it once. It still counts once for each Source.',
    versions: 'When a Source publishes a report again at a new address, the list shows its newest version, with a link to each earlier one. “{updated}” means that the headline or the text has changed.',
    search:
      'A search looks for the beginning of words in {languages} headlines, as they are written. A list of words keeps out reports about sexual violence, families, faith, children, suicide, and health and identity, because a search would make it easy to find the people in them.',
    /** Follows the one above. */
    unchecked: "Reports that haven't been checked for that yet are left out too. But the list of words misses some reports of these kinds.",
    standout:
      "What stands out compares two days with the two weeks before. For each place and Event type it counts the Sources that report it. Beside that it gives the usual number, worked out for as many Sources as we collect now. A row needs at least twice the usual number and at least four more. It says that many Sources report something. It doesn't say how serious it is, or that they all mean the same event. Crime is left out, because in a small district such news is often about a family. So are Other, and rows in which at least half of the reports are about sexual violence, families, faith, children, suicide, or health and identity, or haven't been checked for that yet.",
    change:
      'A place page compares the chosen days, without today, with as many days right before them, counting only the Sources that were collected on every one of those days. There is no comparison over more than 31 days, before the first day of the site, for translated headlines, with fewer than 20 such Sources, or while too much news of either period waits to be processed.',
    /** Of the places a reader keeps. */
    kept: 'The places you keep are saved in this browser only.',
    subject:
      'A Subject, such as “{subject}”, is a fixed list of words for such a search, so it misses some news, and it shows what was reported, not how things are now.',
    credits: 'Boundaries, symbols and fonts',
    version: 'Boundary version: {name}, valid on {day} ({licence}).',
    shapes: 'Shapes: {name}, {licence}, simplified for this map. We corrected a few tehsils: their district, or two that were drawn in halves.',
    symbolCredit: 'Symbols: {name}, {licence}.',
    fontCredit: 'Fonts: {name}, {licence}.',
    pictureCredit: 'Satellite pictures: {name}, {licence}, contains modified Copernicus data {years} processed by Sentinel Hub. We combined several dates and changed the colours.',
    records: 'Test records: {name}, {licence}.',
    mit: 'MIT licence',
    ofl: 'SIL Open Font License',
  },
  eventGroups: {
    violence: 'Violence and crime',
    disasters: 'Disasters and accidents',
    services: 'Services and environment',
    state: 'State and economy',
    else: 'Anything else',
  },

  map: {
    region: 'Map',
    title: 'Map and areas',
    canvas: 'Map of Pakistan. Arrow keys move it, plus and minus zoom it.',
    home: 'Show the whole country',
    satellite: 'Satellite pictures',
    noPictures: 'The satellite pictures could not be loaded',
    showing: {
      1: 'Showing provinces',
      2: 'Showing divisions',
      3: 'Showing districts',
      4: 'Showing districts and tehsil borders',
    },
    here: 'Here: {area}, {n}',
    kashmir: 'Indian-administered Kashmir',
    notCounted: 'Not counted on the map',
    inDistrict: 'In {area}: {tally}',
    noTehsilCounts: 'Tehsils have no counts of their own yet',
    /** Once tehsils are on. */
    tehsils: {
      all: 'Showing districts and tehsils',
      some: 'Showing districts, and tehsils from {language} news only',
    },
    nonePlaced: 'No Articles placed here',
    withDistrict: 'Its news is counted in the district',
    mostReported: 'Most reported Event types, not counting Other',
    marker: '{area}: {tally}. Zoom in and show its Articles.',
    markerWithEvent: '{area}: {tally}. Most reported: {event}, {n}. Zoom in and show its Articles.',
    failed: 'The map could not be drawn in this browser. The filters and the Article list still work.',
    fallback: '{area}: {tally}',
  },
  /** MapLibre's own controls and hints, by its names for them. */
  maplibre: {
    'NavigationControl.ZoomIn': 'Zoom in',
    'NavigationControl.ZoomOut': 'Zoom out',
    'CooperativeGesturesHandler.WindowsHelpText': 'Use Ctrl + scroll to zoom the map',
    'CooperativeGesturesHandler.MacHelpText': 'Use ⌘ + scroll to zoom the map',
    'CooperativeGesturesHandler.MobileHelpText': 'Use two fingers to move the map',
  },

  /** Event types, special areas and Sources by id. The API names them in English, so only other languages list them. */
  names: {} as Record<string, string>,

  /** In place of a page that failed. */
  broken: { text: 'Something went wrong, and this page could not be shown.', again: 'Load the page again' },

  // ---- Place pages ----
  place: {
    /** The link on the map page. */
    open: 'More about {place}',
    showOnMap: 'Show on the map',
    unknown: 'There is no page for this place.',
    toMap: 'Go to the map',
    noReports: 'No Source-reports match these filters.',
    standout: {
      title: 'What stands out',
      intro: 'Reported by more Sources than usual, {days}, in all languages.',
      count: '{n} Sources, usually {usual}',
      countNone: '{n} Sources, usually none',
      nothing: 'Nothing stands out on {days}.',
      /** Beside the rows, or in place of them. */
      unread: 'Not all news of {days} has been processed yet, so something may be missing here.',
      tooFew: 'There are too few complete days before {days} to say what is usual.',
    },
    /** Against the period before: the numbers of Source-reports, never a percentage. */
    change: {
      column: 'Before',
      sort: 'Sort by the difference',
      before: 'before {before}',
      pair: '{now}, before {before}',
      now: 'now {now}',
      more: 'More reports than before',
      fewer: 'Fewer reports than before',
      line: {
        one: 'Compared: {days} with {before}, in {n} Source.',
        other: 'Compared: {days} with {before}, in {n} Sources.',
      },
    },
    /** The places that a reader keeps. */
    yours: {
      title: 'Your places',
      add: 'Add to your places',
      remove: 'Remove from your places',
      full: 'You can keep up to {n} places.',
      failed: 'Your places could not be saved in this browser.',
      since: 'New since {time}',
      /** At a first visit. */
      lately: 'From today and yesterday',
      sources: { one: '{n} Source', other: '{n} Sources' },
      nothing: 'Nothing new in {places}.',
      more: 'More from {place}',
    },
    events: 'Source-reports by Event type',
    allEvents: 'Show all',
    inside: 'Places inside {place}',
    /** Headings of the tables, with `sources`. */
    area: 'Place',
    reports: 'Source-reports',
    articles: 'All Articles',
    mostReported: 'Most reported Event type, not counting Other',
    language: 'Language',
    /** By the Admin level of the page, 0 for Pakistan's: what the smaller areas leave out. */
    rest: {
      0: { one: '{n} more Source-report is placed in no province.', other: '{n} more Source-reports are placed in no province.' },
      1: {
        one: '{n} more Source-report in {place} is placed in no division.',
        other: '{n} more Source-reports in {place} are placed in no division.',
      },
      2: {
        one: '{n} more Source-report in {place} is placed in no district.',
        other: '{n} more Source-reports in {place} are placed in no district.',
      },
      3: { one: '{n} in the district only', other: '{n} in the district only' },
    },
    /** On the page that a Pending area leads to. The second is the link to a text that names it. */
    pending: '{place} is not on our map yet, so its news counts here ({text}).',
    official: 'official text of {day}',
    /** On a district's page, about the division it is in. */
    around: {
      one: '{n} Source-report in {place} is placed in no district. It may be about this one, but is not counted here.',
      other: '{n} Source-reports in {place} are placed in no district. Some may be about this one, but none is counted here.',
    },
    /** Once tehsils are on, on the pages of districts and of tehsils. */
    tehsils: {
      /** The first row of the table, above the tehsils. */
      only: 'Placed in the district only',
      without: 'No Articles are placed in {names}.',
      /** Of a tehsil named like its district. */
      sameName: 'News about {tehsil} is counted in the district, because most of it says only “{name}”.',
      /** Of a city that lies in several tehsils. */
      bareName: 'News that says only “{name}” is counted in the district.',
      notSplit: "Our figures for {place} aren't split by tehsil yet.",
      /** On a tehsil's page, about its district. */
      around: {
        one: '{n} Source-report in {place} is placed in no tehsil. It may be about this one, but is not counted here.',
        other: '{n} Source-reports in {place} are placed in no tehsil. Some may be about this one, but none is counted here.',
      },
      none: "No Articles are placed here with these filters. That doesn't mean there was no news: most news names only the district.",
    },
    /** On the pages of Pakistan and the provinces, the table with every district. */
    districts: {
      choose: 'Areas in the table',
      provinces: 'Provinces',
      divisions: 'Divisions',
      districts: 'Districts',
      province: 'Province',
      inTable: {
        one: '{n} of {all} Source-reports is in this table.',
        other: '{n} of {all} Source-reports are in this table.',
      },
      others: 'The others are placed in no district.',
      othersIn: 'The others are placed only in {place} or a division in it.',
      /** Of a city whose news mostly names no district. */
      noDistrict: '{name} (placed in no district)',
      showAll: 'Show all {n}',
      without: {
        one: 'No Source-report in {n} district: {names}.',
        other: 'No Source-report in {n} districts: {names}.',
      },
      withoutMany: 'No Source-report in {n} districts.',
      nameThem: 'Name them',
      notNothing: "That doesn't mean that nothing happened there. An Article counts only where its main news is, and few Sources report from some districts.",
      download: 'Download this table',
    },
    sources: 'Sources',
    mentioned: {
      title: 'Also mentioned',
      count: {
        one: 'Also mentioned in {n} Article that is counted elsewhere.',
        other: 'Also mentioned in {n} Articles that are counted elsewhere.',
      },
      none: 'No Article that is counted elsewhere mentions it.',
      more: 'Show more',
    },
    csv: 'Download CSV',
  },
  trend: {
    byDay: 'Source-reports per day',
    byWeek: 'Source-reports per week',
    keys: '{title}. Arrow keys move through time.',
    showTable: 'Show as a table',
    showChart: 'Show as a chart',
    day: 'Day',
    week: 'Week',
    total: 'Total',
    articles: { one: '{n} Article', other: '{n} Articles' },
    noEvent: { one: '{n} reports no event', other: '{n} report no event' },
    joined: 'Joined: {names}',
    missing: { one: '{n} Source is missing', other: '{n} Sources are missing' },
    missingInWeek: {
      one: '{n} Source is missing on some of these days',
      other: '{n} Sources are missing on some of these days',
    },
    partial: 'Part of a week: the range cuts it off',
    dayNotOver: "This day isn't over yet",
    weekNotOver: "This week isn't over yet",
    noEventTitle: 'Report no event',
    joinedTitle: 'Sources that joined',
    missingTitle: 'Sources missing',
    /** Under the chart, each only where it has the sign, which is shown after its name. */
    join: 'A triangle {join} marks a day on which Sources join.',
    gap: 'The amber line {gap} marks days on which some Sources are missing.',
    rise: "A rise when Sources join isn't a rise in news.",
    light: {
      cut: 'A lighter column {light} is a week that the range cuts off.',
      day: "The lighter column {light} is today, which isn't over yet.",
      week: "The lighter column {light} is this week, which isn't over yet.",
      both: "A lighter column {light} is a week that the range cuts off, or this week, which isn't over yet.",
    },
  },
};

export type Messages = typeof en;
