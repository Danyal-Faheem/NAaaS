// The satellite pictures behind the map, which the reader can switch on.

import type { FeatureCollection } from 'geojson';
import type { Map as MapLibreMap, MapSourceDataEvent } from 'maplibre-gl';
import { useEffect, useRef, useState } from 'react';
import { fetchJson } from '../api.ts';
import type { Bounds } from '../geometry.ts';
import { addPictures, isPicture, loadPictures, type Ground } from './style.ts';

/** What a reader sees who has never used the switch. */
export const FIRST: Ground = 'plain';

export interface Pictures {
  /** By folder: which zoom levels and which ground it has. tools/build_satellite.py writes this. */
  tiles: Record<string, { minzoom: number; maxzoom: number; bounds: Bounds }>;
  /** All the ground that isn't on the map: neither the country nor the hatched area. */
  outside: FeatureCollection;
}

/** Pictures that take longer than this count as missing, unless some have come. */
const PATIENCE = 15_000;

/** The plain ground fades in over 300 ms. Without the pictures it would do so over a map that is nearly black. */
const COVERED = 400;

const KEY = 'naaas-ground';

export function savedGround(): Ground {
  try {
    const saved = localStorage.getItem(KEY);
    return saved === 'plain' || saved === 'satellite' ? saved : FIRST;
  } catch {
    return FIRST; // storage can be blocked
  }
}

function save(ground: Ground): void {
  try {
    localStorage.setItem(KEY, ground);
  } catch {
    // Then the choice lasts as long as the page.
  }
}

async function load(signal: AbortSignal): Promise<Pictures> {
  const [tiles, outside] = await Promise.all([
    fetchJson<Pictures['tiles']>('/satellite/v1/tiles.json', signal),
    fetchJson<FeatureCollection>('/geo/v2/outside.geojson', signal),
  ]);
  return { tiles, outside };
}

/**
 * The switch and what the map is drawn on. The two differ while pictures load: the plain map stays until those in view
 * are there, and for good if they don't come.
 */
export function useGround(map: MapLibreMap | null) {
  const [wanted, setWanted] = useState(savedGround);
  const [ground, setGround] = useState<Ground>('plain');
  /** The reader pressed the switch, and there were no pictures. A choice from an earlier visit fails without a word. */
  const [failed, setFailed] = useState(false);
  const [pressed, setPressed] = useState(false);
  /** The map that has had pictures before. It may keep them, and then doesn't say again that they came. */
  const supplied = useRef<MapLibreMap | null>(null);

  useEffect(() => {
    if (!map) return setGround('plain'); // a new map starts plain
    if (wanted === 'plain') {
      setGround('plain');
      const timer = window.setTimeout(() => loadPictures(map, false), COVERED);
      return () => window.clearTimeout(timer);
    }
    const controller = new AbortController();
    let some = supplied.current === map;
    const end = () => {
      controller.abort();
      window.clearTimeout(timer);
      map.off('sourcedata', arrived);
      map.off('idle', show);
    };
    const show = () => {
      if (!some) return;
      end();
      setGround('satellite');
    };
    const giveUp = () => {
      if (some) return show();
      end();
      loadPictures(map, false);
      setWanted('plain');
      setFailed(pressed);
    };
    const arrived = (event: MapSourceDataEvent) => {
      if (!isPicture(event.sourceId) || event.tile?.state !== 'loaded') return;
      some = true;
      supplied.current = map;
    };
    const timer = window.setTimeout(giveUp, PATIENCE);
    map.on('sourcedata', arrived);
    map.on('idle', show);
    if (map.getSource('veil')) loadPictures(map, true);
    else {
      load(controller.signal).then(
        (pictures) => !controller.signal.aborted && addPictures(map, pictures),
        () => !controller.signal.aborted && giveUp(),
      );
    }
    return end;
  }, [map, wanted]);

  // The message goes once the reader moves on.
  useEffect(() => {
    if (!map || !failed) return;
    const moved = (event: object) => !('ownMove' in event) && setFailed(false);
    map.on('movestart', moved);
    return () => void map.off('movestart', moved);
  }, [map, failed]);

  const toggle = () => {
    const next = wanted === 'plain' ? 'satellite' : 'plain';
    save(next);
    setPressed(true);
    setFailed(false);
    setWanted(next);
  };
  return { ground, wanted, failed, toggle };
}
