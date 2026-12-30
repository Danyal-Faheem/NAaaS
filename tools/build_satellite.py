#!/usr/bin/env python3
"""Make the satellite pictures for the map's second background, from the Sentinel-2 L2A 120 m Mosaic on AWS Open Data.

Reads only the parts of the public files that it needs (about 10 GB, no account), and writes to OUT:
  wide/{z}/{x}/{y}.webp   zoom 2 to 6, all the ground that the map can be dragged to
  near/{z}/{x}/{y}.webp   zoom 7 to 9, Pakistan and Kashmir, at 9 as fine as the mosaic is
  tiles.json              what is in those two, for the web app
  SHA256SUMS              of all of them; its own hash is in docs/data-manifest.sha256

Each pixel is the median of five autumn mosaics, so a cloud or a seam in one of them doesn't show. The sea has seams in
all of them, and none at all far from land, so away from the coast it fades to one colour. No borders, names or other data.

Usage: python build_satellite.py OUT [WORK]. From the repository:
  docker run --rm -v "$PWD/tools:/tools:ro" -v "$PWD/data/satellite/v1:/out" python:3.13 sh -c \
    'pip install -q rasterio==1.4.4 scipy==1.16.3 pillow==12.0.0 && python /tools/build_satellite.py /out'

Licence of the mosaic: CC BY 4.0, "Contains modified Copernicus data 2019 and 2020 processed by Sentinel Hub".
"""
import hashlib
import json
import math
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import rasterio
from PIL import Image
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.transform import Affine
from rasterio.vrt import WarpedVRT
from scipy import ndimage

MOSAIC = 'https://sentinel-s2-l2a-mosaic-120.s3.amazonaws.com'
DATES = ['2019/9/28', '2019/10/8', '2020/9/21', '2020/10/1', '2020/10/12']
RED, GREEN, BLUE = 'B04', 'B03', 'B02'
# Natural Earth's oceans, 1:10m, public domain: only to tell the sea from land.
OCEAN = 'https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson/ne_10m_ocean.geojson'
OCEAN_SHA256 = 'f9696a1337c746a0f6c8c13bc60d0f230d2ef8d105198d5657726c8f8e763fc2'
BANDS = 'PQRSTU'  # of latitude, 8 degrees each from 8 degrees north
TILE = 512
WORLD = 2 * math.pi * 6378137

WIDE = {'zooms': (2, 6), 'bounds': (20.0, 9.0, 120.0, 52.0)}
NEAR = {'zooms': (7, 9), 'bounds': (60.0, 23.0, 80.2, 37.9)}

SEA = np.array([0.016, 0.030, 0.050])  # reflectance of the open sea, once it has one colour
SEA_FROM, SEA_TO = 4, 40  # kilometres from the coast between which it fades to that
QUALITY = 78


def tile_range(bounds, zoom):
    """First and last tile, across and down, that these degrees touch."""
    west, south, east, north = bounds
    n = 2 ** zoom
    x = lambda lon: (lon + 180) / 360 * n
    y = lambda lat: (1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * n
    return math.floor(x(west)), math.floor(y(north)), math.ceil(x(east)) - 1, math.ceil(y(south)) - 1


def degrees(tiles, zoom):
    left, top, right, bottom = tiles
    n = 2 ** zoom
    lon = lambda x: x / n * 360 - 180
    lat = lambda y: math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * y / n))))
    return [round(v, 6) for v in (lon(left), lat(bottom + 1), lon(right + 1), lat(top))]


def source(path, overview):
    """One band of one cell of the mosaic, or None where there is none (open sea)."""
    try:
        url = f'/vsicurl/{MOSAIC}/{path}.tif'
        cell = rasterio.open(url)
        has = len(cell.overviews(1))  # a cell with only an island has few
        if overview is None or not has:
            return cell
        cell.close()
        return rasterio.open(url, overview_level=min(overview, has - 1))
    except rasterio.errors.RasterioIOError as e:
        if '404' in str(e) or 'does not exist' in str(e):
            return None
        raise


