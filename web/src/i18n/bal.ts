import type { Messages } from './en.ts';
import { ur } from './ur.ts';

/** After any number a Balochi noun stays the same. */
const same = (text: string) => ({ one: text, other: text });

const find = { label: 'جاگہ ءِ نام یا سرھال ءِ لبز ءَ شوھاز کن اِت', none: 'اے نام ءِ ھچ جاگہ نیست' };

/**
 * Balochi for the short texts, in words that real Balochi pages use. What is missing here stays Urdu: explanations, everything
 * on Kashmir, and short texts without a sure word. Texts that make one sentence on the page are in one language.
 */
export const bal: Messages = {
  ...ur,
  pageTitle: 'NAaaS: پاکستان ءِ دمگانی ھال',
  loading: 'نقشہ ءُ ھال لوڈ بوھگ ءَ انت…',
  portalLanguage: 'ویب سائیٹ ءِ زبان',
  draft: 'اس پورٹل کی عبارت مشینی مسودہ ہے: بہت سے بٹن، سرخیاں، فلٹر اور دوسری مختصر عبارتیں بلوچی میں ہیں، باقی مختصر عبارتیں اور وضاحتیں اردو میں۔ ابھی کسی بلوچی جاننے والے نے اس پر نظرِ ثانی نہیں کی۔',
  tryAgain: 'پدا کوشست کن اِت',
  close: 'بند کن اِت',
  skip: 'ھالانی نیمگ ءَ برو اِت',
  clearFilters: 'فلٹراں دور کن اِت',
  share: { link: 'لنک ءَ دیم دئے اِت', copied: 'لنک کاپی بوت' },

  allLanguages: 'درستیں زبان',
  and: '{a}، {b}', // stands in sentences of both languages
  news: {
    label: 'ھال ءِ زبان',
    one: '{language} ھال',
    all: 'درستیں زبان',
    noneYet: 'انگت {language} ھال نیست',
    show: '{language} ھال پیش دار اِت',
    showAll: 'درستیں زبانانی ھال پیش دار اِت',
    kept: 'ھال ءِ زبان انگت ھمیش انت: {language}۔',
  },

  headline: same('{language}: {reports}'),
  period: { last: 'گوستگیں {n} روچ', since: 'چہ {day} ءَ', until: 'داں {day} ءَ' },
  countsMissing: 'شمار لوڈ نہ بوتگ',
  countsLoading: 'شمار لوڈ بوھگ ءَ انت…',
  updating: 'لوڈ بوھگ ءَ انت…',
  listedOnly: {
    ...ur.listedOnly,
    total: same('{n} {language} ھال، انگت نقشہ ءِ سر ءَ نہ انت'),
    more: same('{counted}، ءُ {n} دگہ ھال کہ انگت نقشہ ءِ سر ءَ نہ انت'),
    article: 'انگت نقشہ ءِ سر ءَ نہ انت',
  },

  pakistanTime: '{time} پاکستان ءِ وھد',
  justNow: 'انوں',
  ago: { minute: same('{n} منٹ پیسر'), hour: same('{n} ساھت پیسر') },
  unknownDate: 'روچ زانگ نہ بوتگ',

  search: {
    ...ur.search,
    ...find,
    placeholder: 'جاگہ یا لبز ءَ شوھاز کن اِت',
    results: 'شوھاز ءِ آسر',
    headlines: 'سرھال گوں "{q}" ءَ',
    tooMany: 'شوھاز ءَ چہ {n} لبز ءَ گیش بوت نہ کنت۔',
    first: 'چہ {all} دمگ ءَ اولی {n}۔ گیشتر نبشتہ کن اِت۔',
    found: same('شوھاز ءِ آسر: {n} دمگ'),
    withTehsils: find,
  },
  subjects: {
    ...ur.subjects,
    roads: 'دگانی بند بوھگ ءُ پچ بوھگ',
    weather: 'موسم ءِ ھال',
    earthquakes: 'زمین چنڈ',
    power_gas: 'بجلی ءُ گیس ءِ کمی',
    prices: 'ورد ءُ وراک ءُ تیل ءِ قیمت',
    schools: 'وانگ جاھانی بند بوھگ، موکل ءُ چکاس',
  },

  filters: {
    ...ur.filters,
    quick: 'روچانی گچین',
    lastDays: 'گوستگیں {n} روچ',
    allDays: 'درستیں روچ',
    showAllDays: 'درستیں روچانی ھال پیش دار اِت',
    from: 'چہ اے روچ ءَ',
    to: 'داں اے روچ ءَ',
    wrongOrder: 'اولی روچ چہ گڈی روچ ءَ رند انت۔',
    eventType: 'ھال ءِ تہر',
    all: 'درستیں',
    allOf: 'درستیں {n}',
    only: 'تھنا اے',
    onlyThis: 'تھنا {event}',
    showArticles: same('{n} ھال پیش دار اِت'),
    showList: 'ھال پیش دار اِت',
  },

  status: {
    ...ur.status,
    showOnly: 'تھنا اے میڈیا ادارہ ءِ ھال پیش دار اِت',
    showAll: 'درستیں میڈیا ادارھانی ھال پیش دار اِت',
  },

  ways: {
    content: 'جاگہ ءِ ھالانی نیمگ ءَ برو اِت',
    none: 'ھچ {language} ھال نیست',
    allLanguages: same('درستیں زبانانی {n} ھال پیش دار اِت'),
    allDays: same('درستیں روچانی {n} ھال پیش دار اِت'),
    // In Urdu, like the sentence it is in.
    tally: { one: '{language}: {n} خبر سے {reports}', other: '{language}: {n} خبروں سے {reports}' },
    newOnes: same('{n} نوکیں ھال'),
  },

  list: {
    ...ur.list,
    title: 'ھال',
    articles: { none: 'ھچ ھال نیست', ...same('{n} ھال') },
    headlines: { none: 'ھچ {language} سرھال گوں "{q}" ءَ نیست', ...same('{n} سرھال گوں "{q}" ءَ') },
    onSubject: { none: 'ھچ {language} سرھال "{subject}" ءِ بابت ءَ نیست', ...same('{n} سرھال "{subject}" ءِ بابت ءَ') },
    inView: 'نقشہ ءِ سر ءَ {what}',
    unmapped: same('{n} دگہ {language} ھال نقشہ ءِ سر ءَ نہ انت۔'),
    showThem: 'آھاں پیش دار اِت',
    new: same('{n} نوکیں ھال'),
    loading: 'ھال لوڈ بوھگ ءَ انت…',
    showCountry: 'سرجمیں پاکستان ءَ پیش دار اِت',
    showArea: '{place} ءَ پیش دار اِت',
    showAllOf: '{place}: درستاں پیش دار اِت',
    moreSources: same('{n} دگہ میڈیا ادارہ'),
    fewerSources: 'کمتر پیش دار اِت',
    updated: 'نوک کتگیں',
    earlier: same('پیسر ءَ شنگ کتگیں:'),
    besides: same('دگہ شنگ کتگیں:'),
    original: 'ادارہ ءِ وتی سرھال:',
    place: 'جاگہ:',
    loadingMore: 'لوڈ بوھگ ءَ انت…',
    more: 'دگہ ھال',
  },

  about: { ...ur.about, open: 'مئے بابت ءَ', title: 'NAaaS ءِ بابت ءَ' },

  map: {
    ...ur.map,
    title: 'نقشہ ءُ دمگ',
    home: 'سرجمیں ملک ءَ پیش دار اِت',
    showing: {
      1: 'نقشہ ءِ سر ءَ صوبہ انت',
      2: 'نقشہ ءِ سر ءَ ڈویژن انت',
      3: 'نقشہ ءِ سر ءَ ضلع انت',
      4: 'نقشہ ءِ سر ءَ ضلع ءُ تحصیلانی سیمسر انت',
    },
    here: 'ادا: {area}، {n}',
    tehsils: {
      all: 'نقشہ ءِ سر ءَ ضلع ءُ تحصیل انت',
      some: 'نقشہ ءِ سر ءَ ضلع انت، ءُ تحصیل تھنا چہ {language} ھالاں',
    },
  },

  names: {
    ...ur.names,
    crime: 'جرم',
    education: 'وانگ',
    'politics-and-governance': 'سیاست ءُ ھکومت',
    PAKISTAN_WIDE: 'سرجمیں ملک',
    OUTSIDE_PAKISTAN: 'چہ پاکستان ءَ ڈن',
    UNPLACED: 'جاگہ زانگ نہ بوتگ',
  },

  place: {
    ...ur.place,
    open: '{place} ءِ بابت ءَ گیشتر',
    showOnMap: 'نقشہ ءِ سر ءَ پیش دار اِت',
    toMap: 'نقشہ ءِ نیمگ ءَ برو اِت',
    noReports: 'گوں اے فلٹراں ھچ میڈیا رپورٹ نیست۔',
    change: {
      ...ur.place.change,
      column: 'پیسر',
      before: 'پیسر {before}',
      pair: '{now}، پیسر {before}',
      now: 'انوں {now}',
      more: 'چہ پیسر ءَ گیشتر میڈیا رپورٹس',
      fewer: 'چہ پیسر ءَ کمتر میڈیا رپورٹس',
    },
    yours: {
      ...ur.place.yours,
      title: 'شمئے جاگہ',
      add: 'وتی جاگھانی تہ ءَ ھوار کن اِت',
      remove: 'چہ وتی جاگھاں دور کن اِت',
      full: 'چہ {n} جاگہ ءَ گیش بوت نہ کنت۔',
      since: 'نوکیں ھال، چہ {time} ءَ',
      lately: 'مروچی ءُ زی ءِ ھال',
      sources: same('{n} ادارہ'),
      nothing: '{places}: ھچ نوکیں ھال نیست۔',
      more: '{place}: دگہ ھال',
    },
    events: 'ھال ءِ تہر ءِ ھساب ءَ میڈیا رپورٹس',
    allEvents: 'درستاں پیش دار اِت',
    inside: '{place} ءِ دمگ',
    area: 'دمگ',
    articles: 'درستیں ھال',
    language: 'زبان',
    tehsils: { ...ur.place.tehsils, only: 'تھنا ضلع ءَ' },
    districts: {
      ...ur.place.districts,
      provinces: 'صوبہ',
      districts: 'ضلع',
      showAll: 'درستیں {n} پیش دار اِت',
      nameThem: 'آھانی ناماں پیش دار اِت',
      download: 'ایشی ءَ ڈاؤن لوڈ کن اِت',
    },
    sources: 'میڈیا ادارہ',
    mentioned: { ...ur.place.mentioned, more: 'گیشتر پیش دار اِت' },
    csv: 'سی ایس وی ڈاؤن لوڈ کن اِت',
  },
  trend: {
    ...ur.trend,
    byDay: 'ھر روچ ءِ میڈیا رپورٹس',
    byWeek: 'ھر ھپتگ ءِ میڈیا رپورٹس',
    day: 'روچ',
    week: 'ھپتگ',
  },
};
