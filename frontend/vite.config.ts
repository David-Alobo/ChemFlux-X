import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

// Where the dev server forwards /api requests. 127.0.0.1 rather than localhost so it always
// matches uvicorn's default bind address (localhost can resolve to IPv6 ::1 on macOS).
const apiTarget = process.env.CHEMFLUX_API_PROXY ?? 'http://127.0.0.1:8000';
const proxy = { '/api': { target: apiTarget, changeOrigin: true } };

export default defineConfig({
  plugins: [react()],
  // Ketcher and some of its dependencies still expect Node's process.env and global.
  define: { 'process.env': {}, global: 'globalThis' },
  server: { port: 5173, proxy },
  preview: { port: 5173, proxy },
});
