import test from "node:test";
import assert from "node:assert/strict";
import { translate, deviceLocale } from "../src/lib/translations.ts";
test("common controls translate and unknown text falls back to English", () => {
  assert.equal(translate("Search", "hi"), "खोजें");
  assert.equal(translate("Search", "ar"), "بحث");
  assert.equal(translate("Untranslated source", "ar"), "Untranslated source");
  assert.ok(["en", "hi", "ar"].includes(deviceLocale()));
});
