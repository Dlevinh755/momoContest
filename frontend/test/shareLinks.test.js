import assert from "node:assert/strict";
import test from "node:test";
import { listUrl, notInList, parseSharePath, placeUrl, savedMessage, toggleId } from "../src/shareLinks.js";
import { formatPrice, mapsUrl, placeAddress } from "../src/placeText.js";

const T = "AXZAMp6sOUhFCYI4OexbdPPtAcHK1uKv7j6mkDvOj8E";

test("parseSharePath", () => {
  assert.deepEqual(parseSharePath(`/l/${T}`), { kind: "list", token: T });
  assert.deepEqual(parseSharePath(`/p/${T}/`), { kind: "place", token: T });
  assert.equal(parseSharePath("/"), null);
  assert.equal(parseSharePath("/l/ngan"), null);
  assert.equal(parseSharePath(`/x/${T}`), null);
  assert.equal(parseSharePath(`/l/${T}/them`), null);
  assert.equal(parseSharePath(undefined), null);
});

test("listUrl / placeUrl", () => {
  assert.equal(listUrl("https://mealmeal.app/", T), `https://mealmeal.app/l/${T}`);
  assert.equal(placeUrl("http://localhost:8000", T), `http://localhost:8000/p/${T}`);
});

test("toggleId và notInList không sửa dữ liệu gốc", () => {
  const ids = [1, 2];
  assert.deepEqual(toggleId(ids, 3), [1, 2, 3]);
  assert.deepEqual(toggleId(ids, 1), [2]);
  assert.deepEqual(ids, [1, 2]);
  assert.deepEqual(notInList([{ id: 1 }, { id: 2 }, { id: 3 }], [2]).map((e) => e.id), [1, 3]);
});

test("savedMessage", () => {
  assert.match(savedMessage({ saved: 2, already: 0 }), /Đã lưu 2 quán/);
  assert.match(savedMessage({ saved: 1, already: 1 }), /1 quán mới.*1 quán bạn đã có/);
  assert.match(savedMessage({ saved: 0, already: 2 }), /đã lưu những quán này rồi/);
  assert.match(savedMessage({ saved: 0, already: 0 }), /Không có quán/);
});

test("formatPrice / placeAddress / mapsUrl", () => {
  assert.equal(formatPrice({ price_min: 50000, price_max: 120000 }), "50k–120k");
  assert.equal(formatPrice({ price_min: 35000 }), "từ 35k");
  assert.equal(formatPrice({ price_max: 100000 }), "dưới 100k");
  assert.equal(formatPrice({ price_range: "rẻ" }), "rẻ");
  assert.equal(formatPrice({}), null);
  assert.equal(placeAddress({ address: "534 Vĩnh Khánh", district: "Quận 4" }), "534 Vĩnh Khánh, Quận 4");
  assert.equal(placeAddress({ resolved_address: "X", address: "Y" }), "X");
  assert.match(mapsUrl({ name: "Ốc Oanh", district: "Quận 4" }), /google\.com\/maps.*%E1%BB%90c/);
  assert.equal(mapsUrl({ maps_url: "https://maps.example/1" }), "https://maps.example/1");
  // quán thêm tại chỗ: có toạ độ, không có place_id → mở đúng điểm đã lưu
  assert.equal(mapsUrl({ name: "Quán chưa đặt tên", lat: 10.76, lon: 106.69 }), "https://www.google.com/maps/search/?api=1&query=10.76,106.69");
  assert.match(mapsUrl({ name: "Ốc", lat: 10.76, lon: 106.69, place_id: "google:A" }), /query=%E1%BB%90c/); // quán từ video giữ cách cũ
});
