import { useCallback, useEffect, useLayoutEffect, useState } from 'react';

/** How long the parts of a page wait for one another, in milliseconds. One that comes later moves what is below it. */
export const LONGEST = 1000;

/**
 * "Your places" and "What stands out" come first on a place's page, and nobody knows how tall they will be, or whether they will
 * be there at all. So what is below waits for them when the page opens, and all of it appears at once.
 */
export function useTogether(parts: { [part: string]: boolean }) {
  const [here, setHere] = useState<string[]>([]);
  const [over, setOver] = useState(false);
  const complete = Object.entries(parts).every(([part, expected]) => !expected || here.includes(part));
  useLayoutEffect(() => {
    if (complete) setOver(true); // from then on the reader's own choices change the page
  }, [complete]);
  useEffect(() => {
    const timer = setTimeout(() => setOver(true), LONGEST);
    return () => clearTimeout(timer);
  }, []);
  /** A part says so once it has its answer, whatever that is. */
  const arrived = useCallback((part: string) => setHere((all) => (all.includes(part) ? all : [...all, part])), []);
  return { waiting: !over && !complete, arrived };
}

/** For a part: says that it is there, before the screen is drawn. */
export function useArrival(settled: boolean, onArrival: () => void) {
  useLayoutEffect(() => {
    if (settled) onArrival();
  }, [settled]);
}
