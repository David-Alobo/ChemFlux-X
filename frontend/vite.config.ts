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

  // Tests live in tests/, mirroring backend/tests/. They cover the importable modules
  // (src/api.ts, src/result.ts, src/spectra.ts), not the React components, so no DOM
  // environment is needed and the suite stays fast. Rendering tests would need jsdom plus
  // Ketcher and NMRium stubs; that is a Phase 1 job.
  test: {
    environment: 'node',
    include: ['tests/**/*.test.ts'],
  },
});
