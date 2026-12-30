// @vitest-environment happy-dom
// What the page says when the map's library fails, over a stand-in for it that tells what the test wants.
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { Shapes } from '../src/shapes.ts';
import { meta } from './fixtures.ts';
import { shapes, tree } from './view.ts';

const library = vi.hoisted(() => ({ tell: (_event: string, _data?: object) => {}, throws: false }));
vi.mock('maplibre-gl', () => ({
  setWorkerUrl: () => {},
  NavigationControl: class {},
  Map: class {
    constructor() {
      if (library.throws) throw new Error('no WebGL');
      const told = new Map<string, ((data?: object) => void)[]>();
      const on = (event: string, listener: (data?: object) => void) => void told.set(event, [...(told.get(event) ?? []), listener]);
      library.tell = (event, data) => told.get(event)?.forEach((listener) => listener(data));
      const canvas = document.createElement('div');
      const known: Record<string, unknown> = {
        on, once: on, _locale: {}, getCanvas: () => canvas, getCanvasContainer: () => canvas, getContainer: () => canvas,
        touchZoomRotate: { disableRotation() {} }, keyboard: { disableRotation() {} },
        cooperativeGestures: { enable() {}, disable() {}, isEnabled: () => false },
        getZoom: () => 5, getMinZoom: () => 4, getCenter: () => ({ lng: 70, lat: 30 }), project: () => ({ x: 0, y: 0 }),
        getSource: () => ({ setData() {} }), getLayersOrder: () => [], hasControl: () => false, isMoving: () => false,
        cameraForBounds: () => ({ center: { lng: 70, lat: 30 }, zoom: 5 }),
      };
      return new Proxy(this, { get: (_, name: string) => known[name] ?? (() => {}) });
    }
  },
}));
vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
vi.stubGlobal('ImageData', class { data = new Uint8ClampedArray(16 * 16 * 4); });
Object.defineProperty(document, 'fonts', { value: { load: async () => [] } });

const { MapView } = await import('../src/map/MapView.tsx');

let root: Root;
beforeEach(() => {
  vi.spyOn(console, 'error').mockImplementation(() => {});
  root = createRoot(document.body.appendChild(document.createElement('div')));
});
afterEach(() => {
  act(() => root.unmount());
  library.throws = false;
});

const none = { type: 'FeatureCollection' as const, features: [] };
const given = { provinces: none, divisions: none, districts: none, kashmir: none, lines: none, byId: shapes, interior: new Map(), countryBounds: [60, 23, 78, 37] } as unknown as Shapes;
const show = () =>
  act(() =>
    root.render(
      <MapView tree={tree} shapes={given} selected={null} visit={0} tallies={null} eventTypes={meta.event_types} languages={['en']} onSelect={() => {}} onView={() => {}} />,
    ),
  );
const message = () => document.querySelector('.map-fallback')?.textContent ?? '';
const error = { error: new Error('worker') };

it('says so where the browser cannot draw it, and lists the areas', () => {
  library.throws = true;
  show();
  expect(message()).toContain('The map could not be drawn in this browser.');
  expect(document.querySelectorAll('.map-fallback button')).toHaveLength(7);
});

it('says so when the worker fails after the empty map has loaded, and not for an error once the shapes are drawn', () => {
  show();
  act(() => library.tell('load'));
  expect(message()).toBe('');
  act(() => library.tell('error', error));
  expect(message()).toContain('The map could not be drawn in this browser.');

  act(() => root.unmount());
  root = createRoot(document.body.appendChild(document.createElement('div')));
  show();
  act(() => library.tell('load'));
  act(() => library.tell('idle'));
  act(() => library.tell('error', error));
  expect(message()).toBe('');
});
