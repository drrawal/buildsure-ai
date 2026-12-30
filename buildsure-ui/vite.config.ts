import path from 'node:path'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { loadEnv } from 'vite'
import { defineConfig } from 'vitest/config'

export default defineConfig(({ mode }) => {
  const target = loadEnv(mode, process.cwd(), '').API_PROXY_TARGET || 'http://127.0.0.1:8000'
  const proxy = { '/api': { target }, '/mcp': { target }, '/.well-known/oauth-protected-resource': { target } }
  return {
    plugins: [react(), tailwindcss()],
    resolve: { alias: { '@': path.resolve(import.meta.dirname, 'src') } },
    // Builds and browser tests write thousands of files here. Watching them made a long running server use all memory.
    server: { port: 5173, strictPort: true, proxy, watch: { ignored: ['**/dist/**', '**/test-data/**', '**/test-results/**'] } },
    preview: { port: 4173, strictPort: true, proxy },
    test: {
      environment: 'jsdom',
      setupFiles: ['./src/test/setup.ts'],
      include: ['src/**/*.test.{ts,tsx}'],
      css: false,
      env: { VITE_API_BASE_URL: 'http://localhost' },
    },
  }
})
