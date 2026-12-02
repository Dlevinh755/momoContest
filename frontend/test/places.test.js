import assert from "node:assert/strict";
import test from "node:test";
import { entryForResult, pendingItems, ratingLabel, toEntries, withoutPlace, withRating } from "../src/places.js";

const api = [
  {
    id: 7, place: { name: "Ốc Oanh" }, stars: 4, comment: "ngon",
    sources: [
      { item_id: 11, job_id: "jb", index: 1, url: "https://youtu.be/b", title: "B", thumbnail: "b.jpg" },
      { item_id: 10, job_id: "ja", index: 0, url: "https://youtu.be/a", title: "A", thumbnail: "a.jpg" },
    ],
  },
  { id: 8, place: { name: "Phở Hoà" }, stars: null, sources: [{ item_id: 12, job_id: "jc", index: 0, url: "u", title: "C", thumbnail: null }] },
];

test("toEntries lấy video mới nhất làm nguồn chính và giữ mọi nguồn", () => {
  const [a, b] = toEntries(api);
  assert.equal(a.key, "p7");
  assert.equal(a.item.url, "https://youtu.be/b");
  assert.equal(a.job.id, "jb");
  assert.equal(a.job.result.thumbnail, "b.jpg");
  assert.equal(a.sources.length, 2);
  assert.equal(a.stars, 4);
  assert.equal(b.stars, null);
  assert.deepEqual(toEntries(undefined), []);
});

test("entryForResult tìm theo bất kỳ nguồn nào", () => {
  const es = toEntries(api);
  assert.equal(entryForResult(es, "ja", 0).id, 7);
  assert.equal(entryForResult(es, "jc", 0).id, 8);
  assert.equal(entryForResult(es, "ja", 1), null);
});

test("pendingItems: đang chạy hoặc không có quán", () => {
  const active = new Set(["queued", "running"]);
  const items = [
    { id: 1, job: { status: "running", result: null } },
    { id: 2, job: { status: "done", result: { places: [] } } },
    { id: 3, job: { status: "done", result: { places: [{}] } } },
    { id: 4, job: { status: "error", result: null } },
  ];
  assert.deepEqual(pendingItems(items, active).map((i) => i.id), [1, 2, 4]);
});

test("withRating / withoutPlace", () => {
  const rated = withRating(api, 8, 5, "tuyệt");
  assert.equal(rated.find((p) => p.id === 8).stars, 5);
  assert.equal(rated.find((p) => p.id === 8).comment, "tuyệt");
  assert.equal(api.find((p) => p.id === 8).stars, null); // không sửa dữ liệu gốc
  const cleared = withRating(api, 7, null, "bỏ");
  assert.equal(cleared.find((p) => p.id === 7).stars, null);
  assert.equal(cleared.find((p) => p.id === 7).comment, null);
  assert.deepEqual(withoutPlace(api, 7).map((p) => p.id), [8]);
});

test("ratingLabel", () => {
  assert.equal(ratingLabel(5), "Tuyệt vời");
  assert.equal(ratingLabel(0), "");
});
