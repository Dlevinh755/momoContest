// Link chia sẻ: /l/<mã> (danh sách) và /p/<mã> (một quán). Logic thuần để test được bằng `node --test`.

export function parseSharePath(pathname) {
  const m = /^\/(l|p)\/([\w-]{10,64})\/?$/.exec(pathname || "");
  return m ? { kind: m[1] === "l" ? "list" : "place", token: m[2] } : null;
}

const base = (origin) => origin.replace(/\/$/, "");
export const listUrl = (origin, token) => `${base(origin)}/l/${token}`;
export const placeUrl = (origin, token) => `${base(origin)}/p/${token}`;

export const VISIBILITY_LABEL = { private: "Chỉ mình tôi", friends: "Bạn bè", link: "Ai có link" };

// Thêm/bỏ một quán khỏi danh sách id (không sửa mảng gốc)
export function toggleId(ids, id) {
  return ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id];
}

// Quán của mình chưa nằm trong list này (để chọn khi thêm)
export function notInList(entries, listPlaceIds) {
  const have = new Set(listPlaceIds);
  return entries.filter((e) => !have.has(e.id));
}

export function savedMessage({ saved, already }) {
  if (saved && already) return `Đã lưu ${saved} quán mới (${already} quán bạn đã có).`;
  if (saved) return `Đã lưu ${saved} quán vào thư viện của bạn.`;
  if (already) return "Bạn đã lưu những quán này rồi.";
  return "Không có quán nào để lưu.";
}
