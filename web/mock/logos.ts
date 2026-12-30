// Plain squares in place of the Sources' logos, for some Sources only, since a logo may be missing.

import { crc32, deflateSync } from 'node:zlib';

const COLOURS: Record<string, [number, number, number]> = {
  dawn: [0, 94, 140],
  geo: [240, 120, 0],
  the_nation: [250, 250, 250],
  express_urdu: [190, 20, 30],
  jang: [20, 110, 60],
};

const SIZE = 64;

function chunk(type: string, data: Buffer): Buffer {
  const body = Buffer.concat([Buffer.from(type), data]);
  const [length, check] = [Buffer.alloc(4), Buffer.alloc(4)];
  length.writeUInt32BE(data.length);
  check.writeUInt32BE(crc32(body));
  return Buffer.concat([length, body, check]);
}

/** The PNG at a path like /logos/dawn.png, or null if there is none. */
export function mockLogo(path: string): Buffer | null {
  const colour = COLOURS[/^\/logos\/(\w+)\.png$/.exec(path)?.[1] ?? ''];
  if (!colour) return null;
  const header = Buffer.alloc(13);
  header.writeUInt32BE(SIZE, 0);
  header.writeUInt32BE(SIZE, 4);
  header.set([8, 2], 8); // 8 bits for each of red, green and blue
  const row = [0, ...Array.from({ length: SIZE }, () => colour).flat()];
  const pixels = Buffer.from(Array.from({ length: SIZE }, () => row).flat());
  return Buffer.concat([
    Buffer.from('\x89PNG\r\n\x1a\n', 'latin1'),
    chunk('IHDR', header),
    chunk('IDAT', deflateSync(pixels)),
    chunk('IEND', Buffer.alloc(0)),
  ]);
}
