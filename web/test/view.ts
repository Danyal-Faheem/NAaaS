// A camera like the browser's, over the real shapes, so tests can lay out any view without a map.
import type { Feature, Geometry, Position } from 'geojson';
import type { Part } from '../src/api-types.ts';
import { buildTree, canonical, type AreaTree } from '../src/areas.ts';
import { boundsOf, boxTouches, polygonsOf, type Bounds, type Point } from '../src/geometry.ts';
import type { Ui } from '../src/i18n/text.ts';
import { areasAt, detailFor, detailInside, kmPerPixel, nameAt, type Detail } from '../src/map/detail.ts';
import type { Box, Size } from '../src/map/layout.ts';
import { circlesIn, namesIn, ringsIn, type Camera } from '../src/map/scene.ts';
import { features, meta } from './fixtures.ts';

export const tree = buildTree(meta.areas);
const layers = ['provinces', 'divisions', 'districts'].flatMap(features);
export const shapes = new Map([...layers, ...features('tehsils')].map((f) => [f.properties.id, f as Feature<Geometry>]));
export const interior = new Map(layers.map((f) => [f.properties.id, f.properties.point]));
const tehsils = features('tehsils').map((f) => f.properties);
export const kashmir = features('kashmir').flatMap((f) => polygonsOf(f.geometry));
export const country = boundsOf([...features('provinces'), ...features('kashmir')].map((f) => f.geometry));
export const textWidth = (text: string) => Math.round(text.length * 6.9) + 6;

const mercator = (lat: number) => (Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360)) * 180) / Math.PI;

export function cameraOver([west, south, east, north]: Bounds, size: Size, zoomBy = 0): Camera {
  const padding = Math.min(48, size.width * 0.07);
  const perDegree =
    Math.min((size.width - 2 * padding) / (east - west), (size.height - 2 * padding) / (mercator(north) - mercator(south))) *
    2 ** zoomBy;
  const middle = (mercator(north) + mercator(south)) / 2;
  const zoom = Math.log2((perDegree * 360) / 512);
  return {
    size,
    scale: kmPerPixel(zoom, (north + south) / 2),
    project: ([lng = 0, lat = 0]: Position): Point => [
      size.width / 2 + (lng - (west + east) / 2) * perDegree,
      size.height / 2 - (mercator(lat) - middle) * perDegree,
    ],
  };
}

/** The view after choosing an area (null: the country), moved closer by `zoomBy` zoom levels. */
export function viewOf(id: string | null, size: Size, tallies: Map<string, Part>, zoomBy = 0, among: AreaTree = tree, ui: Ui = 'en') {
  const tree = among;
  const area = id ? tree.byId.get(canonical(tree, id))! : null;
  const camera = cameraOver(area ? boundsOf([shapes.get(area.id)!.geometry]) : country, size, zoomBy);
  const byGround = detailFor(size, camera.scale, null);
  const detail = (area ? Math.max(byGround, detailInside(tree, area)) : byGround) as Detail;
  const circles = circlesIn(camera, detail, areasAt(tree, detail), interior, tallies, textWidth);
  const reserved: Box[] = [{ x: size.width - 44, y: 0, width: 44, height: 112 }];
  const offered = tehsils.flatMap(({ id, point }) => {
    const area = tree.byId.get(id);
    return area ? [{ area, point, geometry: shapes.get(id)!.geometry }] : [];
  });
  const rings = detail === 4 ? ringsIn(camera, circles, offered, tallies, kashmir) : [];
  const others = tehsils.filter(({ id }) => !rings.some((r) => r.area.id === id));
  const names = namesIn(camera, detail, circles, rings, others, kashmir, reserved, textWidth, (a) => nameAt(ui, tree, a, detail));
  const hatched = kashmir.map((polygon) => polygon.map((ring) => ring.map(camera.project)));
  const forbidden = (box: Box) => hatched.some((polygon) => boxTouches(box, polygon));
  return { camera, detail, circles, rings, names, forbidden };
}
