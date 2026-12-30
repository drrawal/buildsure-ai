import { defineConfig, devices } from '@playwright/test'

const API = 8100
const UI = 'http://localhost:5174'

export default defineConfig({
  testDir: 'e2e',
  outputDir: 'test-results',
  fullyParallel: true,
  workers: 6,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  reporter: [['list']],
  // Uses an installed browser. Set PW_CHANNEL=msedge, or PW_CHANNEL= to use Playwright's own Chromium.
  use: { ...devices['Desktop Chrome'], baseURL: UI, channel: (process.env.PW_CHANNEL ?? 'chrome') || undefined, viewport: { width: 1440, height: 900 }, actionTimeout: 10_000, trace: 'retain-on-failure' },
  webServer: [
    { command: `node e2e/api.mjs ${API} ${UI}`, url: `http://127.0.0.1:${API}/api/v1/health`, timeout: 90_000, reuseExistingServer: false },
    // The production build, so the tests cover what is shipped.
    { command: 'npx vite preview --port 5174', url: UI, env: { API_PROXY_TARGET: `http://127.0.0.1:${API}` }, reuseExistingServer: false },
  ],
})
