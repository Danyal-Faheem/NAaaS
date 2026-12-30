// @vitest-environment happy-dom
import { act, useState } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { useFocusKept } from '../src/map/focus.ts';

vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);

/** Two circles that, as on the map, draw it again when they lose the focus. */
function Map({ circles }: { circles: string[] }) {
  const [, setLeft] = useState(0);
  useFocusKept(() => document.getElementById('map')!.focus());
  return (
    <>
      <div id="map" tabIndex={0} />
      <div className="map-overlay">
        {circles.map((id) => (
          <button key={id} id={id} onBlur={() => setLeft((n) => n + 1)} />
        ))}
      </div>
    </>
  );
}

let root: Root;
beforeEach(() => {
  root = createRoot(document.body.appendChild(document.createElement('div')));
  act(() => root.render(<Map circles={['first', 'second']} />));
});
afterEach(() => act(() => root.unmount()));

const element = (id: string) => document.getElementById(id)!;
const tick = () => act(() => new Promise((done) => setTimeout(done, 5)));
function pressTabOn(id: string) {
  act(() => element(id).focus());
  act(() => void element(id).dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true })));
}

it('Tab goes from one circle to the next, though nothing has the focus in between', async () => {
  pressTabOn('first');
  act(() => element('first').blur()); // and a browser gives up on the next one if the map takes the focus here
  expect(document.activeElement).toBe(document.body);
  act(() => element('second').focus());
  await tick();
  expect(document.activeElement).toBe(element('second'));
});

it('the map takes the focus of a circle that goes', async () => {
  pressTabOn('first');
  act(() => root.render(<Map circles={['second']} />));
  await tick();
  expect(document.activeElement).toBe(element('map'));
});
