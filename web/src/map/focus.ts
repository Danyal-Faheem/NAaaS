import { useEffect, useRef } from 'react';

const inOverlay = (event: Event) => event.target instanceof Element && event.target.closest('.map-overlay') !== null;

/**
 * A circle goes when the map moves or zooms, and the keyboard focus with it. This puts the focus on the map then.
 * While Tab goes from one element to the next nothing has the focus either, so it looks a moment later.
 * Gives whether the keyboard is on a circle, for what a circle knows better: screen readers click without a key.
 */
export function useFocusKept(onLost: () => void) {
  /** The keyboard was last used on a circle, and focus has gone nowhere else since. */
  const keyboard = useRef(false);
  useEffect(() => {
    const pressed = (event: Event) => {
      if (inOverlay(event)) keyboard.current = true;
    };
    const focused = (event: Event) => {
      if (!inOverlay(event)) keyboard.current = false;
    };
    const pointed = () => {
      keyboard.current = false;
    };
    document.addEventListener('keydown', pressed, true);
    document.addEventListener('focusin', focused);
    document.addEventListener('pointerdown', pointed, true);
    return () => {
      document.removeEventListener('keydown', pressed, true);
      document.removeEventListener('focusin', focused);
      document.removeEventListener('pointerdown', pointed, true);
    };
  }, []);
  useEffect(() => {
    const check = window.setTimeout(() => {
      if (keyboard.current && document.activeElement === document.body) onLost();
    }, 0);
    return () => window.clearTimeout(check);
  });
  return keyboard;
}
