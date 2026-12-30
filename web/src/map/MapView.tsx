import 'maplibre-gl/dist/maplibre-gl.css';
import type { FeatureCollection, Position } from 'geojson';
import {
  Map as MapLibreMap,
  NavigationControl,
  setWorkerUrl,
  type GeoJSONSource,
  type MapMouseEvent,
  type PointLike,
} from 'maplibre-gl';
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import { Fragment, useEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import type { Area, Lang, Named, Part } from '../api-types.ts';
import { areaLabel, canonical, childrenOf, hasTehsils, NONE, shownFrom, type AreaTree } from '../areas.ts';
import { EventSymbol } from '../components/EventSymbol.tsx';
import { leading, mostReported } from '../events.ts';
import { boundsOf, contains, polygonsOf, type Bounds, type Point } from '../geometry.ts';
import { AreaLabel, Data, Fill, Name, useText } from '../i18n/Fill.tsx';
import { format, formatCount, isArabic, LANGUAGES, nameLang, nameOf, plural, styleOf, tallyText } from '../i18n/text.ts';
import type { Shapes } from '../shapes.ts';
import { reducedMotion } from '../page.tsx';
import { useTehsils } from '../useData.ts';
import {
  areasAt,
  COUNTED,
  detailFor,
  detailInside,
  kmPerPixel,
  nameAt,
  targetAt,
  tehsilLine,
  type Detail,
} from './detail.ts';
import { useFocusKept } from './focus.ts';
import { areasListed, areasSeen, hasLeft, isVisible } from './inview.ts';
import { leaderEnd, type Box, type Size } from './layout.ts';
import { MapFrame } from './MapFrame.tsx';
import { useGround } from './pictures.ts';
import { circlesIn, namesIn, namesInTransit, ringsIn, type Camera, type Circle, type Ring, type Written } from './scene.ts';
import { addLayers, baseStyle, drawDetail, drawGround, EMPTY, highlight, isPicture, pointerLayers } from './style.ts';

setWorkerUrl(workerUrl);

export interface Props {
  tree: AreaTree;
  shapes: Shapes;
  selected: Area | null;
  /** Changes when the user asks for the selected area again, to bring it back into view. */
  visit: number;
  /** What the map shows at first, if not the selected area or the country. */
  start?: Bounds | null;
  /** Every area's counts, by id; null while there are none to show. */
  tallies: Map<string, Part> | null;
  eventTypes: Named[];
  /** What the news asked for is written in, which decides the tehsils that can have counts. */
  languages: Lang[];
  /** Null for the whole country. */
  onSelect: (id: string | null) => void;
  /**
   * Told once the map has stopped: the areas in view, null for all of the chosen area or the country. `left` when the
   * reader has moved away from the chosen area, which is then no longer chosen. `at` is what the map shows, above the
   * legend of a narrow one, and null for a view that the page chose.
   */
  onView: (areas: string[] | null, left: boolean, at: Bounds | null) => void;
}

type Hover = { x: number; y: number } & ({ kind: 'area'; id: string } | { kind: 'kashmir' });

interface Tooltip {
  title: ReactNode;
  /** In the English portal. */
  urdu?: string;
  lines: ReactNode[];
  events?: ReturnType<typeof mostReported>;
}

/** Each name with its distance from its circle, which it keeps while the map moves. */
type Names = Map<string, { label: Written; dx: number; dy: number }>;

/** Where names were last placed, and for which view. */
interface Settled {
  basis: unknown[];
  frame: number;
  zoom: number;
  centre: Point;
  names: Names;
  rings: Ring[];
  /** The tehsils in view that are on offer. */
  tehsils: Area[];
  /** The area in the middle of the map, if its circle is out of view. */
  here: Area | null;
}

/** The corner that the buttons take, which are larger for a finger. */
const BUTTONS = (size: Size): Box => {
  const [width, height] = matchMedia('(pointer: coarse)').matches ? [55, 194] : [44, 148];
  return { x: size.width - width, y: 0, width, height };
};
/** Where "Share" lies over the map on a short phone, in portals that read from the right (styles.css). */
const SHARE = (): Box[] =>
  document.documentElement.dir === 'rtl' && matchMedia('(max-width: 899px) and (max-height: 760px)').matches
    ? [{ x: 8, y: 9, width: 44, height: 44 }]
    : [];
/** How far past the country's edges the map can be dragged, in degrees. More sideways, or a wide map can't show it all. */
const MARGIN = { x: 40, y: 14 };
/** A second click within this time makes a double click, which zooms and chooses nothing. */
const DOUBLE_CLICK = 260;
const CLOSEST = 12;
/** How close the map goes to a chosen area by itself, so that its neighbours stay in view. */
const CLOSE = 9.5;
/** Of a district's tehsils, how many its tooltip names. */
const NAMED = 4;
/** How long the map must be still before the list follows it. */
const STILL = 300;

/** Of the names on the map, as in .marker-label. Naskh, since Nastaliq needs lines about twice as tall. */
const FAMILY = "'Noto Naskh Arabic', system-ui, sans-serif";
const sizeOf = (text: string) => (isArabic(text) ? 15 : 12.5);
const measure = document.createElement('canvas').getContext('2d');
function textWidth(text: string, weight = 400): number {
  if (!measure) return text.length * 7;
  measure.font = `${weight} ${sizeOf(text)}px ${FAMILY}`;
  return Math.ceil(measure.measureText(text).width) + 6;
}

/** Sent along with the app's own camera moves; any other move is the user's. */
const OWN_MOVE = { ownMove: true };

const same = (a: unknown[], b: unknown[]) => a.length === b.length && a.every((value, i) => value === b[i]);

/** The names to draw now. While the map moves, any that would cross the hatching or something else are left out. */
function namesNow(
  names: Names | undefined,
  moving: boolean,
  camera: Camera,
  circles: Pick<Circle, 'area' | 'x' | 'y' | 'radius'>[],
  tehsilAt: Map<string, Point>,
  kashmir: Position[][][],
): Names {
  if (!names || !moving) return names ?? new Map();
  const at = new Map<string, Point>([...tehsilAt, ...circles.map((c) => [c.area.id, [c.x, c.y]] as [string, Point])]);
  const boxes = new Map<string, Box>();
  for (const [id, { label, dx, dy }] of names) {
    const point = at.get(id);
    if (point) boxes.set(id, { x: point[0] + dx, y: point[1] + dy, width: label.width, height: label.height });
  }
  const clear = namesInTransit(camera, circles, boxes, kashmir);
  return new Map([...names].filter(([id]) => clear.has(id)));
}

export function MapView({ tree, shapes, selected, visit, start = null, tallies, eventTypes, languages, onSelect, onView }: Props) {
  const { ui, t } = useText();
  const container = useRef<HTMLDivElement>(null);
  const legend = useRef<HTMLUListElement>(null);
  const [map, setMap] = useState<MapLibreMap | null>(null);
  const [failed, setFailed] = useState(false);
  const [size, setSize] = useState<Size>({ width: 0, height: 0 });
  /** Where the legend lies on the map, or below a narrow one. */
  const [legendBox, setLegendBox] = useState<Box | null>(null);
  /** How much of the map's lower edge the strip on a narrow map covers. */
  const [foot, setFoot] = useState(0);
  const [frame, setFrame] = useState(0);
  const [moving, setMoving] = useState(false);
  const [detail, setDetail] = useState<Detail>(1);
  const [hover, setHover] = useState<Hover | null>(null);
  /** The view that shows the selected area, which always shows its parts too, however large it is. */
  const opened = useRef<{ zoom: number; detail: Detail } | null>(null);
  const movedByUser = useRef(false);
  /** The view that the page was opened with, until an area is chosen. */
  const given = useRef(start);
  /** The reader has moved the map since `onView` was last told. Resizing it is no such move. */
  const readerMoved = useRef(false);
  /** The app is setting the camera, which can end other moves and start some that don't say whose they are. */
  const adjusting = useRef(false);
  const settled = useRef<Settled | null>(null);
  /** Counts the fonts that arrive, since names have to be measured again in them. */
  const [fonts, setFonts] = useState(0);
  const { ground, wanted, failed: noPictures, toggle } = useGround(map);

  const tehsils = useTehsils(detail >= COUNTED || selected?.level === 4);
  const shapeOf = (id: string) => shapes.byId.get(id) ?? tehsils?.byId.get(id);
  const on = useMemo(() => hasTehsils(tree), [tree]);
  const targetOf = (id: string) => targetAt(tree, tallies, id, tehsils?.byId.get(id)?.properties.parent);
  const choose = (id: string) => onSelect(targetOf(id));
  const latest = useRef({ choose, detail, foot, onView });
  latest.current = { choose, detail, foot, onView };

  useEffect(() => {
    let created: MapLibreMap;
    let loaded = false;
    const [west, south, east, north] = shapes.countryBounds;
    try {
      created = new MapLibreMap({
        container: container.current!,
        style: baseStyle,
        bounds: shapes.countryBounds,
        fitBoundsOptions: { padding: 24 },
        maxBounds: [west - MARGIN.x, south - MARGIN.y, east + MARGIN.x, north + MARGIN.y],
        // The observer below tells the map its size, and marks that as the app's own move.
        trackResize: false,
        attributionControl: false,
        dragRotate: false,
        pitchWithRotate: false,
        touchPitch: false,
        renderWorldCopies: false,
        fadeDuration: 0,
        maxZoom: CLOSEST,
      });
    } catch {
      setFailed(true);
      return;
    }
    created.touchZoomRotate.disableRotation();
    created.keyboard.disableRotation();

    created.on('load', () => {
      addLayers(created, shapes);
      created.once('idle', () => {
        loaded = true; // only now: its worker makes the shapes, and `load` comes before they are there
      });
      setMap(created);
    });
    created.on('error', ({ error, ...event }) => {
      console.error(error); // MapLibre does so itself only where nobody listens
      if (!loaded && !('sourceId' in event && isPicture(event.sourceId))) setFailed(true); // its worker, for one: the land would stay grey without a word
    });
    let choosing = 0;
    const forget = () => {
      window.clearTimeout(choosing);
      choosing = 0;
    };
    created.on('movestart', (event) => {
      forget(); // a double tap: it zooms, and its second tap makes no click
      if (!('ownMove' in event) && !adjusting.current) movedByUser.current = readerMoved.current = true;
      setMoving(true);
      setHover(null);
    });
    created.on('move', () => setFrame((n) => n + 1));
    created.on('resize', () => setFrame((n) => n + 1));
    created.on('moveend', (event) => {
      setMoving(false);
      if ('ownMove' in event || adjusting.current) return;
      // Zoomed right out there is room for the whole country, so bring back what slid off the edge.
      const centre = created.project([(west + east) / 2, (south + north) / 2]);
      const { clientWidth, clientHeight } = created.getContainer();
      const off = Math.hypot(centre.x - clientWidth / 2, centre.y - (clientHeight - latest.current.foot) / 2);
      if (created.getZoom() < created.getMinZoom() + 0.15 && off > 8) {
        const center: [number, number] = [(west + east) / 2, (south + north) / 2];
        created.easeTo({ center, offset: [0, -latest.current.foot / 2], duration: reducedMotion() ? 0 : 300 }, OWN_MOVE);
      }
    });

    // The circles lie inside the map's own container, so that scrolling and dragging work over them too. What they
    // do when pointed at or clicked is theirs, not the land's underneath.
    const onLand = (event: MapMouseEvent) => event.originalEvent.target === created.getCanvas();
    const featureAt = (point: PointLike) =>
      created.getLayer('control')
        ? created.queryRenderedFeatures(point, { layers: pointerLayers(latest.current.detail) })[0]
        : undefined;
    created.on('mousemove', (event) => {
      if (created.isMoving() || !onLand(event)) return;
      const feature = featureAt(event.point);
      const { x, y } = event.point;
      created.getCanvas().style.cursor = feature && feature.layer.id !== 'kashmir-fill' ? 'pointer' : '';
      if (!feature) setHover(null);
      else if (feature.layer.id === 'kashmir-fill') setHover({ kind: 'kashmir', x, y });
      else setHover({ kind: 'area', id: String(feature.properties.id), x, y });
    });
    created.on('mouseout', () => setHover(null));
    created.on('dblclick', (event) => {
      forget();
      if (!onLand(event)) event.preventDefault();
    });
    created.on('click', (event) => {
      if (!onLand(event)) return;
      forget();
      const feature = featureAt(event.point);
      if (!feature || feature.layer.id === 'kashmir-fill') return;
      const id = String(feature.properties.id);
      choosing = window.setTimeout(() => {
        choosing = 0;
        latest.current.choose(id);
      }, DOUBLE_CLICK);
    });

    // MapLibre misses the end of a drag that is let go of outside the map, and goes on moving until the mouse does.
    const letGo = ({ target, button, clientX, clientY }: MouseEvent) => {
      if (!created.isMoving() || created.getCanvasContainer().contains(target as Node)) return;
      created.getCanvasContainer().dispatchEvent(new MouseEvent('mouseup', { button, clientX, clientY }));
    };
    document.addEventListener('mouseup', letGo);

    const observer = new ResizeObserver(([entry]) => {
      if (!entry) return;
      const { width, height } = entry.contentRect;
      created.resize(OWN_MOVE);
      setSize({ width, height });
    });
    observer.observe(container.current!);

    return () => {
      forget();
      document.removeEventListener('mouseup', letGo);
      observer.disconnect();
      setMap(null);
      created.remove();
    };
  }, [shapes]);

  // Where the page scrolls, one finger or the wheel alone scrolls it over the map too. A tablet can be turned.
  useEffect(() => {
    if (!map) return;
    const narrow = matchMedia('(max-width: 899px)');
    const set = () => (narrow.matches ? map.cooperativeGestures.enable() : map.cooperativeGestures.disable());
    set();
    narrow.addEventListener('change', set);
    return () => narrow.removeEventListener('change', set);
  }, [map]);

  useEffect(() => {
    if (!hover) return;
    const close = (event: KeyboardEvent) => event.key === 'Escape' && setHover(null);
    document.addEventListener('keydown', close);
    return () => document.removeEventListener('keydown', close);
  }, [hover]);

  // MapLibre reads its texts when it makes a control or hint, so those are made again for another language. The map
  // itself stays, and with it the view the reader has moved to.
  useEffect(() => {
    if (!map) return;
    Object.assign(map._locale, t.maplibre);
    if (map.cooperativeGestures.isEnabled()) {
      map.cooperativeGestures.disable();
      map.cooperativeGestures.enable();
    }
    map.getCanvas().setAttribute('aria-label', t.map.canvas);
    const zoomButtons = new NavigationControl({ showCompass: false });
    map.addControl(zoomButtons, 'top-right');
    return () => {
      if (map.hasControl(zoomButtons)) map.removeControl(zoomButtons); // a removed map has none
    };
  }, [map, t]);
  useEffect(() => {
    document.fonts.load(`600 15px ${FAMILY}`, LANGUAGES[ui].name).then(
      (loaded) => loaded.length > 0 && setFonts((n) => n + 1),
      () => {}, // the names keep the measures of the browser's own font
    );
  }, [ui]);

  useEffect(() => {
    if (!legend.current) return;
    const observer = new ResizeObserver(() => {
      if (!legend.current || !container.current) return;
      // On a narrow map it is one strip with the line, on a wide one a box of its own.
      const strip = legend.current.parentElement!.getBoundingClientRect();
      const { x, y, width, height } = strip.width ? strip : legend.current.getBoundingClientRect();
      const map = container.current.getBoundingClientRect();
      setLegendBox({ x: x - map.x, y: y - map.y, width, height });
      setFoot(strip.height);
    });
    observer.observe(legend.current);
    observer.observe(legend.current.parentElement!);
    observer.observe(container.current!);
    return () => observer.disconnect();
  }, [ui]);

  // ---- Camera: moves for a new selection, never for a change of filters or of layout once the user has moved it ----
  /** Free space around what is shown. An upright map, as on a phone, has plenty above and below, so its sides need little. */
  const side = Math.min(48, size.width * (size.height > size.width * 1.2 ? 0.03 : 0.07));
  const margin = { top: side, right: side, bottom: side + foot, left: side };
  const fitFor = (area: Area | null) => {
    const shape = area && shapeOf(area.id);
    const bounds = shape ? boundsOf([shape.geometry]) : shapes.countryBounds;
    // One that would take less than half of the map there, such as Karachi's districts, takes half of it.
    const full = map?.cameraForBounds(bounds, { padding: margin })?.zoom ?? 0;
    const options = { padding: margin, maxZoom: Math.max(CLOSE, full - 1) };
    return { bounds, options, zoom: map?.cameraForBounds(bounds, options)?.zoom };
  };
  const fit = (area: Area | null, duration: number) => {
    if (!map) return;
    const { bounds, options, zoom } = fitFor(area);
    readerMoved.current = false;
    opened.current = area && zoom !== undefined ? { zoom: zoom - 0.3, detail: detailInside(tree, area) } : null;
    if (given.current) map.fitBounds(given.current, { padding: { top: 0, right: 0, bottom: foot, left: 0 }, maxZoom: CLOSEST, duration: 0 }, OWN_MOVE);
    else map.fitBounds(bounds, { ...options, duration: reducedMotion() ? 0 : duration }, OWN_MOVE);
  };
  const shown = useRef<string | null>(null);
  /** The outline of a chosen tehsil may still be loading. The map stays where it is until then. */
  const waiting = selected !== null && !shapeOf(selected.id);
  useEffect(() => {
    if (!map || !size.width) return;
    const country = map.cameraForBounds(shapes.countryBounds, { padding: margin });
    const wanted = `${selected?.id ?? ''} ${visit}`;
    const again = shown.current === wanted;
    adjusting.current = true;
    if (country?.zoom !== undefined) map.setMinZoom(country.zoom - 0.4);
    if (!waiting && (!again || !movedByUser.current)) {
      const first = shown.current === null;
      if (!first && !again) given.current = null;
      shown.current = wanted;
      movedByUser.current = false;
      fit(selected, first || again ? 0 : 700);
    }
    adjusting.current = false;
  }, [map, shapes, selected?.id, visit, size, waiting, foot]);

  // ---- Level of detail: follows the camera ----
  const zoom = map?.getZoom() ?? 0;
  const scale = map ? kmPerPixel(zoom, map.getCenter().lat) : 1;
  const byGround = detailFor(size, scale, detail);
  const wantedDetail =
    opened.current && zoom >= opened.current.zoom - (detail >= opened.current.detail ? 0.1 : 0)
      ? (Math.max(byGround, opened.current.detail) as Detail)
      : byGround;
  useEffect(() => {
    if (map && size.width && wantedDetail !== detail) setDetail(wantedDetail);
  }, [map, size, wantedDetail, detail]);

  useEffect(() => {
    if (map) drawGround(map, ground);
  }, [map, ground]);
  useEffect(() => {
    if (map) drawDetail(map, detail, ground);
    setHover(null);
  }, [map, detail, ground]);
  useEffect(() => {
    if (map && tehsils) map.getSource<GeoJSONSource>('level-4')?.setData(tehsils.all as FeatureCollection);
  }, [map, tehsils]);
  useEffect(() => {
    if (!map) return;
    const shape = selected && shapeOf(selected.id);
    map.getSource<GeoJSONSource>('selected')?.setData({ ...EMPTY, features: shape ? [shape] : [] });
  }, [map, shapes, selected, waiting]);
  // Once an area's parts are drawn, its outline is enough.
  const tinted = selected !== null && detail < detailInside(tree, selected);
  useEffect(() => {
    if (map) map.setPaintProperty('selected-fill', 'fill-opacity', tinted ? 1 : 0);
  }, [map, tinted]);
  useEffect(() => {
    if (!map) return;
    const id = hover?.kind === 'area' ? (on ? targetOf(hover.id) : hover.id) : null;
    highlight(map, id ? [id, ...[...tree.byId.keys()].filter((other) => canonical(tree, other) === id)] : []);
  }, [map, tree, hover, tallies]);

  const keyboard = useFocusKept(() => map?.getCanvas().focus({ preventScroll: true }));

  const events = new Map(eventTypes.map((e) => [e.id, e]));
  const eventOf = (id: string) => events.get(id) ?? { id, name: id };
  const eventsOf = (area: Area) => tallies?.get(area.id)?.by_event ?? [];
  const describe = (area: Area) =>
    tallies ? tallyText(ui, tallies.get(area.id) ?? NONE) : t.countsNotLoaded;
  const reportsOf = (area: Area) => tallies?.get(area.id)?.reports ?? 0;
  /** The tehsils of a district that have Source-reports, and in words how many of its own are in none. */
  const partsOf = (district: Area) => {
    const parts = district.level === COUNTED ? childrenOf(tree, district.id).filter(reportsOf) : [];
    const rest = parts.length ? tallies!.get(district.id)!.not_specified : 0;
    return { parts: parts.sort((a, b) => reportsOf(b) - reportsOf(a)), rest: rest ? plural(t.place.rest[3], rest) : null };
  };
  const inWords = (area: Area) => {
    // For a tehsil it would say little: its counts are too small.
    const first = area.level > COUNTED ? null : leading(eventsOf(area));
    const { rest } = partsOf(area);
    const around = area.level > COUNTED ? tree.byId.get(area.parent!) : null;
    return format(first ? t.map.markerWithEvent : t.map.marker, {
      area: areaLabel(ui, area) + (around ? t.comma + areaLabel(ui, around) : ''),
      tally: describe(area) + (rest ? t.comma + rest : ''),
      event: first ? nameOf(ui, eventOf(first.id)) : '',
      n: first ? formatCount(first.reports) : '',
    });
  };

  // ---- Layout in screen space ----
  const areas = useMemo(() => areasAt(tree, detail), [tree, detail]);
  const project = (point: Position): Point => {
    const { x, y } = map!.project([point[0] ?? 0, point[1] ?? 0]);
    return [x, y];
  };
  const camera: Camera = { size, scale, project };
  const ready = map !== null && size.width > 0;
  const circles = useMemo<Circle[]>(
    () => (ready ? circlesIn(camera, detail, areas, shapes.interior, tallies, textWidth) : []),
    [ready, frame, size, detail, areas, shapes, tallies],
  );

  // Names are placed when the map stops, and again on the way whenever it has gone far enough to need others.
  const middle = map?.getCenter();
  const tehsilBorders = ready && detail === 4 && tehsils !== null;
  /** Those on offer, and the names of all but one: beside its district, which has the count, it would look empty. */
  const [offered, named] = useMemo(() => {
    const all = tehsils?.all.features ?? [];
    return [
      all.flatMap(({ geometry, properties: { id, point } }) => {
        const area = tree.byId.get(id);
        return area ? [{ area, point, geometry }] : [];
      }),
      all
        .filter(({ properties: of }) => !on || tree.byId.has(of.id) || of.name !== tree.byId.get(of.parent!)?.name)
        .map(({ properties: of }) => ({ id: of.id, point: of.point, name: nameOf(ui, of) })),
    ];
  }, [ui, tree, on, tehsils]);
  const basis = [ui, fonts, detail, tallies, named, areas, size, legendBox];
  const last = settled.current;
  const travelled = last && ready ? project(last.centre) : null;
  const near =
    travelled !== null &&
    Math.abs(zoom - last!.zoom) < 0.35 &&
    Math.hypot(travelled[0] - size.width / 2, travelled[1] - size.height / 2) < Math.min(size.width, size.height) / 3;
  const offeredIn = (view: Camera, centre: Point) => {
    const all = offered.map(({ area }) => area);
    const seen = areasSeen(view, centre, all, new Map(offered.map(({ area, point }) => [area.id, point])), tehsils!.byId);
    return all.filter(({ id }) => seen.has(id));
  };
  const kashmir = useMemo(() => shapes.kashmir.features.flatMap((f) => polygonsOf(f.geometry)), [shapes]);
  if (ready && !(last && same(last.basis, basis) && (moving ? near : last.frame === frame))) {
    const reserved = [BUTTONS(size), ...SHARE(), ...(legendBox ? [legendBox] : [])];
    const rings = tehsilBorders ? ringsIn(camera, circles, offered, tallies, kashmir) : [];
    const ringed = new Set(rings.map((r) => r.area.id));
    const others = named.filter(({ id }) => !ringed.has(id));
    const placed = namesIn(camera, detail, circles, rings, others, kashmir, reserved, textWidth, (area) =>
      nameAt(ui, tree, area, detail),
    );
    const at = new Map<string, Point>([...circles, ...rings].map((c) => [c.area.id, [c.x, c.y]]));
    for (const { id, point } of others) if (placed.has(id)) at.set(id, project(point));
    const inMiddle = areas.find((area) =>
      polygonsOf(shapes.byId.get(area.id)!.geometry).some((polygon) => contains(middle!.lng, middle!.lat, polygon)),
    );
    settled.current = {
      basis,
      frame,
      zoom,
      centre: [middle!.lng, middle!.lat],
      rings,
      tehsils: tehsilBorders ? offeredIn(camera, [middle!.lng, middle!.lat]) : [],
      here: inMiddle && !circles.some((c) => c.area.id === inMiddle.id) ? inMiddle : null,
      names: new Map(
        [...placed].map(([id, label]) => [id, { label, dx: label.x - at.get(id)![0], dy: label.y - at.get(id)![1] }]),
      ),
    };
  }
  const here = ready ? (settled.current?.here ?? null) : null;
  const tehsilAt = new Map<string, Point>(tehsilBorders ? named.map((t) => [t.id, project(t.point)]) : []);
  const rings = (tehsilBorders ? (settled.current?.rings ?? []) : []).map((ring) => {
    const [x, y] = project(ring.point);
    return { ...ring, x: x + ring.dx, y: y + ring.dy };
  });
  const names = namesNow(settled.current?.names, moving, camera, [...circles, ...rings], tehsilAt, kashmir);

  // ---- What the list is told ----
  useEffect(() => {
    if (!ready || moving) return;
    const timer = window.setTimeout(() => {
      const shape = selected && shapeOf(selected.id);
      const fits = { area: fitFor(selected).zoom ?? 0, country: fitFor(null).zoom ?? 0 };
      const left = readerMoved.current && !!shape && hasLeft(zoom, fits, isVisible(camera, shape));
      readerMoved.current = false;
      if (left) {
        // The view stays as it is, at the level that its ground alone asks for.
        shown.current = ` ${visit}`;
        opened.current = null;
      }
      const drawn = left ? byGround : detail;
      const { lng, lat } = map.getCenter();
      const seen = areasSeen(camera, [lng, lat], areasAt(tree, drawn), shapes.interior, shapes.byId);
      const [low, high] = [map.unproject([0, size.height - latest.current.foot]), map.unproject([size.width, 0])];
      const at: Bounds | null = movedByUser.current ? [low.lng, low.lat, high.lng, high.lat] : given.current;
      latest.current.onView(areasListed(tree, drawn, seen, left ? null : selected), left, at);
    }, STILL);
    return () => window.clearTimeout(timer);
  }, [ready, moving, frame, size, detail, tree, shapes, selected?.id, visit, waiting]);

  // ---- The line under the map ----
  const withTehsils = tehsilBorders ? tehsilLine(ui, settled.current?.tehsils ?? [], languages) : null;
  const showing = noPictures ? t.map.noPictures : withTehsils ?? t.map.showing[tehsilBorders ? 4 : (Math.min(detail, COUNTED) as Detail)];
  const tehsilNames = [...tehsilAt].flatMap(([id, [x, y]]) => {
    const placed = names.get(id);
    if (!placed || rings.some((r) => r.area.id === id)) return [];
    return [{ of: tehsils!.byId.get(id)!.properties, x: x + placed.dx, y: y + placed.dy, width: placed.label.width }];
  });

  // ---- Tooltip ----
  const tooltipFor = (over: Hover): Tooltip | null => {
    if (over.kind === 'kashmir') return { title: t.map.kashmir, lines: [t.map.notCounted] };
    const tehsil = tehsils?.byId.get(over.id)?.properties;
    const area = tree.byId.get(canonical(tree, tehsil?.parent ?? over.id));
    if (!area) return null;
    // Islamabad stands for its district and tehsil, so there is nothing more to say.
    if (tehsil && (!on || area.level === COUNTED)) {
      const inside = <Fill text={t.map.inDistrict} values={{ area: <AreaLabel area={area} />, tally: describe(area) }} />;
      const title = <Fill text={t.areaLabel[4]} values={{ name: <Name of={tehsil} /> }} />;
      if (!on) return { title, lines: [inside, t.map.noTehsilCounts] };
      const own = tree.byId.get(tehsil.id);
      const { rest } = partsOf(area);
      const lines = tallies?.get(tehsil.id)?.articles
        ? [describe(own!), inside, rest]
        : [own && tallies && shownFrom([own], languages).length ? t.map.nonePlaced : t.map.withDistrict, inside];
      return { title, urdu: ui === 'en' ? tehsil.names?.ur : undefined, lines };
    }
    const { parts, rest } = partsOf(area);
    const most = parts.slice(0, NAMED).map((part, i) => (
      <Fragment key={part.id}>
        {i > 0 && t.comma}
        <Name of={part} /> <b>{formatCount(reportsOf(part))}</b>
      </Fragment>
    ));
    const more = parts.length - NAMED;
    return {
      title: <AreaLabel area={area} />,
      urdu: ui === 'en' ? area.names?.ur : undefined,
      lines: [
        describe(area),
        more > 0 ? <Fill text={t.list.andMore} values={{ names: most, n: formatCount(more) }} /> : most.length ? most : null,
        rest,
      ],
      events: mostReported(eventsOf(area)).slice(0, 3),
    };
  };
  const tooltip = hover && tooltipFor(hover);

  if (failed) {
    // Of a district's parts only those with Articles, and the district again where one of them is chosen.
    const around = selected && selected.level > COUNTED ? selected.parent : (selected?.id ?? null);
    const inside = childrenOf(tree, around).filter((area) => area.level <= COUNTED || tallies?.get(area.id)?.articles);
    const tehsil = inside[0] && inside[0].level > COUNTED;
    const only = tehsil ? partsOf(tree.byId.get(around!)!).rest : null;
    return (
      <div className="map map-fallback">
        <p>{t.map.failed}</p>
        {tehsil && <p>{tehsilLine(ui, inside, languages)}</p>}
        <ul>
          {(inside.length ? inside : childrenOf(tree, null)).map((area) => (
            <li key={area.id}>
              <button type="button" onClick={() => onSelect(area.id)}>
                <Fill text={t.map.fallback} values={{ area: <AreaLabel area={area} />, tally: describe(area) }} />
              </button>
            </li>
          ))}
          {only && <li>{only}</li>}
        </ul>
      </div>
    );
  }

  /** An area's button on the map: its sign, and its name where there was room. */
  const marker = (c: Circle | Ring, sign: ReactNode) => {
    const placed = names.get(c.area.id);
    const hit = Math.max(24, c.radius * 2);
    const show = () => setHover({ kind: 'area', id: c.area.id, x: c.x, y: c.y });
    return (
      <button
        key={c.area.id}
        type="button"
        className={`marker${selected?.id === c.area.id ? ' is-selected' : ''}`}
        style={{ left: c.x - hit / 2, top: c.y - hit / 2, width: hit, height: hit }}
        aria-label={inWords(c.area)}
        aria-current={selected?.id === c.area.id ? 'true' : undefined}
        onClick={(event) => {
          if (event.detail === 0) keyboard.current = true;
          onSelect(c.area.id);
        }}
        onMouseEnter={() => !moving && show()}
        onMouseLeave={() => setHover(null)}
        onFocus={() => !moving && show()}
        onBlur={() => setHover(null)}
      >
        {sign}
        {placed && (
          <span
            className="marker-label"
            dir={LANGUAGES[ui].dir}
            style={{
              left: placed.dx + hit / 2,
              top: placed.dy + hit / 2,
              width: placed.label.width,
              height: placed.label.height,
            }}
          >
            {placed.label.text.symbol && <EventSymbol id={placed.label.text.symbol} size={placed.label.text.disc} />}
            {placed.label.text.name && <Data>{placed.label.text.name}</Data>}
            {placed.label.text.count && <b>{placed.label.text.count}</b>}
          </span>
        )}
      </button>
    );
  };
  const ringMarker = (r: Ring) => marker(r, <span className="ring" />);

  const overlay = (
    <div className="map-overlay">
      {tehsilNames.map(({ of, x, y, width }) => (
        <span key={of.id} className="tehsil-name" lang={nameLang(ui, of)} style={{ left: x, top: y, width }}>
          {nameOf(ui, of)}
        </span>
      ))}
      <svg className="leaders" aria-hidden="true">
        {[...circles, ...rings].map((c) => {
          const placed = names.get(c.area.id);
          if (!placed?.label.leader) return null;
          const end = leaderEnd(c, { ...placed.label, x: c.x + placed.dx, y: c.y + placed.dy });
          return <line key={c.area.id} x1={c.x} y1={c.y} x2={end.x} y2={end.y} />;
        })}
      </svg>
      {/* A district's rings come right after it, for the keyboard. */}
      {circles.map((c) => (
        <Fragment key={c.area.id}>
          {marker(
            c,
            c.radius > 0 && (
              <span className="circle" style={{ width: c.radius * 2, height: c.radius * 2 }}>
                {c.inside ? c.count : ''}
              </span>
            ),
          )}
          {rings.filter((r) => r.area.parent === c.area.id).map(ringMarker)}
        </Fragment>
      ))}
      {rings.filter((r) => !circles.some((c) => c.area.id === r.area.parent)).map(ringMarker)}
      <button
        type="button"
        className="map-home"
        aria-label={t.map.home}
        title={t.map.home}
        onClick={() => onSelect(null)}
      >
        <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
          <path d="M3 8V3h5M12 3h5v5M17 12v5h-5M8 17H3v-5" />
        </svg>
      </button>
      <button
        type="button"
        className="map-ground"
        aria-label={t.map.satellite}
        aria-pressed={wanted === 'satellite'}
        title={t.map.satellite}
        onClick={toggle}
      >
        <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
          <path d="M10 3l7 3.7-7 3.7-7-3.7zM3 10.2l7 3.7 7-3.7M3 13.6l7 3.7 7-3.7" />
        </svg>
      </button>
      {hover && tooltip && (
        <div
          className="tooltip"
          role="tooltip"
          dir={LANGUAGES[ui].dir}
          style={{
            ...(hover.x > size.width / 2 ? { right: size.width - hover.x + 14 } : { left: hover.x + 14 }),
            ...(hover.y > size.height / 2 ? { bottom: size.height - hover.y + 14 } : { top: hover.y + 14 }),
          }}
        >
          <strong>{tooltip.title}</strong>{' '}
          {tooltip.urdu && (
            <span {...styleOf('ur')}>{tooltip.urdu}</span>
          )}
          {tooltip.lines.filter(Boolean).map((line, i) => (
            <span key={i}>{line}</span>
          ))}
          {!!tooltip.events?.length && (
            <ul className="tooltip-events" aria-label={t.map.mostReported}>
              {tooltip.events.map((event) => (
                <li key={event.id}>
                  <EventSymbol id={event.id} />
                  <Name of={eventOf(event.id)} /> <b>{formatCount(event.reports)}</b>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );

  return (
    <MapFrame
      legend={legend}
      rings={withTehsils !== null}
      line={
        <>
          {/* Not announced: on the way to a place every level would be. The totals and the heading of the list say where one is. */}
          <span>{showing}</span>
          {here && (
            <span>
              <Fill
                text={t.map.here}
                values={{
                  area: <AreaLabel area={here} />,
                  n: <b>{formatCount(tallies?.get(here.id)?.reports ?? 0)}</b>,
                }}
              />
            </span>
          )}
        </>
      }
    >
      <div className="map" role="group" aria-label={t.map.title} dir="ltr" data-detail={detail} data-ground={ground} style={{ '--foot': `${foot}px` } as CSSProperties}>
        <div ref={container} className="map-canvas" />
        {map && createPortal(overlay, map.getCanvasContainer())}
      </div>
    </MapFrame>
  );
}
