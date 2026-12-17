import react from '@vitejs/plugin-react';
// From vitest/config rather than vite, so the `test` block below is type-checked too.
import { defineConfig } from 'vitest/config';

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

  // Tests live in tests/, mirroring backend/tests/. The default environment stays `node`,
  // which is all the pure modules (route.ts, result.ts, spectra.ts) need and keeps them
  // fast; the files that render a component ask for jsdom with a `@vitest-environment`
  // docblock of their own. Ketcher and NMRium are stubbed per test file rather than here,
  // so a stub is visible in the test that relies on it.
  test: {
    environment: 'node',
    include: ['tests/**/*.test.{ts,tsx}'],
    restoreMocks: true,
  },
});
