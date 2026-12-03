import assert from "node:assert/strict";
import test from "node:test";
import { readInput, readShareTarget } from "../src/link.js";

const cases = [
  ["https://www.tiktok.com/@a/video/123?lang=vi", "video", "TikTok", "https://www.tiktok.com/@a/video/123?lang=vi"],
  ["  https://vt.tiktok.com/ZS123/  ", "video", "TikTok", "https://vt.tiktok.com/ZS123/"],
  ["youtu.be/abc", "video", "YouTube", "youtu.be/abc"],
  ["https://m.youtube.com/watch?v=abc&t=3", "video", "YouTube", "https://m.youtube.com/watch?v=abc&t=3"],
  ["https://fb.watch/xyz/", "video", "Facebook", "https://fb.watch/xyz/"],
  ["HTTPS://WWW.FACEBOOK.COM/reel/1", "video", "Facebook", "HTTPS://WWW.FACEBOOK.COM/reel/1"],
  ["Xem quán này nè (https://vt.tiktok.com/ZS1/). Ngon lắm!", "video", "TikTok", "https://vt.tiktok.com/ZS1/"],
  ["https://shopee.vn/a https://youtu.be/b", "video", "YouTube", "https://youtu.be/b"],
  ["https://shopee.vn/mon-ngon", "other"],
  ["https://maps.app.goo.gl/abc", "maps", "Google Maps", "https://maps.app.goo.gl/abc"],
  ["Quán này nè maps.app.goo.gl/XyZ123 ngon lắm", "maps", "Google Maps", "maps.app.goo.gl/XyZ123"],
  ["https://www.google.com/maps/place/Oc+Oanh/@10.76,106.7,17z", "maps", "Google Maps", "https://www.google.com/maps/place/Oc+Oanh/@10.76,106.7,17z"],
  ["https://goo.gl/maps/abc", "maps", "Google Maps", "https://goo.gl/maps/abc"],
  ["https://maps.google.com/?q=10.7,106.6", "maps", "Google Maps", "https://maps.google.com/?q=10.7,106.6"],
  ["https://maps.app.goo.gl/", "other"],
  ["https://www.google.com/search?q=maps", "other"],
  ["https://google.com.evil.com/maps/place/x", "other"],
  ["https://maps.app.goo.gl/a https://youtu.be/b", "video", "YouTube", "https://youtu.be/b"],
  ["https://www.youtube.com/", "other"],
  ["https://nottiktok.com/x", "other"],
  ["https://tiktok.com.evil.com/x", "other"],
  ["cafe sân vườn giá rẻ", "ask"],
  ["quán ở tp.hcm/hà nội dưới 50k/người", "ask"],
  ["quán nổi trên tiktok", "ask"],
  ["", "ask"],
  ["https://share.google/uhKSrnxk5bZ7UW1HJ", "maps", "Google Maps", "https://share.google/uhKSrnxk5bZ7UW1HJ"],
  ["share.google/abc123", "maps", "Google Maps", "share.google/abc123"],
  ["https://share.google/", "other"],
  // Facebook bọc link ngoài trong l.facebook.com/l.php?u=...: bóc ra, không coi là video Facebook
  ["https://l.facebook.com/l.php?u=https%3A%2F%2Fshare.google%2FuhKSrnxk5bZ7UW1HJ%3Ffbclid%3DIw&h=AUD", "maps", "Google Maps", "https://share.google/uhKSrnxk5bZ7UW1HJ?fbclid=Iw"],
  ["https://l.facebook.com/l.php?u=https%3A%2F%2Fyoutu.be%2Fabc&h=AUD", "video", "YouTube", "https://youtu.be/abc"],
  ["https://l.facebook.com/l.php?u=https%3A%2F%2Fshopee.vn%2Fa", "other"],
];

for (const [text, kind, platform, url] of cases)
  test(`${kind}: ${text}`, () => {
    const r = readInput(text);
    assert.equal(r.kind, kind);
    if (platform) assert.deepEqual([r.platform, r.url], [platform, url]);
  });

test("share_target: gộp title/text/url, link video vẫn tách được", () => {
  const shared = readShareTarget("/share-target", "?title=Quan%20ngon&text=Xem%20nhe%20https%3A%2F%2Fvt.tiktok.com%2FZS1%2F&url=");
  assert.equal(shared, "Quan ngon Xem nhe https://vt.tiktok.com/ZS1/");
  assert.deepEqual([readInput(shared).kind, readInput(shared).url], ["video", "https://vt.tiktok.com/ZS1/"]);
});

test("share_target: link nằm riêng trong url", () => {
  const shared = readShareTarget("/share-target", "?url=https%3A%2F%2Fyoutu.be%2Fabc");
  assert.equal(readInput(shared).url, "https://youtu.be/abc");
});

test("share_target: trang khác thì null, rỗng thì chuỗi rỗng", () => {
  assert.equal(readShareTarget("/", "?text=x"), null);
  assert.equal(readShareTarget("/share-target", ""), "");
});

test("đếm link khác nhau, lấy link đầu", () => {
  const r = readInput("https://youtu.be/a https://youtu.be/b https://youtu.be/a");
  assert.deepEqual([r.url, r.count], ["https://youtu.be/a", 2]);
});

test("splitLinks tách chữ và link, bỏ dấu câu dính cuối", async () => {
  const { splitLinks } = await import("../src/link.js");
  const parts = splitLinks("Ngon nè (https://vt.tiktok.com/ZS1/). Ăn thử maps.app.goo.gl/Ab1 nha");
  assert.deepEqual(parts, [
    { text: "Ngon nè (" },
    { link: { url: "https://vt.tiktok.com/ZS1/", kind: "video", platform: "tiktok" } },
    { text: "). Ăn thử " },
    { link: { url: "maps.app.goo.gl/Ab1", kind: "maps", platform: null } },
    { text: " nha" },
  ]);
  assert.deepEqual(splitLinks("chỉ chữ thôi"), [{ text: "chỉ chữ thôi" }]);
  assert.deepEqual(splitLinks("https://example.com/a")[0].link, { url: "https://example.com/a", kind: "other", platform: null });
  assert.equal(splitLinks("youtu.be/xyz")[0].link.platform, "youtube");
  assert.deepEqual(splitLinks(""), []);
});

test("shortLabel rút gọn link", async () => {
  const { shortLabel } = await import("../src/link.js");
  assert.equal(shortLabel("https://www.tiktok.com/@oanh/video/7312345678901234567?lang=vi"), "tiktok.com/@oanh/video/731234…");
  assert.equal(shortLabel("https://vt.tiktok.com/ZS1abc/"), "vt.tiktok.com/ZS1abc");
  assert.equal(shortLabel("youtu.be/xyz?si=1"), "youtu.be/xyz");
});
