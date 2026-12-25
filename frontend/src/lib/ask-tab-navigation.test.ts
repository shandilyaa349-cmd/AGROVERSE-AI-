import { test } from "node:test";
import assert from "node:assert/strict";
import { nextAskTabIndex } from "./ask-tab-navigation.ts";

test("research tabs wrap and support Home and End", () => {
  assert.equal(nextAskTabIndex("ArrowRight", 6, 7), 0);
  assert.equal(nextAskTabIndex("ArrowLeft", 0, 7), 6);
  assert.equal(nextAskTabIndex("Home", 3, 7), 0);
  assert.equal(nextAskTabIndex("End", 3, 7), 6);
});

test("unhandled keys and invalid tab sets leave focus unchanged", () => {
  assert.equal(nextAskTabIndex("Enter", 0, 7), null);
  assert.equal(nextAskTabIndex("ArrowRight", -1, 7), null);
  assert.equal(nextAskTabIndex("ArrowRight", 0, 0), null);
});
