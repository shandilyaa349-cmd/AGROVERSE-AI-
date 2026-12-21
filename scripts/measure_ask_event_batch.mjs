import { performance } from "node:perf_hooks";
import assert from "node:assert/strict";
import { mergeAskEvents } from "../frontend/src/lib/ask-event-batch.ts";

const events = Array.from({ length: 1000 }, (_, seq) => ({ job_id: "synthetic", seq, event_type: "evidence", payload_json: {} }));
const batches = Array.from({ length: 40 }, (_, index) => events.slice(index * 25, (index + 1) * 25));
function before() {
  let state = [];
  for (const event of events) state = state.some(item => item.seq === event.seq) ? state : [...state, event];
  return state;
}
function after() {
  let state = [];
  for (const batch of batches) state = mergeAskEvents(state, batch);
  return state;
}
function measure(fn) {
  const samples = [];
  for (let i = 0; i < 7; i++) {
    const start = performance.now();
    const result = fn();
    samples.push(performance.now() - start);
    assert.deepEqual(result.map(e => e.seq), events.map(e => e.seq));
  }
  return samples.sort((a, b) => a - b)[3].toFixed(2);
}
console.log(JSON.stringify({ events: events.length, bursts: batches.length, stateUpdatesBefore: 1000,
  stateUpdatesAfter: 40, medianMsBefore: measure(before), medianMsAfter: measure(after) }));
