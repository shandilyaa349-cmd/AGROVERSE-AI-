import assert from "node:assert/strict";
import test from "node:test";
import nextConfig from "../../next.config.ts";

test("local API preview rewrite is opt-in and accepts loopback only", async () => {
  const previous = process.env;
  try {
    if (!nextConfig.rewrites) throw new Error("Next rewrites are unavailable");
    const rewrites = nextConfig.rewrites;
    process.env = {
      ...previous,
      NODE_ENV: "production",
      AGROVERSE_LOCAL_PREVIEW_PROXY: "false",
      LOCAL_API_PROXY_TARGET: "http://127.0.0.1:8001",
    };
    assert.deepEqual(await rewrites(), []);

    process.env.AGROVERSE_LOCAL_PREVIEW_PROXY = "true";
    assert.deepEqual(await rewrites(), [{ source: "/api/:path*", destination: "http://127.0.0.1:8001/api/:path*" }]);

    for (const target of ["https://example.com", "http://192.168.1.2:8001", "http://127.0.0.1:8001/path"])
    {
      process.env.LOCAL_API_PROXY_TARGET = target;
      await assert.rejects(async () => rewrites(), /LOCAL_API_PROXY_TARGET must be a loopback HTTP origin/);
    }
  } finally {
    process.env = previous;
  }
});
