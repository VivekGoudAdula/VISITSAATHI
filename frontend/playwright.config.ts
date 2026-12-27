import { defineConfig } from '@playwright/test'

if (!process.env.TEST_BOARD_URL) throw new Error('Run tests/run.py to isolate test data first.')

export default defineConfig({
  testDir: 'tests',
  workers: 1,
  timeout: 180000,
  expect: { timeout: 30000 },
  use: {
    baseURL: process.env.TEST_BOARD_URL,
    channel: 'chrome',
    screenshot: 'only-on-failure',
    viewport: { width: 1366, height: 850 },
    navigationTimeout: 90000,
    actionTimeout: 30000,
  },
})
