import { resolve } from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"

// https://vite.dev/config/
// The web client lives in client/, but package.json and this file stay at
// the repository root, like pyproject.toml for the Python side.
export default defineConfig({
  root: "client",
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
  plugins: [react(), tailwindcss()],
  server: {
    // Always use 5173. If it is in use, stop with an error instead of moving
    // to another port, so `mise run dev` never shows the wrong URL.
    port: 5173,
    strictPort: true,
    // Vite listens only on localhost. Accept any Host header, so the dev
    // server also works behind a forwarder (a reverse proxy).
    allowedHosts: true,
    // Send API calls to the FastAPI app, so the browser sees one origin.
    proxy: {
      "/api": "http://127.0.0.1:8000",
    },
  },
  resolve: {
    alias: {
      "@": resolve(import.meta.dirname, "./client/src"),
    },
  },
})
