// The public pilot of NAaaS: the page, and its answers from a fixed set of Articles. It needs Node 22 or later and nothing else:
// no packages, no database, no keys, no writing to disk.

import { readdirSync, readFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { extname, join, relative, sep } from 'node:path';
import { gunzipSync, gzipSync } from 'node:zlib';
import { BadRequest, createApi } from './api.mjs';

const HERE = import.meta.dirname;
const TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.geojson': 'application/geo+json',
  '.json': 'application/json',
  '.txt': 'text/plain; charset=utf-8',
  '.woff2': 'font/woff2',
};
const HEADERS = {
  'content-security-policy':
    "default-src 'self'; img-src 'self' data: blob:; worker-src 'self' blob:; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
  'x-content-type-options': 'nosniff',
  'x-frame-options': 'DENY',
  'referrer-policy': 'no-referrer',
  'cross-origin-opener-policy': 'same-origin',
  'permissions-policy': 'camera=(), geolocation=(), microphone=()',
  'x-robots-tag': 'noindex, nofollow',
};
const LONGEST_ADDRESS = 8000;
const MOST_KEPT = 300; // answers, of 170 KB at most
// Any other would only make the same answer anew.
const ASKED = new Set(
  'from to event not_event source not_source lang area within mentioned subject events_only exclude_outside_pakistan q limit cursor ui'.split(' '),
);

const data = JSON.parse(gunzipSync(readFileSync(join(HERE, 'news.json.gz'))));
const lines = (name) => readFileSync(join(HERE, name), 'utf8').split('\n').map((line) => line.trim()).filter((line) => line && !line.startsWith('#'));
// One line that the page shows in About: where readers and publishers can write to.
const [contact] = lines('contact.txt');
if (contact) data.meta.contact = contact;
else console.warn('contact.txt is empty, so the page names no contact');
const answer = createApi(data, new Set(lines('removed.txt')));

/** A body, and packed if that makes it smaller. */
function pack(body, type) {
  const plain = Buffer.isBuffer(body) ? body : Buffer.from(body);
  const packed = type === TYPES['.woff2'] ? null : gzipSync(plain, { level: 6 });
  return { plain, packed: packed && packed.length < plain.length ? packed : null, type };
}

// Every file is read once, at the start, so no address can lead to any other.
const files = new Map(
  readdirSync(join(HERE, 'page'), { recursive: true, withFileTypes: true })
    .filter((file) => file.isFile())
    .map((file) => {
      const path = join(file.parentPath, file.name);
      const type = TYPES[extname(path)] ?? 'application/octet-stream';
      const address = `/${relative(join(HERE, 'page'), path).split(sep).join('/')}`;
      const cache = address.startsWith('/assets/') ? 'public, max-age=31536000, immutable' : address.startsWith('/geo/') ? 'public, max-age=86400' : 'no-cache';
      return [address, { ...pack(readFileSync(path), type), cache }];
    }),
);
const page = files.get('/index.html');

const kept = new Map();
function ask(path, every) {
  const params = new URLSearchParams([...every].filter(([name]) => ASKED.has(name)));
  params.sort();
  const key = `${path}?${params}`;
  if (kept.has(key)) return kept.get(key);
  let status = 200;
  let body;
  try {
    body = answer(path, params);
    if (body === null) [status, body] = [404, { detail: 'Not Found' }];
  } catch (error) {
    if (!(error instanceof BadRequest)) throw error;
    [status, body] = [422, { detail: error.message }];
  }
  const reply = { ...pack(JSON.stringify(body), TYPES['.json']), status, cache: status === 200 ? 'public, max-age=3600' : 'no-store' };
  if (status === 200) {
    if (kept.size >= MOST_KEPT) kept.delete(kept.keys().next().value);
    kept.set(key, reply);
  }
  return reply;
}

function send(request, response, { plain, packed, type, cache, status = 200 }) {
  const small = packed && /\bgzip\b(?!\s*;\s*q=0(\.0*)?\s*(,|$))/.test(request.headers['accept-encoding'] ?? '');
  const body = small ? packed : plain;
  response.writeHead(status, {
    ...HEADERS,
    'content-type': type,
    'content-length': body.length,
    'cache-control': cache,
    ...(packed && { vary: 'accept-encoding' }),
    ...(small && { 'content-encoding': 'gzip' }),
  });
  response.end(request.method === 'HEAD' ? undefined : body);
}

const text = (status, words) => ({ ...pack(words, TYPES['.txt']), status, cache: 'no-store' });

function handle(request, response) {
  if (!['GET', 'HEAD'].includes(request.method)) return send(request, response, text(405, 'Only GET\n'));
  if (request.url.length > LONGEST_ADDRESS) return send(request, response, text(414, 'Address too long\n'));
  const url = URL.parse(request.url, 'http://localhost');
  if (!url) return send(request, response, text(400, 'Not an address\n'));
  if (url.pathname.startsWith('/api/')) return send(request, response, ask(url.pathname, url.searchParams));
  const file = files.get(url.pathname);
  if (file) return send(request, response, file);
  // A file that is missing is missing; every other address is a view of the page.
  if (extname(url.pathname) && !url.pathname.startsWith('/place/')) return send(request, response, text(404, 'Not found\n'));
  return send(request, response, page);
}

const server = createServer((request, response) => {
  try {
    handle(request, response);
  } catch (error) {
    console.error(error); // without the address: what people search for is their business
    if (response.headersSent) response.destroy();
    else send(request, response, text(500, 'Something went wrong\n'));
  }
});
const port = Number(process.env.PORT ?? 8080);
server.listen(port, '0.0.0.0', () => console.log(`Ready on port ${port}`));
process.on('SIGTERM', () => server.close(() => process.exit(0)));
