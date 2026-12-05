import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: 'tests/e2e',
  use: { baseURL: 'http://127.0.0.1:8790', trace: 'retain-on-failure' },
  webServer: {
    command: 'pnpm jev-cache demo --serve --port 8790',
    url: 'http://127.0.0.1:8790/health/live',
    reuseExistingServer: !process.env.CI,
  },
  reporter: [['list'], ['html', { open: 'never' }]],
});
