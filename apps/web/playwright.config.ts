import { defineConfig, devices } from '@playwright/test';

// Not the dev ports: these servers are seeded and thrown away with the run.
const API = 'http://localhost:8021';
const WEB = 'http://localhost:4221';

export default defineConfig({
  testDir: './e2e',
  outputDir: '../../dist/e2e/results',
  // Every spec shares one database.
  workers: 1,
  reporter: [['list']],
  use: {
    ...devices['Desktop Chrome'],
    baseURL: WEB,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [
    { name: 'desktop', use: { viewport: { width: 1360, height: 900 } } },
    {
      name: 'phone',
      testMatch: 'layout.spec.ts',
      use: { viewport: { width: 390, height: 844 } },
    },
    {
      name: 'wide',
      testMatch: 'layout.spec.ts',
      use: { viewport: { width: 1920, height: 1080 } },
    },
  ],
  webServer: [
    {
      // Seeds the database first: globalSetup would run too late for that.
      command: 'task dev:e2e:api',
      url: `${API}/livez`,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: 'task dev:e2e:web',
      url: WEB,
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
});
