import test from "node:test";
import assert from "node:assert/strict";
globalThis.__DEV__ = true;
process.env.EXPO_PUBLIC_API_ORIGIN = "https://api.example.test";
const { request, ApiError } = await import("../src/lib/http.ts");
test("authenticated requests serialize bodies and keep tokens in headers", async t => {
  const fetch = t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "https://api.example.test/api/v1/example");
    assert.equal(options.headers.Authorization, "Bearer test-token");
    assert.equal(options.headers["Content-Type"], "application/json");
    assert.deepEqual(JSON.parse(options.body), { quantity: 12 });
    return new Response(JSON.stringify({ ok: true }), { status: 200 });
  });
  assert.deepEqual(await request("/api/v1/example", { method: "POST", token: "test-token", body: { quantity: 12 } }), { ok: true });
  assert.equal(fetch.mock.callCount(), 1);
});
test("API errors retain status and unsafe paths are rejected", async t => {
  t.mock.method(globalThis, "fetch", async () => new Response(JSON.stringify({ detail: "Access denied." }), { status: 403 }));
  await assert.rejects(request("/api/v1/private"), e => e instanceof ApiError && e.status === 403);
  await assert.rejects(request("//other.example/api"), /Invalid API path/);
});
test("network failures are reported without exposing tokens", async t => {
  t.mock.method(globalThis, "fetch", async () => { throw new Error("internal detail"); });
  await assert.rejects(request("/api/v1/private", { token: "test-token" }), e => !e.message.includes("test-token") && !e.message.includes("internal detail"));
});
