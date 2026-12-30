/** Whether a difference is larger than from one week to the next usually, so that it is said to be more or fewer. */
export function direction(now: number, before: number): 'more' | 'fewer' | null {
  const clear = now + before >= 10 && Math.abs(now - before) >= 3 * Math.sqrt(now + before);
  return clear ? (now > before ? 'more' : 'fewer') : null;
}
