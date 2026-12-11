import assert from "node:assert/strict";
import test from "node:test";
import { isConfirmedAuthenticationFailure } from "./auth-session.ts";

test("clears credentials after a confirmed unauthorized response", () => {
  assert.equal(isConfirmedAuthenticationFailure({ status: 401 }), true);
  assert.equal(isConfirmedAuthenticationFailure({ status: 403 }), true);
});

test("preserves credentials for transient and unknown failures", () => {
  assert.equal(isConfirmedAuthenticationFailure({ status: 0 }), false);
  assert.equal(isConfirmedAuthenticationFailure({ status: 500 }), false);
  assert.equal(isConfirmedAuthenticationFailure(new TypeError("Failed to fetch")), false);
  assert.equal(isConfirmedAuthenticationFailure(new Error("gateway timeout")), false);
});
