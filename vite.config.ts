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
    // Vite listens only on localhost. Accept any Host header, so the dev
    // server also works behind a forwarder like `tailscale serve`.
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
