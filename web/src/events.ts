import type { EventTally } from './api-types.ts';
import type { Messages } from './i18n/en.ts';

export const OTHER = 'other';

interface EventGroup {
  id: keyof Messages['eventGroups'];
  colour: string;
  events: string[];
}

/**
 * Colours for the map and lists only; the glossary has no such groups. Thirteen colours can't be told apart, least of
 * all by colour-blind readers, so the colour gives the broad kind and the symbol gives the Event type. The four colours
 * stay apart in every pair under simulated colour blindness: check again before changing one.
 */
export const EVENT_GROUPS: EventGroup[] = [
  { id: 'violence', colour: '#a8123a', events: ['terrorism-and-militancy', 'crime'] },
  { id: 'disasters', colour: '#b75f0b', events: ['natural-disaster-and-weather', 'accident'] },
  {
    id: 'services',
    colour: '#0f8a5f',
    events: ['health', 'public-services', 'environment', 'education'],
  },
  {
    id: 'state',
    colour: '#1f5fd0',
    events: ['protest-and-unrest', 'courts-and-accountability', 'economy-and-development', 'politics-and-governance'],
  },
  { id: 'else', colour: '#66717a', events: [OTHER] },
];

const colours = new Map(EVENT_GROUPS.flatMap((group) => group.events.map((id) => [id, group.colour])));

export const eventColour = (id: string) => colours.get(id) ?? '#66717a';

/** An area's Event types, most reported first. Other says nothing about the area, so it is left out. */
export const mostReported = (events: EventTally[]): EventTally[] =>
  // Sorting keeps the order of equals, which is the glossary's.
  events.filter((e) => e.id !== OTHER && e.reports > 0).sort((a, b) => b.reports - a.reports);

/** The Event type with more Source-reports in an area than any other. Where two share the first place, none is. */
export function leading(events: EventTally[]): EventTally | null {
  const [first, second] = mostReported(events);
  return first && first.reports !== second?.reports ? first : null;
}

/** For a list of all of them: the largest first, and Other last however many it has. */
export const largestFirst = <T extends EventTally>(events: T[]): T[] =>
  events
    .filter((e) => e.reports > 0)
    .sort((a, b) => Number(a.id === OTHER) - Number(b.id === OTHER) || b.reports - a.reports);
