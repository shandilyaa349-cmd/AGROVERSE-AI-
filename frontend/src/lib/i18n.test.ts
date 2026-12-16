import assert from "node:assert/strict";
import test from "node:test";
import { categoryName, convertMass, countryName, detectLocale, formatDate, formatMoney, locales, translate, translationInventory } from "./i18n.ts";

test("language detection, translations and fallback", () => {
  assert.equal(detectLocale(["xx", "ar-AE"]), "ar");
  assert.equal(detectLocale(["hi-IN"]), "hi");
  assert.equal(detectLocale(["xx"]), "en");
  for (const locale of locales) assert.ok(translate(locale, "Marketplace"));
  assert.deepEqual(translationInventory().filter(row => row.missing.length), []);
  assert.equal(categoryName("unknown_category", "hi"), "unknown category");
  assert.ok(countryName("IN", "ar"));
});
test("regional formats preserve currency, time zone and mass", () => {
  assert.match(formatMoney(1250, "AED", "ar"), /AED/);
  assert.ok(formatDate("2026-12-16T10:00:00Z", "hi", "Asia/Kolkata"));
  assert.equal(formatDate("invalid", "en", "UTC"), "—");
  assert.equal(convertMass(1, "mt", "kg"), 1000);
  assert.equal(convertMass(1, "lb", "kg"), 0.45359237);
  assert.throws(() => convertMass(-1, "kg", "mt"));
});
