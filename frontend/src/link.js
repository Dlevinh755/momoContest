// Nhận ra link video trong ô nhập (kể cả khi dán cả đoạn chia sẻ). Chỉ so tên miền, không gọi server.
// Giữ khớp với app/urls.py (has_link) — server dùng cùng quy tắc để không gọi AI cho một cái link.

const HOSTS = [
  ["TikTok", ["tiktok.com"]],
  ["YouTube", ["youtube.com", "youtu.be"]],
  ["Facebook", ["facebook.com", "fb.watch", "fb.com"]],
];
// Link Google Maps rút gọn cũng được nhận ra khi không có http:// (giữ khớp với urls._VIDEO_HOSTS)
const KNOWN = [...HOSTS.flatMap(([, hs]) => hs), "maps.app.goo.gl", "share.google"].map((h) => h.replaceAll(".", "\\.")).join("|");

// Facebook / Messenger bọc link ngoài (l.facebook.com/l.php?u=<link thật>): bóc ra, nếu không nó bị coi là video Facebook.
// Giữ khớp với urls.unwrap ở server.
const WRAPPERS = new Set(["l.facebook.com", "lm.facebook.com", "l.instagram.com", "l.messenger.com"]);
const FB = new Set(["facebook.com", "www.facebook.com", "m.facebook.com"]);
export function unwrap(url) {
  let cur = url.trim();
  for (let i = 0; i < 3; i++) {
    let u;
    try {
      u = new URL(/^https?:/i.test(cur) ? cur : `https://${cur}`);
    } catch {
      return cur;
    }
    const h = u.hostname.toLowerCase();
    const target = WRAPPERS.has(h) || (FB.has(h) && u.pathname === "/l.php") ? u.searchParams.get("u") : null;
    if (!target || !/^https?:\/\//i.test(target)) return cur;
    cur = target;
  }
  return cur;
}

// Link Google Maps của MỘT quán (đầy đủ hoặc rút gọn). Giữ khớp với maps_link.is_maps_link ở server.
function isMapsUrl(url) {
  let u;
  try {
    u = new URL(/^https?:/i.test(url) ? url : `https://${url}`);
  } catch {
    return false;
  }
  const h = u.hostname.toLowerCase();
  const p = (u.pathname || "/").toLowerCase();
  if (h === "maps.app.goo.gl" || h === "share.google") return p !== "/";
  if (["google.com", "www.google.com"].includes(h) && p === "/share.google") return true;
  if (h === "goo.gl") return p.startsWith("/maps");
  if (h === "maps.google.com") return true;
  return ["google.com", "www.google.com", "google.com.vn", "www.google.com.vn"].includes(h) && p.startsWith("/maps");
}

// Có http(s):// thì mọi trang đều là link; không có thì chỉ nhận tên miền quen (tránh hiểu nhầm "tp.hcm/hà nội").
// (?<![\w.-]) để "nottiktok.com/x" không bị coi là tiktok.com.
const LINK = new RegExp(`https?://[^\\s"'<>]+|(?<![\\w.-])(?:[\\w-]+\\.)*(?:${KNOWN})/[^\\s"'<>]+`, "gi");

function platformOf(url) {
  let u;
  try {
    u = new URL(/^https?:/i.test(url) ? url : `https://${url}`);
  } catch {
    return null;
  }
  if (u.pathname === "/" && !u.search) return null; // trang chủ, không phải video
  const hit = HOSTS.find(([, hs]) => hs.some((h) => u.hostname === h || u.hostname.endsWith(`.${h}`)));
  return hit ? hit[0] : null;
}

/** Nội dung "Chia sẻ" của Android (manifest share_target) → một chuỗi để đưa vào readInput.
 *  null nếu không phải trang /share-target; "" nếu có mở nhưng không mang nội dung gì. */
export function readShareTarget(pathname, search) {
  if (pathname !== "/share-target") return null;
  const p = new URLSearchParams(search);
  return ["title", "text", "url"].map((k) => p.get(k) || "").filter(Boolean).join(" ").trim();
}

/** → { kind: "ask" } | { kind: "video", url, platform, count } | { kind: "maps", url, platform, count }
 *    | { kind: "other", url }. Có cả video lẫn link Maps thì ưu tiên video. */
export function readInput(text) {
  const links = (text.match(LINK) || []).map((s) => unwrap(s.replace(/[),.!?;:\]]+$/, "")));
  if (!links.length) return { kind: "ask" };
  const videos = [...new Set(links.filter(platformOf))];
  if (!videos.length) {
    const maps = [...new Set(links.filter(isMapsUrl))];
    if (maps.length) return { kind: "maps", url: maps[0], platform: "Google Maps", count: maps.length };
    return { kind: "other", url: links[0] };
  }
  return { kind: "video", url: videos[0], platform: platformOf(videos[0]), count: videos.length };
}

/** Tách một tin chat thành các đoạn: chữ thường {text} và link {link: {url, kind, platform}} để vẽ chip rút gọn.
 *  kind: "video" (TikTok/YouTube/Facebook, platform = "tiktok"|"youtube"|"facebook") | "maps" | "other".
 *  Cùng quy tắc nhận link với readInput (và app/core/urls.py::find_links ở server). */
export function splitLinks(text) {
  const out = [];
  let last = 0;
  const re = new RegExp(LINK.source, "gi");
  let m;
  while ((m = re.exec(text || ""))) {
    const raw = m[0].replace(/[),.!?;:\]]+$/, "");
    if (!raw) continue;
    const url = unwrap(raw);
    if (m.index > last) out.push({ text: text.slice(last, m.index) });
    const name = platformOf(url);
    out.push({ link: { url, kind: name ? "video" : isMapsUrl(url) ? "maps" : "other", platform: name ? name.toLowerCase() : null } });
    last = m.index + raw.length;
  }
  if (last < (text || "").length) out.push({ text: text.slice(last) });
  return out;
}

/** Nhãn ngắn cho chip: bỏ http(s)://, www., tham số sau ? và #, cắt còn tối đa `max` ký tự. */
export function shortLabel(url, max = 30) {
  const bare = url.replace(/^https?:\/\//i, "").replace(/^(www|m|mobile|web)\./i, "").replace(/[?#].*$/, "").replace(/\/+$/, "");
  return bare.length > max ? `${bare.slice(0, max - 1)}…` : bare;
}
