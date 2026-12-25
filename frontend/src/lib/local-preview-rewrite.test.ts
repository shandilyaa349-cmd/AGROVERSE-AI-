import assert from "node:assert/strict";
import test from "node:test";
import nextConfig from "../../next.config.ts";

test("local API preview rewrite is opt-in and accepts loopback only", async () => {
  const keys = ["NODE_ENV", "AGROVERSE_LOCAL_PREVIEW_PROXY", "LOCAL_API_PROXY_TARGET"] as const;
  const previous = keys.map(key => process.env[key]);
  try {
    if (!nextConfig.rewrites) throw new Error("Next rewrites are unavailable");
    const rewrites = nextConfig.rewrites;
    process.env.NODE_ENV = "production";
    process.env.AGROVERSE_LOCAL_PREVIEW_PROXY = "false";
    process.env.LOCAL_API_PROXY_TARGET = "http://127.0.0.1:8001";
    assert.deepEqual(await rewrites(), []);

    process.env.AGROVERSE_LOCAL_PREVIEW_PROXY = "true";
    assert.deepEqual(await rewrites(), [{ source: "/api/:path*", destination: "http://127.0.0.1:8001/api/:path*" }]);

    for (const target of ["https://example.com", "http://192.168.1.2:8001", "http://127.0.0.1:8001/path"])
    {
      process.env.LOCAL_API_PROXY_TARGET = target;
      await assert.rejects(() => rewrites(), /LOCAL_API_PROXY_TARGET must be a loopback HTTP origin/);
    }
  } finally {
    keys.forEach((key, index) => {
      if (previous[index] === undefined) delete process.env[key]; else process.env[key] = previous[index];
    });
  }
});
