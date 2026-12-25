const { chromium } = require('@playwright/test'), fs = require('fs'), os = require('os');
const burst = process.argv.includes('--burst');
const paced = process.argv.includes('--rfq');
const { fixture, call, routeLocal, out, web } = require('./b05-local.cjs');
async function main() {
    const user = await fixture(process.argv.includes('--api'));
    const form = new FormData();
    form.set('file', new Blob(['Synthetic rice order B05 requires 100 tonnes of basmati rice for delivery to Dubai.'], { type: 'text/plain' }), 'b05-rice.txt');
    const doc = await call('/api/ask/documents', form);
    async function ask() {
        const c = await call('/api/ask/conversations', { title: 'Synthetic rice' });
        const start = performance.now();
        const m = await call('/api/ask/conversations/' + c.id + '/messages', { content: 'According to the attached synthetic record, what is the rice order quantity?', attachments: [{ document_id: doc.id, name: 'b05-rice.txt', kind: 'document' }], extra_params: { policy_mode: 'local_only' } });
        const submitted = performance.now() - start;
        for (let i = 0; i < 100; i++) {
            const j = await call('/api/ask/jobs/' + m.job.id);
            if (JSON.stringify(j.result_summary?.document_citations || []).includes(doc.id))
                return { submitted, evidence: performance.now() - start, id: m.job.id, polls: i + 1, status: j.status };
            if (j.status === 'failed')
                throw Error('job failed');
            await new Promise(r => setTimeout(r, 150));
        }
        throw Error('evidence timeout');
    }
    const report = { started: new Date(), host: [os.type(), os.release(), os.arch(), os.cpus()[0].model, os.cpus().length, Math.round(os.totalmem() / 2 ** 30)], node: process.version, playwright: require('@playwright/test/package.json').version, web, api: 'http://127.0.0.1:8004', fixture: doc.id, apiSamples: {}, jobs: [], pages: {}, errors: [] };
    function save() { fs.writeFileSync(out + (process.argv.includes('--api') ? 'api.json' : burst ? 'burst.json' : paced ? 'rfq.json' : 'pages.json'), JSON.stringify(report, null, 2)); }
    if (process.argv.includes("--api")) {
        for (const path of ['/ready', '/api/v1/products?q=rice', '/api/ask/conversations', '/api/v1/rfqs']) {
            const times = report.apiSamples[path] = [];
            for (let i = -1; i < 20; i++) {
                const start = performance.now();
                await call(path);
                if (i >= 0)
                    times.push(performance.now() - start);
            }
            save();
            console.log(path, times.length);
        }
        for (let i = -1; i < 20; i++) {
            const tick = performance.now();
            const j = await ask();
            if (i >= 0)
                report.jobs.push(j);
            save();
            await new Promise(r => setTimeout(r, Math.max(0, 8000 - (performance.now() - tick))));
        }
        console.log('citations', report.jobs.length);
        return;
    }
    const browser = await chromium.launch();
    report.browser = browser.version();
    try {
        for (const [device, width, height] of [['desktop', 1440, 900], ['mobile', 375, 812]]) {
            for (const path of paced || burst ? ['/rfqs'] : ['/auth/login', '/products?q=rice', '/ask', '/rfqs']) {
                if (path === '/rfqs' && !paced)
                    await new Promise(r => setTimeout(r, 61000));
                const times = report.pages[device + ' ' + path] = [];
                for (let i = -1; i < 20; i++) {
                    if (path === '/rfqs' && !burst)
                        await new Promise(r => setTimeout(r, 4000));
                    const ctx = await browser.newContext({ viewport: { width, height }, isMobile: device === 'mobile', hasTouch: device === 'mobile', deviceScaleFactor: 1, serviceWorkers: 'block', locale: 'en-US' });
                    if (['/ask', '/rfqs'].includes(path))
                        await ctx.addInitScript(({ a, b }) => { localStorage.setItem('agroverse_access_token', a); localStorage.setItem('agroverse_refresh_token', b); }, { a: user.access_token, b: user.refresh_token });
                    await routeLocal(ctx);
                    const page = await ctx.newPage();
                    page.on('response', r => {
                        if (r.status() >= 400)
                            report.errors.push([device, path, i, r.status(), new URL(r.url()).pathname]);
                    });
                    page.on('requestfailed', r => report.errors.push([device, path, i, r.failure().errorText, new URL(r.url()).pathname]));
                    const res = await page.goto(web + path, { waitUntil: 'load' });
                    if (!res.ok() || new URL(page.url()).pathname !== path.split('?')[0])
                        throw Error('navigation ' + path);
                    await page.waitForFunction(() => performance.getEntriesByType('navigation')[0]?.loadEventEnd > 0);
                    const t = await page.evaluate(() => { const n = performance.getEntriesByType('navigation')[0]; return { load: n.loadEventEnd, ttfb: n.responseStart }; });
                    await page.locator('h1').first().waitFor({ state: 'visible', timeout: 10000 });
                    await page.waitForTimeout(250);
                    if (i >= 0)
                        times.push(t);
                    await ctx.close();
                    save();
                }
                console.log(device, path, times.length);
            }
        }
    }
    finally {
        await browser.close();
        report.finished = new Date();
        save();
    }
    if (report.errors.length)
        throw Error('Browser requests failed. Check the saved report.');
}
main().catch(e => { console.error(e.message); process.exitCode = 1; });
