import test from "node:test";
import assert from "node:assert/strict";
import { parseAskAnswer } from "./ask-answer-blocks.ts";

test("preserves ordered lists and their starting numbers", () => {
  assert.deepEqual(parseAskAnswer("3. Check origin\n4. Check duties\n8. Review sources"), [
    { kind: "list", ordered: true, start: 3, items: ["Check origin", "Check duties"] },
    { kind: "list", ordered: true, start: 8, items: ["Review sources"] },
  ]);
});

test("groups wrapped paragraphs and separates headings and bullets", () => {
  assert.deepEqual(parseAskAnswer("# Findings\nFirst line\ncontinued.\n\n- One\n- Two"), [
    { kind: "heading", text: "Findings" },
    { kind: "paragraph", text: "First line continued." },
    { kind: "list", ordered: false, start: 1, items: ["One", "Two"] },
  ]);
});

test("keeps code and table cells intact", () => {
  assert.deepEqual(parseAskAnswer("```text\n1. literal\n```\n\n| Name | Note |\n| --- | --- |\n| A | x\\|y |"), [
    { kind: "code", text: "1. literal" },
    { kind: "table", headers: ["Name", "Note"], rows: [["A", "x|y"]] },
  ]);
});
