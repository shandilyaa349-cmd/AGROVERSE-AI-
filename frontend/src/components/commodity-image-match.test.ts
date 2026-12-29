import assert from "node:assert/strict";
import test from "node:test";
import { existsSync } from "node:fs";
import { matchCommodityImage } from "./commodity-image-match.ts";

test("selects specific processed images before whole commodities", () => {
  assert.equal(matchCommodityImage("Turmeric powder", "091030", "spices")?.key, "turmeric-powder");
  assert.equal(matchCommodityImage("Rice flour", "110290", "grains")?.key, "rice-flour");
  assert.equal(matchCommodityImage("Mango pulp", "200799", "fruits")?.key, "mango-pulp");
});

test("avoids misleading images for unsupported forms or conflicting metadata", () => {
  assert.equal(matchCommodityImage("Rice bran oil", "151590", "rice"), undefined);
  assert.equal(matchCommodityImage("Cumin", "1006", "spices"), undefined);
  assert.equal(matchCommodityImage("Cumin", "090931", "grains"), undefined);
  assert.equal(matchCommodityImage("Unknown commodity"), undefined);
});

test("matches normalized HS codes and ships the corresponding thumbnails", () => {
  for (const [title, hs, category, key] of [
    ["Basmati rice", "1006.30", "rice", "rice"],
    ["Black pepper", "0904 11", "spices", "black-pepper"],
    ["Mung beans", "071331", "pulses", "mung"],
    ["Mango pulp", "200799", "fruits", "mango-pulp"],
    ["Pearl millet (bajra)", "100821", "grains", "millets"],
    ["Fresh pomegranates", "081090", "fruits", "pomegranate"],
    ["Malting barley", "100390", "grains", "barley"],
    ["Certified planting seeds", "120991", "seeds", "planting-seeds"],
  ]) {
    assert.equal(matchCommodityImage(title, hs, category)?.key, key);
    assert.ok(existsSync(new URL(`../../public/commodity-${key}.webp`, import.meta.url)));
    assert.ok(existsSync(new URL(`../../public/thumbs/commodity-${key}.webp`, import.meta.url)));
  }
});
