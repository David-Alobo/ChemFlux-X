import react from '@vitejs/plugin-react';
import { defineConfig } from 'vite';

export default defineConfig({
  plugins: [react()],
  // Ketcher and some of its dependencies still expect Node's process.env and global.
  define: { 'process.env': {}, global: 'globalThis' },
  server: { port: 5173 },
});
