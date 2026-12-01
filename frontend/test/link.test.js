import assert from "node:assert/strict";
import test from "node:test";
import { readInput } from "../src/link.js";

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
  ["https://maps.app.goo.gl/abc", "other"],
  ["https://www.youtube.com/", "other"],
  ["https://nottiktok.com/x", "other"],
  ["https://tiktok.com.evil.com/x", "other"],
  ["cafe sân vườn giá rẻ", "ask"],
  ["quán ở tp.hcm/hà nội dưới 50k/người", "ask"],
  ["quán nổi trên tiktok", "ask"],
  ["", "ask"],
];

for (const [text, kind, platform, url] of cases)
  test(`${kind}: ${text}`, () => {
    const r = readInput(text);
    assert.equal(r.kind, kind);
    if (platform) assert.deepEqual([r.platform, r.url], [platform, url]);
  });

test("đếm link khác nhau, lấy link đầu", () => {
  const r = readInput("https://youtu.be/a https://youtu.be/b https://youtu.be/a");
  assert.deepEqual([r.url, r.count], ["https://youtu.be/a", 2]);
});
