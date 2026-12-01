import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/api/agent': { target: 'http://127.0.0.1:8000', timeout: 0, proxyTimeout: 0 },
      '/api': { target: 'http://127.0.0.1:8000', timeout: 300000, proxyTimeout: 300000 },
    },
  },
});
