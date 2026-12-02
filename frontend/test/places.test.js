import assert from "node:assert/strict";
import test from "node:test";
import { entryForResult, originLabel, pendingItems, ratingLabel, toEntries, withoutPlace, withRating } from "../src/places.js";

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

test("toEntries mang theo sao của bạn bè và mức hiển thị", () => {
  const [e] = toEntries([
    {
      id: 1, place: { name: "Ốc" }, sources: [], visibility: "private", effective_visibility: "private",
      friends: [{ id: 2, username: "binh", stars: 4, comment: "ngon" }], friends_avg: 4, friends_rated: 1,
    },
  ]);
  assert.equal(e.visibility, "private");
  assert.equal(e.effectiveVisibility, "private");
  assert.equal(e.friends[0].username, "binh");
  assert.equal(e.friendsAvg, 4);
  assert.equal(e.friendsRated, 1);
  const [d] = toEntries([{ id: 2, place: {}, sources: [] }]);
  assert.equal(d.visibility, null);
  assert.equal(d.effectiveVisibility, "friends");
  assert.deepEqual(d.friends, []);
  assert.equal(d.friendsAvg, null);
});

test("toEntries mang trạng thái xác nhận và lựa chọn của người dùng", () => {
  const [a, b, c] = toEntries([
    { id: 1, place: { name: "A" }, sources: [] },
    { id: 2, place: { name: "B", candidates: [{ place_id: "x" }] }, confirmation: "unconfirmed", sources: [] },
    { id: 3, place: { name: "C" }, confirmation: "user", correction: { source: "self", place_id: "y" }, sources: [] },
  ]);
  assert.equal(a.confirmation, "auto"); // dữ liệu cũ không có trường này
  assert.equal(a.correction, null);
  assert.equal(b.confirmation, "unconfirmed");
  assert.equal(b.place.candidates.length, 1);
  assert.deepEqual([c.confirmation, c.correction.place_id], ["user", "y"]);
});

test("quán không có video: origin/note, tìm theo id quán đã lưu", () => {
  const entries = toEntries([
    { id: 5, place: { name: "Quán chưa đặt tên", lat: 10.7, lon: 106.6 }, origin: "manual", note: "ngon", source_url: null, sources: [] },
    { id: 6, place: { name: "B" }, sources: [{ item_id: 1, job_id: "j", index: 0, url: "u" }] },
  ]);
  assert.deepEqual([entries[0].origin, entries[0].note, entries[1].origin], ["manual", "ngon", null]);
  assert.equal(entries[0].item.url, undefined); // không có video để mở
  assert.equal(entryForResult(entries, null, null, 5).id, 5);
  assert.equal(entryForResult(entries, "j", 0).id, 6);
  assert.equal(entryForResult(entries, null, null, 99), null);
  assert.deepEqual([originLabel("manual"), originLabel("maps_link"), originLabel("copied"), originLabel(null)],
    ["Bạn tự thêm", "Từ Google Maps", "Bạn bè chia sẻ", null]);
});
