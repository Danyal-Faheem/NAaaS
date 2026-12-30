import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { whileVisible } from '../src/visible.ts';

const page = Object.assign(new EventTarget(), { visibilityState: 'visible' }) as unknown as Document;
function show(state: DocumentVisibilityState) {
  (page as unknown as { visibilityState: string }).visibilityState = state;
  page.dispatchEvent(new Event('visibilitychange'));
}

describe('running while the tab is visible', () => {
  const minutes = (n: number) => vi.advanceTimersByTime(Math.round(n * 60_000));
  let run: ReturnType<typeof vi.fn<() => void>>;
  let stop: () => void;

  beforeEach(() => {
    vi.useFakeTimers();
    show('visible');
    run = vi.fn();
    stop = whileVisible(120_000, run, page);
  });
  afterEach(() => {
    stop();
    vi.useRealTimers();
  });

  it('runs every two minutes, not at once', () => {
    expect(run).not.toHaveBeenCalled();
    minutes(1.9);
    expect(run).not.toHaveBeenCalled();
    minutes(4.1);
    expect(run).toHaveBeenCalledTimes(3);
  });

  it('runs nothing while hidden, and catches up once on the way back', () => {
    show('hidden');
    minutes(30);
    expect(run).not.toHaveBeenCalled();
    show('visible');
    vi.advanceTimersByTime(0);
    expect(run).toHaveBeenCalledTimes(1);
  });

  it('keeps its pace through a short absence', () => {
    minutes(0.5);
    show('hidden');
    minutes(0.5);
    show('visible');
    minutes(0.9);
    expect(run).not.toHaveBeenCalled();
    minutes(0.1);
    expect(run).toHaveBeenCalledTimes(1);
  });

  it('stops', () => {
    stop();
    minutes(10);
    expect(run).not.toHaveBeenCalled();
  });
});
