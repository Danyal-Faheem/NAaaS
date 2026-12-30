// @vitest-environment happy-dom
// The switch for the satellite pictures, over a stand-in for the map's library that keeps what it is given.
import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { contains, polygonsOf } from '../src/geometry.ts';
import { en } from '../src/i18n/en.ts';
import type { Shapes } from '../src/shapes.ts';
import outside from '../public/geo/v2/outside.geojson?raw';
import { meta } from './fixtures.ts';
import { shapes, tree } from './view.ts';

type Listener = (data?: object) => void;
const library = vi.hoisted(() => ({
  tell: (_event: string, _data?: object) => {},
  layers: [] as string[],
  sources: {} as Record<string, any>,
  paint: {} as Record<string, any>,
  layout: {} as Record<string, any>,
  /** The paint that each layer was added with. */
  first: {} as Record<string, any>,
}));
vi.mock('maplibre-gl', () => ({
  setWorkerUrl: () => {},
  NavigationControl: class {},
  Map: class {
    constructor() {
      const told = new Map<string, Set<Listener>>();
      const on = (event: string, listener: Listener) => void told.set(event, (told.get(event) ?? new Set()).add(listener));
      const off = (event: string, listener: Listener) => void told.get(event)?.delete(listener);
      library.tell = (event, data) => [...(told.get(event) ?? [])].forEach((listener) => listener(data));
      Object.assign(library, { layers: ['outside'], sources: {}, paint: {}, layout: {} });
      const canvas = document.body.appendChild(document.createElement('div'));
      const known: Record<string, unknown> = {
        on, once: on, off, _locale: {}, getCanvas: () => canvas, getCanvasContainer: () => canvas, getContainer: () => canvas,
        touchZoomRotate: { disableRotation() {} }, keyboard: { disableRotation() {} },
        cooperativeGestures: { enable() {}, disable() {}, isEnabled: () => false },
        getZoom: () => 5, getMinZoom: () => 4, getCenter: () => ({ lng: 70, lat: 30 }), project: () => ({ x: 0, y: 0 }),
        hasControl: () => false, isMoving: () => false, cameraForBounds: () => ({ center: { lng: 70, lat: 30 }, zoom: 5 }),
        addSource: (id: string, source: object) => (library.sources[id] = { ...source, setData() {} }),
        getSource: (id: string) => library.sources[id],
        addLayer({ id, paint }: { id: string; paint?: object }, before?: string) {
          library.layers.splice(before ? library.layers.indexOf(before) : library.layers.length, 0, id);
          library.paint[id] = { ...paint };
          library.first[id] = { ...paint };
        },
        getLayer: (id: string) => library.layers.includes(id) || undefined,
        getLayersOrder: () => [...library.layers],
        setPaintProperty: (id: string, name: string, value: unknown) => ((library.paint[id] ??= {})[name] = value),
        setLayoutProperty: (id: string, name: string, value: unknown) => ((library.layout[id] ??= {})[name] = value),
      };
      return new Proxy(this, { get: (_, name: string) => known[name] ?? (() => {}) });
    }
  },
}));
vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
vi.stubGlobal('ImageData', class { data = new Uint8ClampedArray(16 * 16 * 4); });
Object.defineProperty(document, 'fonts', { value: { load: async () => [] } });

const { MapView } = await import('../src/map/MapView.tsx');

const TILES = {
  wide: { minzoom: 2, maxzoom: 6, bounds: [16, 0, 124, 55] },
  near: { minzoom: 7, maxzoom: 9, bounds: [59, 22, 81, 38] },
};
const none = { type: 'FeatureCollection' as const, features: [] };
const given = { provinces: none, divisions: none, districts: none, kashmir: none, lines: none, byId: shapes, interior: new Map(), countryBounds: [60, 23, 78, 37] } as unknown as Shapes;

let root: Root;
let there: boolean;
const asked: string[] = [];
beforeEach(() => {
  vi.useFakeTimers();
  vi.spyOn(console, 'error').mockImplementation(() => {});
  localStorage.clear();
  there = true;
  asked.length = 0;
  vi.stubGlobal('fetch', async (url: string) => {
    asked.push(url);
    if (!there) return new Response('not found', { status: 404 });
    return new Response(url.endsWith('tiles.json') ? JSON.stringify(TILES) : outside);
  });
});
afterEach(() => {
  act(() => root.unmount());
  document.body.replaceChildren();
  vi.useRealTimers();
});

