import test from "node:test";
import assert from "node:assert/strict";
import { safeOrigin, externalUrl, validateFile, formatMoney, formatDate, idPath, listItems } from "../src/lib/core.ts";
test("API origins require HTTPS outside local development", () => {
  assert.equal(safeOrigin("http://10.0.2.2:8001", true), "http://10.0.2.2:8001");
  assert.equal(safeOrigin("https://api.acme-corp.com", false), "https://api.acme-corp.com");
  for (const url of ["http://example.com", "http://127.0.0.1:8001", "https://user:secret@example.com", "https://example.com/api",
    "https://localhost", "https://127.0.0.1", "https://192.168.1.2", "https://[::1]", "https://api.local",
    "https://example.com", "https://localhost.", "https://api.local."]) {
    assert.throws(() => safeOrigin(url, false));
  }
});
test("source links only accept credential-free HTTPS", () => {
  assert.equal(externalUrl("javascript:alert(1)"), null);
  assert.equal(externalUrl("https://user@example.com"), null);
  assert.equal(externalUrl("https://example.com"), "https://example.com/");
});
test("files are limited by type and size", () => {
  assert.equal(validateFile("rice.PDF", 1024), null);
  assert.ok(validateFile("script.exe", 10));
  assert.ok(validateFile("report.pdf", 11 * 1024 * 1024));
});
test("original currencies and missing dates are preserved", () => {
  assert.match(formatMoney("1234.5", "AED", "en"), /^AED /);
  assert.equal(formatMoney("bad", "USD", "en"), "Unavailable");
  assert.equal(formatDate(null, "en"), "Not recorded");
  assert.throws(() => idPath("../private"));
  assert.deepEqual(listItems({ items: [1] }), [1]);
});
