import type { FeatureCollection } from 'geojson';
import type { Map as MapLibreMap } from 'maplibre-gl';
import type { Shapes } from '../shapes.ts';
import { COUNTED, type Detail } from './detail.ts';
import type { Pictures } from './pictures.ts';

/** What the map is drawn on: plain colours, or satellite pictures. */
export type Ground = 'plain' | 'satellite';

interface Line {
  colour: string;
  width: number;
}

interface Look {
  outside: string;
  hover: string;
  selected: string;
  selectedLine: Line;
  /** Borders of the level drawn, then of the level above it, and so on: the larger the area, the stronger its line. */
  borders: [Line, Line, Line];
  tehsils: Line;
  international: Line;
  control: Line;
  /** Lies under the line of control, and hides the solid outlines there. */
  casing: Line;
}

const LOOKS: Record<Ground, Look> = {
  plain: {
    outside: '#e6eaed',
    hover: '#e6f0f8',
    selected: '#dbe9f5',
    selectedLine: { colour: '#14557f', width: 2.8 },
    borders: [
      { colour: '#8b969e', width: 1 },
      { colour: '#69757e', width: 1.6 },
      { colour: '#4f5b64', width: 2.2 },
    ],
    tehsils: { colour: '#b0b9bf', width: 0.9 },
    international: { colour: '#3f4a53', width: 1.8 },
    control: { colour: '#3f4a53', width: 1.6 },
    casing: { colour: '#ffffff', width: 4 },
  },
  satellite: {
    outside: '#10181d',
    hover: 'rgba(127, 214, 255, 0.32)',
    selected: 'rgba(127, 214, 255, 0.2)',
    selectedLine: { colour: '#7fd6ff', width: 3.2 },
    borders: [
      { colour: '#f1f4f6', width: 1.3 },
      { colour: '#ffffff', width: 1.9 },
      { colour: '#ffffff', width: 2.7 },
    ],
    tehsils: { colour: '#e3e8eb', width: 1 },
    international: { colour: '#ffffff', width: 2.4 },
    control: { colour: '#ffffff', width: 2 },
    casing: { colour: '#10181d', width: 4.4 },
  },
};

const LAND = '#fdfcf9';
/** Over the neighbours, so that the country stands out from them. */
const VEIL = 'rgba(8, 14, 18, 0.5)';
/** How bright the pictures are, where 1 is as they were made: a little less, so that what is drawn on them stands out. */
const BRIGHTNESS = 0.9;
/** The dark edge of the light lines on pictures, for snow and sand. */
const EDGE = { colour: '#0b1013', opacity: 0.8, room: 2.8 };
const LEVELS: Detail[] = [1, 2, 3, 4];

export const EMPTY = { type: 'FeatureCollection', features: [] } as const;

export const baseStyle = {
  version: 8 as const,
  sources: {},
  layers: [{ id: 'outside', type: 'background' as const, paint: { 'background-color': LOOKS.plain.outside } }],
};

type Colour = [red: number, green: number, blue: number, alpha: number];

function hatch(stripe: Colour, between: Colour): ImageData {
  const size = 16;
  const image = new ImageData(size, size);
  for (let y = 0; y < size; y++) {
    for (let x = 0; x < size; x++) {
      image.data.set((x + y) % 8 < 2 ? stripe : between, (y * size + x) * 4);
    }
  }
  return image;
}

const edgeOf = (line: string) => `${line}-edge`;

function addEdge(map: MapLibreMap, line: string, source: string): void {
  map.addLayer({
    id: edgeOf(line),
    type: 'line',
    source,
    layout: { 'line-join': 'round' },
    paint: { 'line-color': EDGE.colour, 'line-opacity': 0, 'line-blur': 1 },
  });
}

export function addLayers(map: MapLibreMap, shapes: Shapes): void {
  map.addImage('hatch', hatch([120, 129, 137, 255], [253, 252, 249, 255]), { pixelRatio: 2 });
  map.addImage('hatch-satellite', hatch([240, 243, 245, 240], [16, 24, 29, 160]), { pixelRatio: 2 });
  const sources = [shapes.provinces, shapes.divisions, shapes.districts, EMPTY] as const;
  sources.forEach((data, i) => map.addSource(`level-${i + 1}`, { type: 'geojson', data: data as FeatureCollection }));
  map.addSource('selected', { type: 'geojson', data: { ...EMPTY, features: [] } });
  map.addSource('kashmir', { type: 'geojson', data: shapes.kashmir });
  map.addSource('lines', { type: 'geojson', data: shapes.lines });

  map.addLayer({ id: 'land', type: 'fill', source: 'level-1', paint: { 'fill-color': LAND } });
  // These two need their paint from the start: a change of it fades, and without any a layer is black.
  // `MapView` tints the chosen area where none of its parts are drawn.
  map.addLayer({ id: 'selected-fill', type: 'fill', source: 'selected', paint: { 'fill-color': LOOKS.plain.selected, 'fill-opacity': 0 } });
  // One invisible fill per level says which area the pointer is over.
  for (const level of LEVELS) {
    map.addLayer({
      id: `fill-${level}`,
      type: 'fill',
      source: `level-${level}`,
      layout: { visibility: 'none' },
      paint: { 'fill-opacity': 0 },
    });
  }
  for (const level of [...LEVELS].reverse()) addEdge(map, `line-${level}`, `level-${level}`);
  for (const level of [...LEVELS].reverse()) {
    map.addLayer({
      id: `line-${level}`,
      type: 'line',
      source: `level-${level}`,
      layout: { 'line-join': 'round' },
      paint: { 'line-opacity': level === 1 ? 1 : 0 },
    });
  }
  addEdge(map, 'selected-line', 'selected');
  // A change of pattern wouldn't fade and would flash, so each ground has its own hatching.
  map.addLayer({ id: 'kashmir-fill', type: 'fill', source: 'kashmir', paint: { 'fill-pattern': 'hatch' } });
  map.addLayer({ id: 'kashmir-pictured', type: 'fill', source: 'kashmir', paint: { 'fill-pattern': 'hatch-satellite', 'fill-opacity': 0 } });
  map.addLayer({ id: 'selected-line', type: 'line', source: 'selected' });
  map.addLayer({
    id: 'international',
    type: 'line',
    source: 'lines',
    filter: ['==', ['get', 'kind'], 'international'],
  });
  // Covers the solid outlines underneath, so that the dashes stay dashes.
  map.addLayer({
    id: 'control-casing',
    type: 'line',
    source: 'lines',
    filter: ['==', ['get', 'kind'], 'control'],
  });
  map.addLayer({
    id: 'control',
    type: 'line',
    source: 'lines',
    filter: ['==', ['get', 'kind'], 'control'],
    paint: { 'line-dasharray': [3, 2] },
  });
  drawGround(map, 'plain');
}

