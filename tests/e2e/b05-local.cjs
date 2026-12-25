const fs = require('fs'), crypto = require('crypto');
const api = 'http://127.0.0.1:8004', web = 'http://127.0.0.1:3001', out = '../../tmp/B05-recheck/';
fs.mkdirSync(out, { recursive: true });
let token;
async function call(path, data) {
    const form = data instanceof FormData;
    const r = await fetch(api + path, { method: data ? 'POST' : 'GET', headers: { ...(token ? { Authorization: 'Bearer ' + token } : {}), ...(!form && data ? { 'Content-Type': 'application/json' } : {}) }, body: form ? data : JSON.stringify(data), signal: AbortSignal.timeout(30000) });
    if (!r.ok)
        throw Error(path + ' HTTP ' + r.status);
    return r.json();
}
async function fixture(simulatedTrial) {
    if ((await call('/health')).environment !== 'test')
        throw Error('requires test');
    const user = await call('/api/v1/auth/register', { email: crypto.randomUUID() + '@b05.example', password: 'QA!7' + crypto.randomUUID(), full_name: 'Synthetic Buyer', org_name: 'Synthetic B05', org_type: 'buyer', country_code: 'IN' });
    token = user.access_token;
    if (!simulatedTrial)
        return user;
    const plans = await call('/api/v1/billing/plans');
    if (!plans.preview || plans.live_payments !== false)
        throw Error('test simulation required');
    const trial = await fetch(api + '/api/v1/billing/subscription/trial', { method: 'POST', headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json', 'Idempotency-Key': crypto.randomUUID() }, body: JSON.stringify({ plan: 'pro_buyer' }) });
    if (!trial.ok)
        throw Error('Simulated trial unavailable ' + trial.status);
    return user;
}
async function routeLocal(ctx) {
    await ctx.route('**/*', r => r.request().url().startsWith('http://127.0.0.1:8003/') ? r.continue({ url: r.request().url().replace(':8003/', ':8004/') }) : new URL(r.request().url()).origin === web ? r.continue() : r.abort());
}
module.exports = { call, fixture, routeLocal, out, web };
