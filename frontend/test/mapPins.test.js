import assert from "node:assert/strict";
import test from "node:test";
import { boundsOf, mapPins, mapSummary } from "../src/mapPins.js";
import { toEntries } from "../src/places.js";

const entries = toEntries([
  { id: 1, place: { name: "Chính xác", address: "1 A" }, geo: { lat: 10.76, lon: 106.65, precision: "exact" }, sources: [] },
  { id: 2, place: { name: "Ước lượng", resolved_address: "2 B" }, geo: { lat: 10.8, lon: 106.7, precision: "approx" }, sources: [] },
  { id: 3, place: { name: "Chưa có" }, geo: null, locatable: true, sources: [] },
  { id: 4, place: { name: "Không địa chỉ" }, sources: [] },
  { id: 5, place: { name: "Toạ độ hỏng" }, geo: { lat: 999, lon: 106 }, sources: [] },
]);

test("toEntries mang geo và locatable", () => {
  assert.deepEqual([entries[0].geo.precision, entries[2].geo, entries[2].locatable, entries[3].locatable], ["exact", null, true, false]);
});

test("chỉ quán có vị trí hợp lệ mới có ghim; quán chưa có vị trí chỉ được đếm", () => {
  const m = mapPins(entries);
  assert.deepEqual(m.pins.map((p) => p.name), ["Chính xác", "Ước lượng"]);
  assert.deepEqual([m.exact, m.approx, m.missing, m.locatable], [1, 1, 3, 1]);
  assert.equal(m.pins[1].approx, true);
  assert.equal(m.pins[1].address, "2 B");
  assert.equal(m.pins[0].key, "p1");
});

test("danh sách rỗng", () => {
  assert.deepEqual(mapPins([]), { pins: [], exact: 0, approx: 0, missing: 0, locatable: 0 });
  assert.deepEqual(mapPins(undefined).pins, []);
  assert.equal(boundsOf([]), null);
});

test("boundsOf ôm hết các ghim", () => {
  assert.deepEqual(boundsOf(mapPins(entries).pins), [[10.76, 106.65], [10.8, 106.7]]);
});

test("mapSummary nói rõ số ước lượng và số chưa có vị trí", () => {
  assert.equal(mapSummary(mapPins(entries)), "2 quán trên bản đồ · 1 vị trí ước lượng · 3 quán chưa có vị trí");
  assert.equal(mapSummary(mapPins([entries[0]])), "1 quán trên bản đồ");
  assert.equal(mapSummary(mapPins([entries[3]])), "Chưa quán nào có vị trí (1 quán).");
  assert.equal(mapSummary(mapPins([])), "Chưa có quán nào.");
});
