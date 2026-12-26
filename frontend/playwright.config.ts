import { defineConfig, devices } from '@playwright/test'

const port = 8123
const executablePath = process.env.CHROMIUM_PATH

export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  workers: 1,
  use: { baseURL: `http://127.0.0.1:${port}`, launchOptions: { executablePath } },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } },
    { name: 'mobile', use: { ...devices['Pixel 7'] } },
  ],
  webServer: {
    // Needs the backend installed and `npm run build` done first.
    command: `erasureproof serve --port ${port}`,
    url: `http://127.0.0.1:${port}/api/health`,
    env: { ERASUREPROOF_DATA_DIR: 'test-results/data', ERASUREPROOF_PACE_MS: '40' },
    reuseExistingServer: false,
  },
})
