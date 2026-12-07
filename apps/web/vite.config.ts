import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  build: {
    // oca-server serves the page from this folder.
    outDir: '../../packages/oca-server/src/oca_server/web',
    emptyOutDir: true,
  },
  server: {
    // While you develop, send the WebSocket to oca-server.
    proxy: {
      '/ws': { target: 'ws://127.0.0.1:8000', ws: true },
    },
  },
})
