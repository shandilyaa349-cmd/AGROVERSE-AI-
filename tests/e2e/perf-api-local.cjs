// Controlled loopback-only HTTP latency sample. All requests are read-only.
const fs = require("node:fs");
const path = require("node:path");
const { performance } = require("node:perf_hooks");
const base = process.env.PERF_API || "http://127.0.0.1:8002";
if (!["127.0.0.1", "localhost"].includes(new URL(base).hostname)) throw Error("Loopback only");

async function main() {
  const output = {};
  for (const endpoint of ["/health", "/ready", "/api/v1/products?page_size=20", "/api/v1/companies?page_size=20"]) {
    const times = [];
    let failures = 0;
    for (let batch = 0; batch < 8; batch++) await Promise.all(Array.from({ length: 4 }, async () => {
      const start = performance.now();
      try {
        const response = await fetch(base + endpoint, { signal: AbortSignal.timeout(15000) });
        await response.arrayBuffer();
        if (!response.ok) failures++;
      } catch { failures++; }
      times.push(performance.now() - start);
    }));
    times.sort((a, b) => a - b);
    output[endpoint] = { n: times.length, concurrency: 4, failures,
      p50_ms: +times[15].toFixed(2), p95_ms: +times[30].toFixed(2) };
  }
  const out = path.resolve(__dirname, "../../artifacts/performance/api-after.json");
  fs.mkdirSync(path.dirname(out), { recursive: true });
  fs.writeFileSync(out, JSON.stringify(output, null, 2));
  console.log(JSON.stringify(output));
}
main().catch(e => { console.error(e.message); process.exitCode = 1; });
