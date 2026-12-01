// Nhận ra link video trong ô nhập (kể cả khi dán cả đoạn chia sẻ). Chỉ so tên miền, không gọi server.
// Giữ khớp với app/urls.py (has_link) — server dùng cùng quy tắc để không gọi AI cho một cái link.

const HOSTS = [
  ["TikTok", ["tiktok.com"]],
  ["YouTube", ["youtube.com", "youtu.be"]],
  ["Facebook", ["facebook.com", "fb.watch", "fb.com"]],
];
const KNOWN = HOSTS.flatMap(([, hs]) => hs).map((h) => h.replace(".", "\\.")).join("|");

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

/** → { kind: "ask" } | { kind: "video", url, platform, count } | { kind: "other", url } */
export function readInput(text) {
  const links = (text.match(LINK) || []).map((s) => s.replace(/[),.!?;:\]]+$/, ""));
  if (!links.length) return { kind: "ask" };
  const videos = [...new Set(links.filter(platformOf))];
  if (!videos.length) return { kind: "other", url: links[0] };
  return { kind: "video", url: videos[0], platform: platformOf(videos[0]), count: videos.length };
}
