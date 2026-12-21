import test from "node:test";
import assert from "node:assert/strict";
import { createAskEventBatcher, mergeAskEvents } from "./ask-event-batch.ts";

const event = seq => ({ job_id: "synthetic", seq, event_type: "evidence", payload_json: {} });

test("merges bursts without duplicating sequence numbers", () => {
  const first = [event(1)];
  assert.equal(mergeAskEvents(first, [event(1)]), first);
  assert.deepEqual(mergeAskEvents(first, [event(2), event(2), event(3)]).map(e => e.seq), [1, 2, 3]);
});

test("delivers a burst once and drops pending events on disposal", async () => {
  const batches = [];
  const batcher = createAskEventBatcher(batch => batches.push(batch));
  batcher.push(event(1));
  batcher.push(event(2));
  await Promise.resolve();
  assert.deepEqual(batches.map(batch => batch.map(e => e.seq)), [[1, 2]]);
  batcher.push(event(3));
  batcher.dispose();
  await Promise.resolve();
  assert.equal(batches.length, 1);
});
