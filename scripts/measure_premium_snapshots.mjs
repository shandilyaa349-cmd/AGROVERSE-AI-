import { createRequire } from 'node:module';
import path from 'node:path';
import fs from 'node:fs/promises';

const root = path.resolve(import.meta.dirname, '..');
const require = createRequire(path.join(root, 'tests/e2e/package.json'));
const { chromium } = require('playwright');
const frontend = path.join(root, 'frontend');
const output = path.join(root, 'tmp/premium-qa');
await fs.mkdir(output, { recursive: true });
// Both builds must be local Next.js output directories under frontend/.
const baseline = process.env.PREMIUM_BASELINE_BUILD || '.next';
const candidate = process.env.PREMIUM_CANDIDATE_BUILD || '.next-premium-check';
if (![baseline, candidate].every(name => /^\.next(?:-[a-zA-Z0-9-]+)?$/.test(name))) {
  throw new Error('Build names must be .next or .next-<name>.');
}
const types = { '.js':'text/javascript', '.css':'text/css', '.html':'text/html', '.json':'application/json',
  '.woff2':'font/woff2', '.webp':'image/webp', '.png':'image/png', '.jpg':'image/jpeg', '.svg':'image/svg+xml', '.ico':'image/x-icon' };
const browser = await chromium.launch({ channel:'msedge', headless:true });
try {
  const widths = (process.env.AUDIT_WIDTHS || "375,390,430,768,1024,1440").split(",").map(Number);
  const repeats = Number(process.env.AUDIT_REPEATS || 1);
  if (!widths.every(w => [375,390,430,768,1024,1440].includes(w)) || !Number.isInteger(repeats) || repeats < 1 || repeats > 5) {
    throw new Error("Invalid audit widths or repeat count.");
  }
  for (let run = 1; run <= repeats; run++) {
  for (const [phase, build] of [['before', baseline], ['after', candidate]]) {
    if (process.env.AUDIT_PHASE && process.env.AUDIT_PHASE !== phase) continue;
    for (const width of widths) {
      const context = await browser.newContext({ viewport:{width,height:900}, serviceWorkers:'block' });
      await context.addInitScript(() => {
        window.__audit = { lcp:0, cls:0 };
        try { new PerformanceObserver(l => { for (const e of l.getEntries()) window.__audit.lcp=e.startTime; }).observe({type:'largest-contentful-paint',buffered:true}); } catch {}
        try { new PerformanceObserver(l => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__audit.cls+=e.value; }).observe({type:'layout-shift',buffered:true}); } catch {}
      });
      let jsBytes = 0;
      let imageBytes = 0;
      let apiRequests = 0;
      await context.route('**/*', async route => {
        const url = new URL(route.request().url());
        if (url.pathname.startsWith('/api/')) {
          apiRequests++;
          return route.fulfill({status:200,json:[],headers:{
          'access-control-allow-origin':'*','access-control-allow-methods':'GET,POST,PUT,PATCH,DELETE,OPTIONS',
          'access-control-allow-headers':'authorization,content-type,x-request-id' }});
        }
        if (url.origin !== 'http://127.0.0.1:3055') return route.abort();
        let file;
        if (url.pathname === '/_next/image') {
          const source=url.searchParams.get('url');
          if (!source || !source.startsWith('/') || source.startsWith('//')) return route.abort();
          file=path.join(frontend,'public',source);
        }
        else if (url.pathname.startsWith('/_next/static/')) file=path.join(frontend,build,url.pathname.slice('/_next/'.length));
        else if (url.pathname === '/') file=path.join(frontend,build,'server/app/index.html');
        else file=path.join(frontend,'public',url.pathname);
        const allowed = [path.join(frontend,build),path.join(frontend,'public')].some(base=>path.resolve(file).startsWith(path.resolve(base)+path.sep));
        if (!allowed) return route.abort();
        try {
          const body=await fs.readFile(file);
          if (file.endsWith('.js')) jsBytes+=body.length;
          if (/\.(webp|png|jpe?g|svg|ico)$/i.test(file)) imageBytes+=body.length;
          return route.fulfill({status:200,contentType:types[path.extname(file)] || 'application/octet-stream',body});
        } catch { return route.fulfill({status:404,body:'Not found'}); }
      });
      const page=await context.newPage(); const errors=[]; page.on('pageerror',e=>errors.push(e.message));
      await page.goto('http://127.0.0.1:3055/',{waitUntil:'networkidle',timeout:60000});
      await page.waitForTimeout(400);
      const metrics=await page.evaluate(()=>({lcp:Math.round(window.__audit.lcp),cls:+window.__audit.cls.toFixed(3),
        dom:Math.round(performance.getEntriesByType('navigation')[0].domContentLoadedEventEnd),
        overflow:document.documentElement.scrollWidth>innerWidth+1}));
      console.log(JSON.stringify({run,phase,width,...metrics,jsBytes,imageBytes,apiRequests,errors}));
      if (process.env.AUDIT_SCREENSHOTS !== "0" && [390,1440].includes(width)) await page.screenshot({path:path.join(output,`snapshot-${phase}-home-${width}.png`),fullPage:true});
      await context.close();
    }
  }
  }
} finally { await browser.close(); }
