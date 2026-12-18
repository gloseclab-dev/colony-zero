import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { colonyProxy } from './vite.proxy.mjs';

export default defineConfig({
  plugins: [react()],
  cacheDir: process.env.COLONY_VITE_CACHE_DIR ?? 'node_modules/.vite',
  server: {
    host: '127.0.0.1',
    port: 5173,
    proxy: colonyProxy,
  },
});
