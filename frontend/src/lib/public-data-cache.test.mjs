import test from "node:test";
import assert from "node:assert/strict";
import {
  invalidatePublicData, isCacheablePublicPath, publicCacheGeneration, readPublicData, storePublicData,
} from "./public-data-cache.ts";

test("only public marketplace paths can be cached", () => {
  assert.equal(isCacheablePublicPath("/products?q=rice"), true);
  for (const path of ["/ask/conversations", "/orders", "/companies/abc", "https://example.com/products"]) {
    assert.equal(isCacheablePublicPath(path), false);
    storePublicData(path, "private", publicCacheGeneration());
    assert.equal(readPublicData(path), undefined);
  }
});

test("isolates locales, expires entries and discards responses from before a mutation", () => {
  invalidatePublicData();
  const generation = publicCacheGeneration();
  storePublicData("/products", { items: [] }, generation, "en", 100);
  assert.deepEqual(readPublicData("/products", "en", 101), { items: [] });
  assert.equal(readPublicData("/products", "hi", 101), undefined);
  assert.equal(readPublicData("/products", "en", 15100), undefined);
  invalidatePublicData();
  storePublicData("/products", "stale", generation);
  assert.equal(readPublicData("/products"), undefined);
});
