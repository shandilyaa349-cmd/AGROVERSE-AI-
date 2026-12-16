import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import ts from "typescript";

const source = readFileSync(new URL("../src/lib/session.ts", import.meta.url), "utf8");
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;

function fixture() {
  const calls = [], values = new Map(), removed = [];
  class ApiError extends Error {
    constructor(status, message) { super(message); this.status = status; }
  }
  let refreshFails = false;
  const request = async (path, options) => {
    calls.push({ path, options });
    if (path.endsWith("/refresh")) {
      if (refreshFails) throw new ApiError(401, "Expired");
      return { access_token: "new-access", refresh_token: "new-refresh" };
    }
    if (path.endsWith("/private") && options.token === "old-access") throw new ApiError(401, "Expired");
    return { ok: true };
  };
  const storage = {
    WHEN_UNLOCKED_THIS_DEVICE_ONLY: 1,
    setItemAsync: async (key, value) => { values.set(key, value); },
    getItemAsync: async key => values.get(key) || null,
    deleteItemAsync: async key => { values.delete(key); }
  };
  const exports = {};
  const require = name => {
    if (name === "expo-secure-store") return storage;
    if (name === "./http") return { ApiError, request, origin: "https://api.example.test" };
    if (name === "./localDraft") return { removeLocalDraft: async session => { removed.push(session); } };
    throw new Error(name);
  };
  runInNewContext(code, { exports, require });
  return { session: exports, calls, values, removed, failRefresh: () => { refreshFails = true; } };
}
test("parallel expired access requests share one refresh and logout clears secure storage", async () => {
  const f = fixture();
  await f.session.setSession({ access_token: "old-access", refresh_token: "old-refresh" });
  await Promise.all([f.session.api("/api/v1/private"), f.session.api("/api/v1/private")]);
  assert.equal(f.calls.filter(c => c.path.endsWith("/refresh")).length, 1);
  assert.equal(f.values.get("agroverse.refresh.v1"), "new-refresh");
  await f.session.logout();
  assert.equal(f.values.size, 0);
  assert.equal(f.removed.length, 1);
  assert.equal(f.calls.at(-1).path, "/api/v1/auth/logout");
  await assert.rejects(f.session.api("/api/v1/private"), /Sign in/);
});
test("revoked refresh clears local session and prevents further access", async () => {
  const f = fixture();
  await f.session.setSession({ access_token: "old-access", refresh_token: "old-refresh" });
  f.failRefresh();
  await assert.rejects(f.session.api("/api/v1/private"), /session expired/);
  assert.equal(f.values.size, 0);
  await assert.rejects(f.session.api("/api/v1/private"), /Sign in/);
});