def read(date, band, tiles, zoom, overview, resampling):
    """Reflectance times 10,000 over a block of tiles; 0 where the mosaic has nothing."""
    left, top, right, bottom = tiles
    west, south, east, north = degrees(tiles, zoom)
    pixel = WORLD / 2 ** zoom / TILE
    width, height = (right - left + 1) * TILE, (bottom - top + 1) * TILE
    transform = Affine(pixel, 0, left * TILE * pixel - WORLD / 2, 0, -pixel, WORLD / 2 - top * TILE * pixel)
    out = np.zeros((height, width), 'uint16')
    # A cell reaches a little over its edges, so the neighbours are read too.
    for zone in range(int((west - 0.5 + 180) // 6) + 1, int((east + 0.5 + 180) // 6) + 2):
        for i, letter in enumerate(BANDS):
            if 8 + 8 * i > north + 0.5 or 16 + 8 * i < south - 0.5 or (out > 0).all():
                continue
            cell = source(f'{date}/{zone}{letter}/{band}', overview)
            if cell is None:
                continue
            with cell, WarpedVRT(cell, crs='EPSG:3857', transform=transform, width=width, height=height,
                                 resampling=resampling, src_nodata=0, nodata=0) as warped:
                part = warped.read()[0]
            out = np.where(out == 0, part, out)
    return out


def median(tiles, zoom, overview=None, resampling=Resampling.cubic):
    """Red, green and blue as reflectance, the median of the dates; NaN where no date has anything."""
    bands = []
    for band in (RED, GREEN, BLUE):
        stack = np.stack([read(d, band, tiles, zoom, overview, resampling) for d in DATES]).astype('float32')
        stack[stack == 0] = np.nan
        with np.errstate(all='ignore'):
            stack.sort(axis=0)  # NaN goes last
            count = np.isfinite(stack).sum(axis=0)
            middle = np.take_along_axis(stack, np.maximum(count - 1, 0)[None] // 2, axis=0)[0]
        bands.append(middle / 10_000)
    return np.stack(bands).astype('float32')


def in_columns(load, tiles, pool):
    left, top, right, bottom = tiles
    return np.concatenate(list(pool.map(lambda x: load((x, top, x, bottom)), range(left, right + 1))), axis=-1)


def sea_weight(tiles, zoom):
    """How far each pixel fades to the one colour of the sea: 0 on land and at the coast, 1 far out."""
    with urllib.request.urlopen(OCEAN, timeout=300) as answer:
        body = answer.read()
    if hashlib.sha256(body).hexdigest() != OCEAN_SHA256:
        sys.exit('the coastline is not the one that this was made with')
    left, top, right, bottom = tiles
    height, width = (bottom - top + 1) * TILE, (right - left + 1) * TILE
    size = 2 ** zoom * TILE
    # In pixels of these tiles. The poles are cut off, since they would be infinitely far away.
    flat = lambda lon, lat: ((lon / 360 + 0.5) * size - left * TILE,
                             (0.5 - math.asinh(math.tan(math.radians(max(-85, min(85, lat))))) / 2 / math.pi) * size - top * TILE)
    ocean = rasterize([
        {'type': 'Polygon', 'coordinates': [[flat(*point) for point in ring] for ring in polygon]}
        for feature in json.loads(body)['features'] for polygon in feature['geometry']['coordinates']
    ], (height, width))
    latitude = np.arctan(np.sinh(np.pi * (1 - 2 * (np.arange(height) + top * TILE + 0.5) / size)))
    away = ndimage.distance_transform_edt(ocean) * (WORLD / size / 1000 * np.cos(latitude))[:, None]
    share = np.clip((away - SEA_FROM) / (SEA_TO - SEA_FROM), 0, 1)
    return (share * share * (3 - 2 * share)).astype('float32')


def with_sea(picture, weight):
    """`weight` covers the same ground, perhaps coarser."""
    if weight.shape != picture.shape[1:]:
        factor = picture.shape[1] / weight.shape[0]
        weight = np.clip(ndimage.zoom(weight, factor, order=1, grid_mode=True, mode='nearest'), 0, 1)
    empty = ~np.isfinite(picture).all(axis=0)
    weight = np.where(empty, 1, weight)
    return np.where(empty, SEA[:, None, None], picture) * (1 - weight) + SEA[:, None, None] * weight


def tone(reflectance):
    """To the colours of a screen: the same curve everywhere. Snow and bright desert are held back, but keep detail."""
    light = np.clip(reflectance, 0, 1.2).astype('float32')
    grey = light.mean(axis=0)
    light = np.clip(grey + (light - grey) * 1.25, 0, None)  # the mosaic is a little pale through the haze
    light = light * 1.9
    light = light * (1 + light / 3.2) / (1 + light)  # near-linear in the dark, flattening towards 1
    screen = np.where(light <= 0.0031308, light * 12.92, 1.055 * np.power(np.maximum(light, 1e-6), 1 / 2.4) - 0.055)
    return (np.clip(screen, 0, 1) * 255 + 0.5).astype('uint8')


def halved(picture):
    c, h, w = picture.shape
    return picture.reshape(c, h // 2, 2, w // 2, 2).mean(axis=(2, 4))


def write(out, picture, zoom, left, top):
    screen = tone(picture)
    for j in range(screen.shape[1] // TILE):
        for i in range(screen.shape[2] // TILE):
            path = out / str(zoom) / str(left + i) / f'{top + j}.webp'
            path.parent.mkdir(parents=True, exist_ok=True)
            tile = screen[:, j * TILE:(j + 1) * TILE, i * TILE:(i + 1) * TILE]
            Image.fromarray(np.moveaxis(tile, 0, 2)).save(path, quality=QUALITY, method=6)


def around(tiles, step):
    """The same tiles, widened until halving them `step` times gives whole tiles."""
    n = 2 ** step
    left, top, right, bottom = tiles
    return left // n * n, top // n * n, (right // n + 1) * n - 1, (bottom // n + 1) * n - 1


def main(out, work=None):
    out = Path(out)

    def kept(name, make):
        """With a WORK folder, what was read stays there, so that other colours need no second download."""
        path = work and Path(work) / f'{name}.npy'
        if path and path.exists():
            return np.load(path)
        made = make()
        if path:
            np.save(path.with_suffix('.part.npy'), made)
            path.with_suffix('.part.npy').rename(path)
        return made

    options = dict(GDAL_DISABLE_READDIR_ON_OPEN='EMPTY_DIR', CPL_VSIL_CURL_ALLOWED_EXTENSIONS='.tif',
                   GDAL_HTTP_MAX_RETRY=8, GDAL_HTTP_RETRY_DELAY=2, GDAL_CACHEMAX=2 ** 31,
                   CPL_VSIL_CURL_CHUNK_SIZE=1048576, CPL_VSIL_CURL_CACHE_SIZE=1073741824)
    with rasterio.Env(**options), ThreadPoolExecutor(10) as pool:
        first, last = WIDE['zooms']
        ground = tile_range(WIDE['bounds'], last)
        weight = kept('sea', lambda: sea_weight(ground, last))
        coarse = lambda column: median(column, last, 2, Resampling.bilinear)
        picture = with_sea(kept('wide', lambda: in_columns(coarse, ground, pool)), weight)
        # The smallest zoom's tiles reach further than the map can be dragged. Nobody sees what they are filled with.
        left, top, right, bottom = around(ground, last - first)
        filled = np.empty((3, (bottom - top + 1) * TILE, (right - left + 1) * TILE), 'float32')
        filled[:] = SEA[:, None, None]
        row, column = (ground[1] - top) * TILE, (ground[0] - left) * TILE
        filled[:, row:row + picture.shape[1], column:column + picture.shape[2]] = picture
        picture = filled
        for zoom in range(last, first - 1, -1):
            write(out / 'wide', picture, zoom, left >> last - zoom, top >> last - zoom)
            picture = halved(picture)
        print('wide is done', flush=True)

        first, last = NEAR['zooms']
        whole = tile_range(NEAR['bounds'], first)

        def block(at):
            x, y = at
            n = 2 ** (last - first)
            picture = kept(f'near-{x}-{y}', lambda: median((x * n, y * n, (x + 1) * n - 1, (y + 1) * n - 1), last))
            # The part of the coarse picture under this block, with one zoom level between the two.
            size = TILE // 2 ** (first - WIDE['zooms'][1])
            row, column = y * size - ground[1] * TILE, x * size - ground[0] * TILE
            picture = with_sea(picture, weight[row:row + size, column:column + size])
            for zoom in range(last, first - 1, -1):
                write(out / 'near', picture, zoom, x << zoom - first, y << zoom - first)
                picture = halved(picture)
            print('near', x, y, flush=True)

        list(pool.map(block, [(x, y) for x in range(whole[0], whole[2] + 1) for y in range(whole[1], whole[3] + 1)]))

    parts = {'wide': (WIDE, ground, WIDE['zooms'][1]), 'near': (NEAR, whole, NEAR['zooms'][0])}
    (out / 'tiles.json').write_text(json.dumps({
        name: {'minzoom': of['zooms'][0], 'maxzoom': of['zooms'][1], 'bounds': degrees(tiles, zoom)}
        for name, (of, tiles, zoom) in parts.items()
    }) + '\n')
    files = sorted(p.relative_to(out).as_posix() for p in out.rglob('*') if p.is_file() and p.name != 'SHA256SUMS')
    sums = [f'{hashlib.sha256((out / f).read_bytes()).hexdigest()}  {f}\n' for f in files]
    (out / 'SHA256SUMS').write_text(''.join(sums))
    print(len(files), 'files,', round(sum((out / f).stat().st_size for f in files) / 1e6, 1), 'MB')


if __name__ == '__main__':
    main(*sys.argv[1:])
