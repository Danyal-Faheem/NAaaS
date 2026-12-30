// Screen-space placement of circles, names and the "Not specified" marker.

import { isArabic } from '../i18n/text.ts';

export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
  /** Set for a circle's box: only the circle in it is taken, not the corners. */
  round?: boolean;
}

export interface Size {
  width: number;
  height: number;
}

/** The smallest circle that can still be seen and pointed at. */
const MIN_RADIUS = 3.5;

/** Circle area is proportional to the value, down to the smallest circle: the largest value gets `maxRadius`. */
export function radiusFor(value: number, max: number, maxRadius: number): number {
  return value <= 0 || max <= 0 ? 0 : Math.max(MIN_RADIUS, maxRadius * Math.sqrt(value / max));
}

export function overlaps(a: Box, b: Box): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
}

export function circleBox(x: number, y: number, radius: number): Box {
  return { x: x - radius, y: y - radius, width: radius * 2, height: radius * 2, round: true };
}

export function circleTouches(circle: { x: number; y: number; radius: number }, box: Box): boolean {
  const dx = circle.x - Math.max(box.x, Math.min(circle.x, box.x + box.width));
  const dy = circle.y - Math.max(box.y, Math.min(circle.y, box.y + box.height));
  return Math.hypot(dx, dy) < circle.radius;
}

/** Says whether a box would cover something that nothing may be written on. */
export type Forbidden = (box: Box) => boolean;
const nothing: Forbidden = () => false;

const fits = (box: Box, taken: Box[], view: Size, forbidden: Forbidden) =>
  box.x >= 0 &&
  box.y >= 0 &&
  box.x + box.width <= view.width &&
  box.y + box.height <= view.height &&
  !taken.some((other) => overlaps(box, other)) &&
  !forbidden(box);

/** The height of a name's line. Arabic letters are smaller than Latin ones of the same size, so they are set larger. */
export const lineOf = (name: string) => (isArabic(name) ? 20 : 16);
/** Size of the disc beside an area's name: as large as the map has room for, to be recognised from a distance. */
export const symbolSize = (view: Size, crowded: boolean) => (crowded ? 18 : view.width < 600 ? 20 : 26);

export interface LabelContent {
  symbol: string | null;
  name: string;
  count: string;
  /** Of the symbol, across. */
  disc: number;
  size: Size;
}

/** What a label can show, fullest first: the symbol goes before the name does. A crowded map has no nameless labels. */
export function labelContents(
  { name, count, symbol }: { name: string; count: string; symbol: string | null },
  textWidth: (text: string, weight: number) => number,
  symbolRoom: number,
  crowded = false,
): LabelContent[] {
  const full = { symbol, name, count, disc: symbolRoom };
  const options = symbol ? [full, { ...full, symbol: null }] : [full];
  if (!crowded && (symbol || count)) options.push({ ...full, name: '' });
  return options.map((shown) => ({
    ...shown,
    size: {
      width:
        (shown.symbol ? symbolRoom + 4 : 0) +
        (shown.name ? textWidth(shown.name, 600) : 0) +
        (shown.count ? textWidth(shown.count, 700) : 0),
      height: Math.max(shown.symbol ? symbolRoom : 0, lineOf(shown.name)),
    },
  }));
}

export interface LabelRequest {
  x: number;
  y: number;
  radius: number;
  /** Sizes to try in order, from the fullest text to the shortest. */
  sizes: Size[];
}

export interface Label extends Box {
  /** Index into `sizes` of the text that fitted. */
  choice: number;
  /** Too far from its circle to be read as its name: draw a line between the two. */
  leader: boolean;
}

const LEADER_REACH = 140;
/** Room around a label at the end of a line; the second is for crowded maps. */
const LEADER_CLEARANCES = [9, 3];
/** Closer than this to another circle, a label looks like that circle's name: such spots count as further away. */
const OTHER_CIRCLE = 60;
/** What it costs a spot, in pixels of line, when the line crosses forbidden ground. */
const CROSSING = 10;
/** Keeps it from looking like the name of forbidden ground. */
const FORBIDDEN_CLEARANCE = 24;

const grow = (box: Box, by: number): Box => ({
  x: box.x - by,
  y: box.y - by,
  width: box.width + 2 * by,
  height: box.height + 2 * by,
});

const distance = (a: Box, b: Box) =>
  Math.hypot(
    Math.max(0, a.x - b.x - b.width, b.x - a.x - a.width),
    Math.max(0, a.y - b.y - b.height, b.y - a.y - a.height),
  );

/**
 * The best spot for a label joined to its circle by a line that crosses no label or other circle: near its own circle
 * and away from the others. The text never touches forbidden ground, and stays well away from it unless it is on the
 * circle's left: Kashmir is always to the right. The line may cross that ground if other spots are clearly further away.
 */
