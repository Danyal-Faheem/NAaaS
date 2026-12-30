import type { Plugin } from 'vite';
import { loadMock } from './load.ts';
import { mockLogo } from './logos.ts';

// MOCK_DELAY (milliseconds) slows every answer, to see loading states.
export function mockApi(): Plugin {
  return {
    name: 'naaas-mock-api',
    apply: 'serve',
    configureServer(server) {
      const handle = loadMock(new URL('../public/geo/v2/', import.meta.url));
      server.middlewares.use((request, response, next) => {
        const url = new URL(request.url ?? '/', 'http://localhost');
        if (url.pathname.startsWith('/logos/')) {
          const logo = mockLogo(url.pathname);
          response.writeHead(logo ? 200 : 404, { 'content-type': 'image/png' });
          return response.end(logo);
        }
        if (!url.pathname.startsWith('/api/')) return next();
        const { status, body } = handle(url);
        setTimeout(() => {
          response.writeHead(status, { 'content-type': 'application/json' });
          response.end(JSON.stringify(body));
        }, Number(process.env.MOCK_DELAY ?? 0));
      });
    },
  };
}
