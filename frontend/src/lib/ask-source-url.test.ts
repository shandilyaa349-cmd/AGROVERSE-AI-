import { test } from "node:test";
import assert from "node:assert/strict";
import { privateScreenshotUrl, publicSourceUrl } from "./ask-source-url.ts";

test("public source URLs require an explicit HTTP scheme and no credentials", () => {
  assert.equal(publicSourceUrl("https://example.org/contact"), "https://example.org/contact");
  assert.equal(publicSourceUrl("http://example.org"), "http://example.org/");
  for (const value of ["javascript:alert(1)", "data:text/html,test", "//example.org", "https://user:pass@example.org", "https://example.org\\@evil.org", "https://example.org/\nother", "", null]) {
    assert.equal(publicSourceUrl(value), null, String(value));
  }
});

test("private screenshot credentials stay on the configured API download path", () => {
  const origin = "https://api.example.org";
  const path = "/api/v1/files/download/abc.def.ghi";
  assert.equal(privateScreenshotUrl(path, origin), origin + path);
  assert.equal(privateScreenshotUrl(path, origin + "/proxy"), origin + "/proxy" + path);
  for (const value of ["https://evil.example" + path, "//evil.example" + path,
    "/api/v1/files/download/../other", path + "?next=https://evil.example", "/\\\\evil.example"]) {
    assert.equal(privateScreenshotUrl(value, origin), null);
  }
});