function leaderSpot(
  circle: { x: number; y: number; radius: number },
  size: Size,
  taken: Box[],
  others: Box[],
  view: Size,
  forbidden: Forbidden,
  clearance: number,
): Box | null {
  const { x, y, radius } = circle;
  const spots: { box: Box; cost: number }[] = [];
  for (let left = x - LEADER_REACH - size.width; left <= x + LEADER_REACH; left += 6) {
    for (let top = y - LEADER_REACH - size.height; top <= y + LEADER_REACH; top += 6) {
      const box = { x: left, y: top, ...size };
      const end = leaderEnd(circle, box);
      const length = Math.hypot(end.x - x, end.y - y);
      if (length > LEADER_REACH || length <= radius) continue;
      const roomy = grow(box, clearance);
      if (!fits(box, taken, view, nothing) || taken.some((other) => overlaps(roomy, other))) continue;
      const nearest = Math.min(OTHER_CIRCLE, ...others.map((other) => distance(box, other)));
      spots.push({ box, cost: length + OTHER_CIRCLE - nearest });
    }
  }
  spots.sort((a, b) => a.cost - b.cost);

  const allowed = (box: Box) =>
    !forbidden(box.x + box.width <= x + radius ? box : grow(box, FORBIDDEN_CLEARANCE));
  let best: { box: Box; cost: number } | null = null;
  for (const { box, cost } of spots) {
    if (best && cost >= best.cost) break;
    const end = leaderEnd(circle, box);
    if (taken.some((other) => lineTouches(circle, end, other)) || !allowed(box)) continue;
    const full = cost + (leaderDots(circle, box).some(forbidden) ? CROSSING : 0);
    if (!best || full < best.cost) best = { box, cost: full };
  }
  return best?.box ?? null;
}

/** Lines may pass a circle's box at its empty corners, and graze its edge: on small maps circles overlap. */
function lineTouches(from: { x: number; y: number; radius: number }, to: { x: number; y: number }, other: Box): boolean {
  const dx = to.x - from.x;
  const dy = to.y - from.y;
  const length = Math.hypot(dx, dy) || 1;
  // The part inside the line's own circle doesn't count.
  const first = Math.min(1, (from.radius + 2) / length);
  if (other.round) {
    const radius = other.width / 2;
    const cx = other.x + radius - from.x;
    const cy = other.y + radius - from.y;
    const share = Math.max(first, Math.min(1, (cx * dx + cy * dy) / (length * length)));
    return Math.hypot(cx - dx * share, cy - dy * share) < Math.max(1, radius - 3);
  }
  // Clip the line to the box: something left over means they meet.
  const { x, y, width, height } = grow(other, 1.5);
  let [start, end] = [first, 1];
  for (const [p, q] of [
    [-dx, from.x - x],
    [dx, x + width - from.x],
    [-dy, from.y - y],
    [dy, y + height - from.y],
  ] as const) {
    if (p === 0 && q < 0) return false;
    if (p < 0) start = Math.max(start, q / p);
    else if (p > 0) end = Math.min(end, q / p);
  }
  return start < end;
}

/** The line from a circle's edge to its label, as a row of overlapping boxes: ground that later labels keep off. */
function leaderDots(circle: { x: number; y: number; radius: number }, label: Box): Box[] {
  const { x, y, radius } = circle;
  const end = leaderEnd(circle, label);
  const length = Math.hypot(end.x - x, end.y - y);
  const dots: Box[] = [];
  for (let along = radius + 2; along < length; along += 3) {
    const share = along / length;
    dots.push({ x: x + (end.x - x) * share - 2, y: y + (end.y - y) * share - 2, width: 4, height: 4 });
  }
  return dots;
}

/**
 * Places one label per request beside its point, earlier requests first. A label that would
 * collide with a circle, an earlier label or forbidden ground is left out (null). `taken` is extended.
 * On a crowded map a name goes right beside its circle or not at all: further off it could be any circle's.
 */
export function placeLabels(
  requests: LabelRequest[],
  taken: Box[],
  view: Size,
  forbidden: Forbidden = nothing,
  crowded = false,
): (Label | null)[] {
  const marks = [...taken];
  return requests.map(({ x, y, radius, sizes }) => {
    const others = marks.filter((box) => !(x >= box.x && x <= box.x + box.width && y >= box.y && y <= box.y + box.height));
    for (const [choice, { width, height }] of sizes.entries()) {
      const gap = radius + 2;
      const spots: [number, number][] = radius && crowded
        ? [
            [x + gap, y - height / 2],
            [x - gap - width, y - height / 2],
            [x - width / 2, y + gap],
            [x - width / 2, y - gap - height],
          ]
        : radius
        ? [
            [x - width / 2, y + gap],
            [x - width / 2, y - gap - height],
            [x + gap, y - height / 2],
            [x - gap - width, y - height / 2],
            // Slide along the circle's lower and upper edge, to the left first.
            ...[0.65, 0.8, 0.9, 1, 1.1, 0.35, 0.2, 0.1, 0, -0.1].flatMap((share): [number, number][] => [
              [x - width * share, y + gap],
              [x - width * share, y - gap - height],
            ]),
          ]
        : [
            [x - width / 2, y - height / 2],
            [x - width / 2, y + 4],
            [x - width / 2, y - height - 4],
          ];
      for (const [left, top] of spots) {
        const box = { x: left, y: top, width, height };
        if (fits(box, taken, view, forbidden)) {
          taken.push(box);
          return { ...box, choice, leader: false };
        }
      }
      // The shortest text is a bare count or symbol, which means nothing away from its circle.
      if (!crowded && (choice < sizes.length - 1 || choice === 0) && radius) {
        for (const clearance of LEADER_CLEARANCES) {
          const box = leaderSpot({ x, y, radius }, { width, height }, taken, others, view, forbidden, clearance);
          if (box) {
            // Later labels must not be written across the line.
            taken.push(box, ...leaderDots({ x, y, radius }, box));
            return { ...box, choice, leader: true };
          }
        }
      }
    }
    return null;
  });
}

/** Where the line from a circle to its label ends: the point of the box closest to the circle. */
export function leaderEnd(from: { x: number; y: number }, box: Box): { x: number; y: number } {
  return {
    x: Math.max(box.x, Math.min(from.x, box.x + box.width)),
    y: Math.max(box.y, Math.min(from.y, box.y + box.height)),
  };
}
