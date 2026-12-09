import { chromium } from '@playwright/test';
import * as fs from 'fs';
import * as path from 'path';
import { execSync } from 'child_process';
import { fileURLToPath } from 'url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = path.resolve(__dirname, '..', '..');
const FRONTEND_URL = process.env.E2E_FRONTEND_URL || 'http://127.0.0.1:3001';
const BASELINE_DIR = path.resolve(__dirname, 'screenshots', 'baseline-freeze');
const CURRENT_DIR = path.resolve(__dirname, 'screenshots', 'post-ask-freeze');

const VIEWPORTS = [
  { name: '1440x900', width: 1440, height: 900 },
  { name: '768x1024', width: 768, height: 1024 },
  { name: '375x812', width: 375, height: 812 },
];

const FROZEN_ROUTES = [
  '/',
  '/categories',
  '/products',
  '/suppliers',
  '/buyers',
  '/rfqs',
  '/trade-intelligence',
  '/auth/login',
  '/dashboard',
  '/admin',
];

const FORBIDDEN_FROZEN_EDITS = [
  'frontend/src/app/globals.css',
  'frontend/src/app/layout.tsx',
  'frontend/src/components/Footer.tsx',
  'frontend/src/components/ProductCard.tsx',
  'frontend/src/components/CompanyCard.tsx',
  'frontend/src/components/TurnstileField.tsx',
  'frontend/src/components/StatusBadges.tsx',
  'frontend/src/components/StateFeedback.tsx',
  'frontend/src/components/ConsentBanner.tsx',
];

function verifyGitFreezeBoundary() {
  const diffOut = execSync(
    'git diff --name-only v1.0.0-pre-ask-freeze -- frontend/src/',
    { cwd: REPO_ROOT, encoding: 'utf-8' }
  )
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);

  const violations = [];
  for (const file of diffOut) {
    if (FORBIDDEN_FROZEN_EDITS.includes(file)) {
      violations.push(`Frozen file modified: ${file}`);
    } else if (
      file !== 'frontend/src/components/Navbar.tsx' &&
      !file.startsWith('frontend/src/app/ask/') &&
      !file.startsWith('frontend/src/components/ask/') &&
      !file.startsWith('frontend/src/lib/ask-')
    ) {
      violations.push(`Unexpected existing frontend/src edit: ${file}`);
    }
  }
  return { modifiedFiles: diffOut, violations };
}

async function captureAndCheckOverflow() {
  fs.mkdirSync(CURRENT_DIR, { recursive: true });
  const browser = await chromium.launch();
  const results = [];
  try {
    for (const vp of VIEWPORTS) {
      const context = await browser.newContext({ viewport: { width: vp.width, height: vp.height } });
      const page = await context.newPage();
      for (const route of FROZEN_ROUTES) {
        const safe = route === '/' ? 'home' : route.replace(/^\//, '').replace(/\//g, '_');
        const filename = `${safe}-${vp.name}.png`;
        await page.goto(`${FRONTEND_URL}${route}`, { waitUntil: 'networkidle', timeout: 30_000 });
        await page.waitForTimeout(300);
        const overflow = await page.evaluate(
          () => document.documentElement.scrollWidth - document.documentElement.clientWidth
        );
        const dest = path.join(CURRENT_DIR, filename);
        await page.screenshot({ path: dest, fullPage: true });
        const baselineExists = fs.existsSync(path.join(BASELINE_DIR, filename));
        const baselineBytes = baselineExists ? fs.statSync(path.join(BASELINE_DIR, filename)).size : 0;
        const currentBytes = fs.statSync(dest).size;
        results.push({ route, viewport: vp.name, overflow, baselineExists, baselineBytes, currentBytes });
      }
      await context.close();
    }
  } finally {
    await browser.close();
  }
  return results;
}

async function main() {
  const gitCheck = verifyGitFreezeBoundary();
  const visualResults = await captureAndCheckOverflow();
  const overflowFailures = visualResults.filter((r) => r.overflow > 2);
  const missingBaseline = visualResults.filter((r) => !r.baselineExists);

  console.log(JSON.stringify({
    gitModifiedFrontendSrc: gitCheck.modifiedFiles,
    gitFreezeViolations: gitCheck.violations,
    capturedCount: visualResults.length,
    overflowFailures,
    missingBaseline,
  }, null, 2));

  if (gitCheck.violations.length > 0 || overflowFailures.length > 0 || missingBaseline.length > 0) {
    process.exit(1);
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