/** Adds the pictures and the veil under everything else, unseen: `drawGround` shows them. */
export function addPictures(map: MapLibreMap, { tiles, outside }: Pictures): void {
  for (const [name, of] of Object.entries(tiles)) {
    const id = `pictures-${name}`;
    map.addSource(id, { type: 'raster', tileSize: 512, tiles: [`${location.origin}/satellite/v1/${name}/{z}/{x}/{y}.webp`], ...of });
    map.addLayer({ id, type: 'raster', source: id, paint: { 'raster-opacity': 0, 'raster-brightness-max': BRIGHTNESS } }, 'land');
  }
  map.addSource('veil', { type: 'geojson', data: outside });
  map.addLayer({ id: 'veil', type: 'fill', source: 'veil', paint: { 'fill-color': VEIL, 'fill-opacity': 0 } }, 'land');
}

export const isPicture = (source: unknown) => typeof source === 'string' && source.startsWith('pictures-');

const pictureLayers = (map: MapLibreMap) => map.getLayersOrder().filter(isPicture);

/** Pictures that aren't shown aren't loaded either, unless they are about to be. */
export const loadPictures = (map: MapLibreMap, wanted: boolean) =>
  pictureLayers(map).forEach((id) => map.setLayoutProperty(id, 'visibility', wanted ? 'visible' : 'none'));

function drawLine(map: MapLibreMap, layer: string, { colour, width }: Line): void {
  map.setPaintProperty(layer, 'line-color', colour);
  map.setPaintProperty(layer, 'line-width', width);
}

function drawEdge(map: MapLibreMap, line: string, { width }: Line, shown: boolean): void {
  map.setPaintProperty(edgeOf(line), 'line-width', width + EDGE.room);
  map.setPaintProperty(edgeOf(line), 'line-opacity', shown ? EDGE.opacity : 0);
}

/** Changes everything but the borders between areas, which `drawDetail` draws. */
export function drawGround(map: MapLibreMap, ground: Ground): void {
  const look = LOOKS[ground];
  const pictured = ground === 'satellite' ? 1 : 0;
  map.setPaintProperty('outside', 'background-color', look.outside);
  for (const id of pictureLayers(map)) map.setPaintProperty(id, 'raster-opacity', pictured);
  if (map.getLayer('veil')) map.setPaintProperty('veil', 'fill-opacity', pictured);
  map.setPaintProperty('land', 'fill-opacity', 1 - pictured);
  map.setPaintProperty('selected-fill', 'fill-color', look.selected);
  for (const level of LEVELS) map.setPaintProperty(`fill-${level}`, 'fill-color', look.hover);
  map.setPaintProperty('kashmir-fill', 'fill-opacity', 1 - pictured);
  map.setPaintProperty('kashmir-pictured', 'fill-opacity', pictured);
  drawLine(map, 'selected-line', look.selectedLine);
  drawEdge(map, 'selected-line', look.selectedLine, ground === 'satellite');
  drawLine(map, 'international', look.international);
  drawLine(map, 'control-casing', look.casing);
  drawLine(map, 'control', look.control);
}

/** Draws the borders of a level and those above it; the change fades. */
export function drawDetail(map: MapLibreMap, detail: Detail, ground: Ground): void {
  const { borders, tehsils } = LOOKS[ground];
  for (const level of LEVELS) {
    const counted = Math.min(detail, COUNTED);
    map.setPaintProperty(`line-${level}`, 'line-opacity', level <= detail ? 1 : 0);
    const border = level > COUNTED ? tehsils : borders[Math.max(0, counted - level)]!;
    drawLine(map, `line-${level}`, border);
    drawEdge(map, `line-${level}`, border, ground === 'satellite' && level <= detail);
    // With tehsils drawn, districts still answer the pointer until the tehsils have loaded.
    const answers = level === detail || (detail === 4 && level === COUNTED);
    map.setLayoutProperty(`fill-${level}`, 'visibility', answers ? 'visible' : 'none');
  }
}

export const pointerLayers = (detail: Detail) =>
  detail === 4 ? ['kashmir-fill', 'fill-4', `fill-${COUNTED}`] : ['kashmir-fill', `fill-${detail}`];

/** Lights up the shapes with these ids. Islamabad is one area with a shape at each level. */
export function highlight(map: MapLibreMap, ids: string[]): void {
  for (const level of LEVELS) {
    map.setPaintProperty(`fill-${level}`, 'fill-opacity', ['case', ['in', ['get', 'id'], ['literal', ids]], 1, 0]);
  }
}