const settle = () => act(async () => void (await vi.advanceTimersByTimeAsync(1)));
async function open() {
  root = createRoot(document.body.appendChild(document.createElement('div')));
  act(() =>
    root.render(
      <MapView tree={tree} shapes={given} selected={null} visit={0} tallies={null} eventTypes={meta.event_types} languages={['en']} onSelect={() => {}} onView={() => {}} />,
    ),
  );
  act(() => library.tell('load'));
  await settle();
}
const button = () => document.querySelector<HTMLButtonElement>('.map-ground')!;
const pressed = () => button().getAttribute('aria-pressed');
const ground = () => document.querySelector('.map')!.getAttribute('data-ground');
const line = () => document.querySelector('.map-line')!.textContent;
async function press() {
  act(() => button().click());
  await settle();
}
function arrive() {
  act(() => library.tell('sourcedata', { sourceId: 'pictures-wide', tile: { state: 'loaded' } }));
  act(() => library.tell('idle'));
}

it('starts plain and asks for no picture', async () => {
  await open();
  expect([ground(), pressed(), button().getAttribute('aria-label')]).toEqual(['plain', 'false', en.map.satellite]);
  expect(asked).toEqual([]);
  expect(library.layers.filter((id) => id.startsWith('pictures-'))).toEqual([]);
});

it('adds no filled area without its paint, or it would be black for a moment', async () => {
  await open();
  expect(library.first['kashmir-fill']['fill-pattern']).toBe('hatch');
  expect(library.first['kashmir-pictured']).toEqual({ 'fill-pattern': 'hatch-satellite', 'fill-opacity': 0 });
  expect(library.first['selected-fill']['fill-color']).toBe(library.paint['selected-fill']['fill-color']);
});

it('stays plain until the pictures are there, then draws everything for them, and goes back', async () => {
  await open();
  const plain = structuredClone(library.paint);
  await press();
  expect([ground(), pressed()]).toEqual(['plain', 'true']);
  expect(library.layers.slice(0, 5)).toEqual(['outside', 'pictures-wide', 'pictures-near', 'veil', 'land']);
  expect(library.sources['pictures-near']).toMatchObject({ ...TILES.near, tiles: [`${location.origin}/satellite/v1/near/{z}/{x}/{y}.webp`] });
  expect(library.paint['pictures-wide']['raster-opacity']).toBe(0);
  act(() => library.tell('idle')); // the plain map alone
  expect(ground()).toBe('plain');

  arrive();
  expect(ground()).toBe('satellite');
  expect([library.paint['pictures-wide']['raster-opacity'], library.paint['veil']['fill-opacity'], library.paint['land']['fill-opacity']]).toEqual([1, 1, 0]);
  // Only opacities change over the hatched area, since they fade: a new pattern would be there at once and flash.
  const hatchings = () => ['kashmir-fill', 'kashmir-pictured'].map((id) => [library.paint[id]['fill-pattern'], library.paint[id]['fill-opacity']]);
  expect(hatchings()).toEqual([['hatch', 0], ['hatch-satellite', 1]]);

  await press();
  expect([ground(), pressed()]).toEqual(['plain', 'false']);
  expect(library.layout['pictures-wide']?.visibility).not.toBe('none'); // until the plain ground has covered them
  act(() => void vi.advanceTimersByTime(400));
  expect(library.layout['pictures-wide'].visibility).toBe('none');
  expect(library.paint).toMatchObject(plain);
  expect(hatchings()).toEqual([['hatch', 1], ['hatch-satellite', 0]]);

  await press();
  act(() => library.tell('idle'));
  expect(ground()).toBe('satellite');
  expect(asked).toHaveLength(2); // once each, not again
});

it('knows of pictures that came just before the switch was turned off', async () => {
  await open();
  await press();
  act(() => library.tell('sourcedata', { sourceId: 'pictures-wide', tile: { state: 'loaded' } }));
  await press();
  await press(); // the map has them already, and doesn't tell again
  act(() => library.tell('idle'));
  expect(ground()).toBe('satellite');
});

