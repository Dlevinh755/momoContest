// Logic thuần của chat (gộp tin, cập nhật danh sách theo sự kiện realtime, xem trước tin) — test bằng `node --test`.

// Gộp tin mới vào danh sách đã có: loại trùng theo id (SSE có thể gửi lặp khi bù tin), sắp tăng dần, tin đã xoá thắng.
export function mergeMessages(existing, incoming) {
  const byId = new Map(existing.map((m) => [m.id, m]));
  for (const m of incoming) {
    const old = byId.get(m.id);
    byId.set(m.id, old?.deleted ? old : m);
  }
  return [...byId.values()].sort((a, b) => a.id - b.id);
}

export function markDeleted(messages, id) {
  return messages.map((m) => (m.id === id ? { ...m, deleted: true, text: null, card: null } : m));
}

export const totalUnread = (convs) => convs.reduce((n, c) => n + (c.unread || 0), 0);

const lastId = (c) => c.last_message?.id ?? 0;

// Sắp xếp: cuộc trò chuyện có tin mới nhất lên đầu
export const sortConversations = (convs) => [...convs].sort((a, b) => lastId(b) - lastId(a) || b.id - a.id);

// Áp một sự kiện "message" vào danh sách. Trả {convs, missing}: missing = cuộc trò chuyện chưa có trong danh sách
// (vừa được thêm vào nhóm) nên cần tải lại danh sách.
export function applyMessage(convs, event, meId, openId) {
  const msg = event.message;
  const idx = convs.findIndex((c) => c.id === event.conversation_id);
  if (idx < 0) return { convs, missing: true };
  const c = convs[idx];
  if (lastId(c) >= msg.id) return { convs, missing: false }; // đã có (trùng)
  const mine = msg.sender?.id === meId;
  const counts = msg.kind !== "system" && !mine && event.conversation_id !== openId;
  const next = { ...c, last_message: msg, unread: (c.unread || 0) + (counts ? 1 : 0) };
  return { convs: sortConversations(convs.map((x, i) => (i === idx ? next : x))), missing: false };
}

export function markConversationRead(convs, id) {
  return convs.map((c) => (c.id === id ? { ...c, unread: 0 } : c));
}

// Tin cuối hiển thị ở danh sách
export function previewText(msg, meId) {
  if (!msg) return "Chưa có tin nhắn";
  if (msg.deleted) return "Tin nhắn đã xoá";
  const who = msg.kind === "system" ? "" : msg.sender?.id === meId ? "Bạn: " : "";
  if (msg.kind === "place") return `${who}📍 ${msg.card?.place?.name || "Một quán ăn"}`;
  return `${who}${msg.text || ""}`;
}

export const senderName = (s) => s?.display_name || s?.username || "Ai đó";

// Ai xoá được tin nào: tin của mình; chủ nhóm xoá được mọi tin (trừ tin hệ thống)
export function canDelete(msg, conv, meId) {
  if (msg.deleted || msg.kind === "system") return false;
  return msg.sender?.id === meId || (conv.kind === "group" && conv.role === "owner");
}

export const canReport = (msg, meId) => !msg.deleted && msg.kind !== "system" && msg.sender?.id !== meId && !!msg.sender?.id;

// Link mời vào nhóm: /g/<mã>
export const joinUrl = (origin, token) => `${origin.replace(/\/$/, "")}/g/${token}`;
export function parseGroupPath(pathname) {
  const m = /^\/g\/([\w-]{10,64})\/?$/.exec(pathname || "");
  return m ? m[1] : null;
}

// Bạn bè chưa ở trong nhóm (để chọn khi thêm thành viên)
export function notMembers(friends, members) {
  const have = new Set(members.map((m) => m.id));
  return friends.filter((f) => !have.has(f.id));
}

// Quán gửi được vào chat: phải có địa chỉ (cùng quy tắc server)
export const sendablePlaces = (entries) =>
  entries.filter((e) => (e.place.resolved_address || e.place.address || "").trim());
