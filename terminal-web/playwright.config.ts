import {defineConfig} from '@playwright/test'

export default defineConfig({
  testDir: 'tests',
  timeout: 45_000,
  workers: 1,
  use: {
    baseURL: process.env.FRI_TEST_URL ?? 'http://127.0.0.1:3000',
    launchOptions: process.env.FRI_CHROMIUM ? {executablePath: process.env.FRI_CHROMIUM} : {},
    viewport: {width: 1440, height: 960},
  },
})
