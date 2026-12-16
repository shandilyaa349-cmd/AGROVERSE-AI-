import assert from "node:assert/strict";
import test from "node:test";
import { safeAuthReturn } from "./auth-return.ts";

test("allows supported internal destinations", () => {
  assert.equal(safeAuthReturn("/ask"), "/ask");
  assert.equal(safeAuthReturn("/settings"), "/settings");
  assert.equal(safeAuthReturn("/onboarding"), "/onboarding");
  assert.equal(safeAuthReturn("/dashboard#product-manager"), "/dashboard#product-manager");
  const inquiry = "/products/11baa73d-85db-423d-a653-c286864e6950#inquiry";
  assert.equal(safeAuthReturn(inquiry), inquiry);
  const draft = "/companies/11baa73d-85db-423d-a653-c286864e6950?draft=1#inquiry";
  assert.equal(safeAuthReturn(draft), draft);
  for (const destination of ["/trade-intelligence", "/approvals", "/shortlist", "/rfqs?compose=1",
    "/suppliers?q=basmati+rice&country=IN&page=2", "/companies/11baa73d-85db-423d-a653-c286864e6950"]) {
    assert.equal(safeAuthReturn(destination), destination);
  }
});

test("rejects external and unexpected destinations", () => {
  for (const value of [null, "//example.com", "https://example.com", "/ask?next=//example.com", "/dashboard#other",
    "/\\\\example.com", "/suppliers?next=//example.com", "/rfqs?redirect=https://example.com"]) {
    assert.equal(safeAuthReturn(value), null);
  }
});
