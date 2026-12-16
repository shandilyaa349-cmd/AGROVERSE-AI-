import assert from "node:assert/strict";
import test from "node:test";
import { indexingEnabled, listingMetadata, publicMetadata, siteOrigin } from "./seo.ts";

test("indexing requires an approved production origin and explicit opt-in", async () => {
  const keys = ["NEXT_PUBLIC_SITE_URL", "NEXT_PUBLIC_DEPLOYMENT_ENV", "NEXT_PUBLIC_SEARCH_INDEXING"] as const;
  const previous = keys.map(key => process.env[key]);
  try {
    process.env.NEXT_PUBLIC_SITE_URL = "https://market.agroverse.org";
    process.env.NEXT_PUBLIC_DEPLOYMENT_ENV = "staging";
    process.env.NEXT_PUBLIC_SEARCH_INDEXING = "enabled";
    assert.equal(indexingEnabled(), false);
    assert.deepEqual((await listingMetadata("products", "not-an-id")).robots, { index: false, follow: false });
    process.env.NEXT_PUBLIC_DEPLOYMENT_ENV = "production";
    assert.equal(indexingEnabled(), true);
    assert.equal(publicMetadata("/about", "About", "About the platform").alternates?.canonical, "https://market.agroverse.org/about");
    for (const value of ["http://market.agroverse.org", "https://localhost", "https://example.com", "https://market.agroverse.org/path"]) {
      process.env.NEXT_PUBLIC_SITE_URL = value;
      assert.equal(siteOrigin(), undefined);
      assert.equal(indexingEnabled(), false);
    }
  } finally {
    keys.forEach((key, index) => {
      if (previous[index] === undefined) delete process.env[key]; else process.env[key] = previous[index];
    });
  }
});
