import { defineConfig, devices } from '@playwright/test';
import base from './playwright.config';

const chromiumExecutable = process.env.AGROVERSE_MOBILE_CHROMIUM_EXECUTABLE;

// Opt-in, fixture-backed browser emulation. Does not alter desktop CI or its screenshots.
export default defineConfig({
  ...base,
  testMatch: ['**/08-ask-workspace.spec.ts', '**/trade-recovery.spec.ts'],
  grep: /ASK public lead|basmati guidance follows/,
  outputDir: './test-results/mobile-smoke',
  reporter: [['list']],
  use: { ...base.use, serviceWorkers: 'block', video: 'off' },
  projects: [
    {
      name: 'android-chromium-touch',
      use: {
        ...devices['Pixel 7'],
        browserName: 'chromium',
        ...(chromiumExecutable ? {launchOptions: { executablePath: chromiumExecutable }} : {}),
      },
    },
    { name: 'iphone-webkit-touch', use: { ...devices['iPhone 13'], browserName: 'webkit' } },
  ],
});
