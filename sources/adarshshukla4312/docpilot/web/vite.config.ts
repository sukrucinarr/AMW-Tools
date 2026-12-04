import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// Dev: the React app runs on :5173 and proxies the FastAPI routes to :8000,
// so the browser sees one origin and needs no CORS during development.
const API = process.env.DOCPILOT_API_URL ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { '@': path.resolve(__dirname, './src') },
  },
  server: {
    proxy: {
      '/health': API,
      '/filings': API,
      '/query': API,
      '/conversations': API,
    },
  },
})
