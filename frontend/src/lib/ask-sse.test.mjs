import test from "node:test";
import assert from "node:assert/strict";
import { createAskEventParser } from "./ask-sse.ts";

test("parses events split across CRLF and arbitrary chunk boundaries", () => {
  const frames = [];
  const parse = createAskEventParser(frame => frames.push(frame));
  for (const chunk of [": keepalive\r", "\nid: 3\r\nevent: evidence\r", "\ndata: {\"x\":\r\n", "data: 1}\r\n\r", "\n"]) parse(chunk);
  parse("", true);
  assert.deepEqual(frames, [{ id: "3", event: "evidence", data: '{"x":\n1}' }]);
});

test("accepts empty snapshots and reports truncated frames", () => {
  const parse = createAskEventParser(() => {});
  parse(": heartbeat\n\n", true);
  parse("data: incomplete\n");
  assert.throws(() => parse("", true), /inside a frame/);
});

test("rejects oversized frames", () => {
  const parse = createAskEventParser(() => {});
  assert.throws(() => parse("data: " + "x".repeat(1_048_577)), /size limit/);
});
