// Finding a Subject by what a reader types: its name, or another word for what it is about.

import { en } from './i18n/en.ts';
import { fold } from './search.ts';

/**
 * Beside the names, in English and Urdu, the languages of the headlines that a Subject finds. The Urdu ones are for the other
 * portals too, which don't load its names. A word stands here only if the Subject's own list has it (`api/app/subjects.py`) or
 * stands beside one that it has, and not where it mostly means something else, like چینی.
 */
const OTHER_WORDS: Record<string, string> = {
  roads:
    'highway motorway expressway bypass route traffic blocked blockade closure shut diversion KKH سڑک سڑکیں بند بندش شاہراہ موٹروے موٹر وے ہائی وے ٹریفک روڈ راستے راستہ بلاک',
  fog_snow: 'foggy snowy snowfall snowstorm blizzard avalanche دھند برف باری برفباری برفانی کہر',
  weather: 'rain storm thunderstorm heatwave cold temperature monsoon advisory موسم الرٹ بارش سردی گرمی طوفان درجہ حرارت موسمیات پیشگوئی مون سون',
  earthquakes: 'quake tremors aftershock seismic زلزلہ زلزلے زلزلوں جھٹکے آفٹر شاکس',
  power_gas: 'loadshedding load shedding electricity cut outage blackout shortfall breakdown بجلی گیس بندش بند لوڈشیڈنگ لوڈ شیڈنگ فیڈر بحران پریشر',
  prices: 'petrol diesel LPG flour wheat sugar ghee vegetables chicken rates inflation قیمت قیمتیں پیٹرول پٹرول ڈیزل ایل پی جی آٹا گندم گھی سبزی مرغی مہنگائی نرخ',
  schools: 'colleges university vacations examinations matric MDCAT datesheet results اسکول سکول امتحان امتحانات بند بندش تعطیلات چھٹی کالج یونیورسٹی میٹرک ڈیٹ شیٹ نتائج پرچے',
  polio: 'anti vaccine immunisation immunization EPI پولیو انسداد ویکسین قطرے ٹیکہ',
};

/** Words that only join others, in the languages of the names. They tell nothing about a Subject. */
const JOINING = new Set('and or of in the اور یا کی کے کا میں سے ۽ جي جا جو جون د او له په تے دے دی دا دیاں ءُ ءِ'.split(' ').map(fold));

const telling = (text: string) => fold(text).split(' ').filter((word) => word && !JOINING.has(word));

/**
 * Those of the Subjects of which every typed word is a word or, from four letters on, begins one: of the name in the portal's
 * language or in English (`named`), or else of the list above too (`related`), whose headlines often don't have the word itself.
 * With fewer letters "war" would lead to the warnings of the weather.
 */
export function findSubjects(subjects: string[], names: Record<string, string>, typed: string): { named: string[]; related: string[] } {
  const query = telling(typed);
  const fitting = (textOf: (id: string) => string) => (id: string) => {
    const words = telling(textOf(id));
    return query.length > 0 && query.every((typed) => words.some((word) => word === typed || (typed.length > 3 && word.startsWith(typed))));
  };
  const name = (id: string) => `${names[id]} ${en.subjects[id]}`;
  const named = subjects.filter(fitting(name));
  return { named, related: subjects.filter(fitting((id) => `${name(id)} ${OTHER_WORDS[id] ?? ''}`)).filter((id) => !named.includes(id)) };
}
