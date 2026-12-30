/// <reference types="vitest/config" />
import { defineConfig } from 'vite';
import { mockApi } from './mock/plugin.ts';

export default defineConfig({
  // API_URL points the dev server at a running API instead of the mock.
  plugins: process.env.API_URL ? [] : [mockApi()],
  server: process.env.API_URL ? { proxy: { '/api': process.env.API_URL } } : {},
  worker: { format: 'es' },
  test: { testTimeout: 60_000 }, // whole-page tests need more than the usual 5 s while the computer is busy
  build: {
    // MapLibre alone is larger than the default warning limit.
    chunkSizeWarningLimit: 1500,
  },
});
