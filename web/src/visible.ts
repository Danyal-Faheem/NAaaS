/** Runs `run` once: now, or when someone first looks at the tab. Returns the function that calls it off. */
export function onceVisible(run: () => void, page: Document = document): () => void {
  const look = () => {
    if (page.visibilityState !== 'visible') return;
    stop();
    run();
  };
  const stop = () => page.removeEventListener('visibilitychange', look);
  page.addEventListener('visibilitychange', look);
  look();
  return stop;
}

/**
 * Runs `run` every `every` milliseconds while the tab is visible. A run that fell due while it was hidden
 * happens on the way back. Returns the function that stops it.
 */
export function whileVisible(every: number, run: () => void, page: Document = document): () => void {
  let last = Date.now();
  let timer: ReturnType<typeof setTimeout> | undefined;
  const plan = () => {
    clearTimeout(timer);
    if (page.visibilityState !== 'visible') return;
    timer = setTimeout(
      () => {
        last = Date.now();
        run();
        plan();
      },
      Math.max(0, last + every - Date.now()),
    );
  };
  page.addEventListener('visibilitychange', plan);
  plan();
  return () => {
    clearTimeout(timer);
    page.removeEventListener('visibilitychange', plan);
  };
}