/** The WCAG contrast of two greys or colours, each red, green and blue from 0 to 255. */
function contrast(a: number[], b: number[]): number {
  const light = (rgb: number[]) => {
    const [r, g, b] = rgb.map((v) => (v / 255 <= 0.04045 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4)) as [number, number, number];
    return 0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05;
  };
  return Math.max(light(a), light(b)) / Math.min(light(a), light(b));
}
const rgb = (hex: string) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));

it('draws light lines with an edge that sets them off even from snow', async () => {
  await open();
  await press();
  arrive();
  const snow = 255 * library.paint['pictures-near']['raster-brightness-max'];
  for (const line of ['line-1', 'line-2', 'line-3', 'line-4', 'selected-line']) {
    const edge = library.paint[`${line}-edge`];
    const colour = rgb(library.paint[line]['line-color']);
    // `drawDetail` shows the edges of the levels drawn; all have the same strength.
    const strength = library.paint['selected-line-edge']['line-opacity'];
    const beside = rgb(edge['line-color']).map((v) => v * strength + snow * (1 - strength));
    expect(contrast(colour, beside), line).toBeGreaterThan(3);
    expect(edge['line-width'], line).toBeGreaterThan(library.paint[line]['line-width'] + 2);
  }
  expect(contrast(rgb(library.paint['control']['line-color']), rgb(library.paint['control-casing']['line-color']))).toBeGreaterThan(3);
});

it('remembers the choice in this browser, not in the address', async () => {
  const address = location.href;
  await open();
  await press();
  arrive();
  act(() => root.unmount());
  document.body.replaceChildren();
  await open();
  expect([ground(), pressed()]).toEqual(['plain', 'true']);
  arrive();
  expect(ground()).toBe('satellite');
  expect(location.href).toBe(address);
  await press();
  act(() => root.unmount());
  document.body.replaceChildren();
  await open();
  expect(pressed()).toBe('false');
});

it('stays plain and says so where there are no pictures, and can be tried again', async () => {
  there = false;
  await open();
  await press();
  expect([ground(), pressed(), line()]).toEqual(['plain', 'false', en.map.noPictures]);
  act(() => library.tell('movestart', {}));
  expect(line()).not.toContain(en.map.noPictures);
  there = true;
  await press();
  arrive();
  expect(ground()).toBe('satellite');
});

it('says nothing about pictures that a choice from an earlier visit asks for in vain', async () => {
  localStorage.setItem('naaas-ground', 'satellite');
  there = false;
  await open();
  expect([ground(), pressed()]).toEqual(['plain', 'false']);
  expect(line()).not.toContain(en.map.noPictures);
  expect(localStorage.getItem('naaas-ground')).toBe('satellite');
});

it('gives up on pictures that never come, and shows those that did when some are missing', async () => {
  await open();
  await press();
  await act(async () => void (await vi.advanceTimersByTimeAsync(16_000)));
  expect([ground(), pressed()]).toEqual(['plain', 'false']);
  await press();
  act(() => library.tell('idle'));
  expect(ground()).toBe('plain');
  act(() => library.tell('sourcedata', { sourceId: 'pictures-near', tile: { state: 'loaded' } }));
  await act(async () => void (await vi.advanceTimersByTimeAsync(16_000)));
  expect(ground()).toBe('satellite');
});

it('keeps the map when a picture fails before the shapes are drawn', async () => {
  localStorage.setItem('naaas-ground', 'satellite');
  await open();
  act(() => library.tell('error', { error: new Error('tile'), sourceId: 'pictures-wide' }));
  expect(document.querySelector('.map-fallback')).toBeNull();
});

it('veils the neighbours, but neither the country nor the hatched area', () => {
  const polygons = (JSON.parse(outside) as { features: { geometry: Parameters<typeof polygonsOf>[0] }[] }).features.flatMap((f) => polygonsOf(f.geometry));
  const veiled = (lon: number, lat: number) => polygons.some((polygon) => contains(lon, lat, polygon));
  expect([veiled(69.17, 34.53), veiled(77.2, 28.6), veiled(65, 24)], 'Kabul, Delhi, the sea').toEqual([true, true, true]);
  expect([veiled(74.34, 31.55), veiled(67, 30.2), veiled(74.3, 35.9)], 'Lahore, Quetta, Gilgit').toEqual([false, false, false]);
  expect([veiled(74.8, 34.08), veiled(77.58, 34.16)], 'Srinagar, Leh').toEqual([false, false]);
});
