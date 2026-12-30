/** What is known about how often the map is right. These figures change only with a new test or reading. */
export const DISTRICTS_TEST = {
  events: 61,
  share: 84,
  low: 72,
  high: 91,
  better: { id: 'PAK.003', name: 'Khyber Pakhtunkhwa' }, // 35 of 39
  worse: { id: 'PAK.001', name: 'Balochistan' }, // 13.5 of 19
};
/** AI models read 344 everyday Articles on 29 December 2026: how many were right, of how many. */
export const EVERYDAY = { en: 86, enAll: 99, ur: 78, urAll: 100, enEvents: 144, enEventsAll: 171, urEvents: 138, urEventsAll: 172 };
/** AI models read two samples of the Articles shown at a tehsil on 30 December 2026, without knowing how they were chosen. */
export const TEHSILS = { en: 132, enAll: 144, ur: 174, urAll: 185 };
