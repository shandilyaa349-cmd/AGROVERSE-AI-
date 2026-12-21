import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import ts from "typescript";
import { idPath } from "../src/lib/core.ts";
const source = readFileSync(new URL("../src/lib/api.ts", import.meta.url), "utf8");
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText;
function client() {
  const calls = [];
  const exports = {};
  const require = name => {
    if (name === "./session") {
      const api = async (path, options) => { calls.push({ path, options }); return {}; };
      return { api, publicApi: api };
    }
    if (name === "./core") return { idPath };
    throw new Error("Unexpected module " + name);
  };
  runInNewContext(code, { exports, require, URLSearchParams });
  return { trade: exports.trade, calls };
}
test("marketplace search carries filters and pagination", async () => {
  const { trade, calls } = client();
  await trade.products("basmati", "IN", "rice", 2, "100630", "verified");
  const url = new URL(calls[0].path, "https://test.invalid");
  assert.equal(url.pathname, "/api/v1/products");
  assert.equal(url.searchParams.get("q"), "basmati");
  assert.equal(url.searchParams.get("page"), "2");
  assert.equal(url.searchParams.get("hs_code"), "100630");
});
test("research sends a stable idempotency key and private document reference", async () => {
  const { trade, calls } = client();
  await trade.send("conversation-1", "Compare rice", "research", "retry-key", "document-1");
  assert.equal(calls[0].path, "/api/ask/conversations/conversation-1/messages");
  assert.equal(calls[0].options.headers["Idempotency-Key"], "retry-key");
  assert.equal(calls[0].options.body.attachments[0].document_id, "document-1");
  assert.equal(calls[0].options.body.extra_params.policy_mode, "local_only");
});
test("trade publication and award require explicit confirmation", async () => {
  const { trade, calls } = client();
  await trade.publish("draft-1"); await trade.accept("quote-1");
  assert.equal(calls[0].options.body.confirmed, true);
  assert.equal(calls[1].options.body.confirmed, true);
  assert.equal(calls[1].options.body.status, "accepted");
});
test("account deletion uses the authenticated privacy endpoint", async () => {
  const { trade, calls } = client();
  await trade.deleteAccount("synthetic-password");
  assert.equal(calls[0].path, "/api/v1/privacy/requests");
  assert.equal(calls[0].options.method, "POST");
  assert.equal(calls[0].options.body.request_type, "deletion");
  assert.equal(calls[0].options.body.password, "synthetic-password");
});

test("offensive answer reports use the private support queue after confirmation", async () => {
  const { trade, calls } = client();
  await trade.reportAnswer("message-1", "Synthetic answer");
  assert.equal(calls[0].path, "/api/v1/support/requests");
  assert.equal(calls[0].options.body.topic, "research");
  assert.match(calls[0].options.body.message, /message-1/);
  assert.throws(() => trade.reportAnswer("../other", "text"));
});
