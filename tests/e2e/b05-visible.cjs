const { chromium } = require('@playwright/test'), fs = require('fs'), os = require('os');
const { fixture, routeLocal, out, web } = require('./b05-local.cjs');
async function main() {
    const user = await fixture(true);
    const result = { started: new Date(), samples: [], errors: [], host: os.cpus()[0].model };
    const save = () => fs.writeFileSync(out + 'visible.json', JSON.stringify(result, null, 2));
    const browser = await chromium.launch();
    try {
        result.browser = browser.version();
        for (let i = -1; i < 20; i++) {
            const begin = performance.now();
            const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, serviceWorkers: 'block' });
            await ctx.addInitScript(({ a, b }) => { localStorage.setItem('agroverse_access_token', a); localStorage.setItem('agroverse_refresh_token', b); }, { a: user.access_token, b: user.refresh_token });
            await routeLocal(ctx);
            const p = await ctx.newPage();
            p.on('response', r => { if (r.status() >= 400)
                result.errors.push([i, r.status(), new URL(r.url()).pathname]); });
            p.on('requestfailed', r => { if (r.failure().errorText !== 'net::ERR_ABORTED')
                result.errors.push([i, r.failure().errorText, new URL(r.url()).pathname]); });
            await p.goto(web + '/ask', { waitUntil: 'networkidle' });
            await p.locator('.ask-composer input[type=file]').first().setInputFiles({ name: 'b05-rice.txt', mimeType: 'text/plain', buffer: Buffer.from('Synthetic rice order B05 requires 100 tonnes of basmati rice for delivery to Dubai.') });
            await p.locator('[aria-label="Remove b05-rice.txt"]').first().waitFor({ timeout: 8000 });
            await p.locator('#ask-goal').fill('According to the attached synthetic record, what is the rice order quantity?');
            await p.evaluate(() => {
                document.addEventListener('keydown', event => {
                    if (event.key === 'Enter')
                        window.b05Start = performance.now();
                }, { capture: true, once: true });
            });
            const response = p.waitForResponse(r => r.url().endsWith('/messages') && r.request().method() === 'POST');
            await p.locator('#ask-goal').press('Enter');
            const reply = await response;
            if (!reply.ok())
                throw Error('ASK ' + reply.status);
            const job = (await reply.json()).job.id;
            const timing = await p.evaluate(async () => {
                const frame = () => new Promise(resolve => requestAnimationFrame(resolve));
                while (performance.now() - window.b05Start < 20000) {
                    await frame();
                    const article = document.querySelector('.ask-message.is-assistant:last-of-type');
                    if (!article || !article.innerText.includes('b05-rice.txt'))
                        continue;
                    const walker = document.createTreeWalker(article, NodeFilter.SHOW_TEXT);
                    let node;
                    while ((node = walker.nextNode())) {
                        const pos = node.data.indexOf('100 tonnes');
                        if (pos < 0)
                            continue;
                        const range = document.createRange();
                        range.setStart(node, pos);
                        range.setEnd(node, pos + 10);
                        const visible = () => {
                            const r = range.getBoundingClientRect();
                            const top = document.elementFromPoint(r.x + r.width / 2, r.y + r.height / 2);
                            return r.width > 0 && r.height > 0 && r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth && top && node.parentElement.contains(top) && node.parentElement.checkVisibility({ opacityProperty: true, visibilityProperty: true });
                        };
                        const dom = performance.now() - window.b05Start;
                        const scrolled = !visible();
                        if (scrolled)
                            node.parentElement.scrollIntoView({ block: 'center', behavior: 'instant' });
                        await frame();
                        await frame();
                        if (visible())
                            return { dom, visible: performance.now() - window.b05Start, scrolled };
                    }
                }
                throw Error('No visible evidence');
            });
            if (i >= 0)
                result.samples.push({ job, ...timing });
            console.log(i, timing);
            if (i === 0)
                await p.screenshot({ path: out + 'visible.png' });
            await ctx.close();
            save();
            await new Promise(r => setTimeout(r, Math.max(0, 8000 - (performance.now() - begin))));
        }
        if (result.samples.length !== 20 || result.errors.length)
            throw Error('Incomplete or failed browser samples');
    }
    finally {
        result.finished = new Date();
        await browser.close();
        save();
    }
}
main().catch(e => { console.error(e.message); process.exitCode = 1; });
