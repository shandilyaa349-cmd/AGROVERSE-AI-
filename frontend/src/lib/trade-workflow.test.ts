import assert from "node:assert/strict";
import test from "node:test";
import { createTradeSubmissionLock } from "./trade-submission.ts";
import { localToday, validTradeDecimal } from "./trade-validation.ts";

test("trade decimals respect quantity and price precision", () => {
  assert.equal(validTradeDecimal("0.001", 3, 11), true);
  for (const value of ["", "0", "-1", "1.0001", "Infinity", "1e3", "100000000000"])
    assert.equal(validTradeDecimal(value, 3, 11), false, value);
  assert.equal(validTradeDecimal("0", 2, 10, true), true);
  assert.equal(validTradeDecimal("1.234", 2, 10, true), false);
  assert.match(localToday(), /^\d{4}-\d{2}-\d{2}$/);
});

test("submission lock rejects overlap and releases after failure", async () => {
  const run = createTradeSubmissionLock();
  let finish!: () => void;
  let calls = 0;
  const first = run(async () => {
    calls++;
    await new Promise<void>(resolve => { finish = resolve; });
  });
  await run(async () => { calls++; });
  assert.equal(calls, 1);
  finish();
  await first;
  await assert.rejects(run(async () => { throw new Error("failed"); }));
  await run(async () => { calls++; });
  assert.equal(calls, 2);
});
