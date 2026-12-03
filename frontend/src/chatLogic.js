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
  if (msg.kind === "bot") return `MealMeal AI: ${msg.text || ""}`;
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
// Quán thêm tại chỗ / từ link Maps mà chưa có địa chỉ nhưng đã có vị trí vẫn cho chọn: server sẽ tra địa chỉ từ vị trí khi gửi
export const hasAddress = (e) => !!(e.place.resolved_address || e.place.address || "").trim();
export const sendablePlaces = (entries) =>
  entries.filter((e) => hasAddress(e) || (e.origin && e.geo && e.geo.lat != null && e.geo.lon != null));

// Tin có gọi MealMeal AI không (cùng quy tắc server: "@MealMeal" đúng cả từ, không phân biệt hoa thường)
export const hasMention = (text) => /@mealmeal(?![\p{L}\p{N}_])/iu.test(text || "");

// Bình chọn: tin hệ thống thông báo bình chọn mới mang `poll_id`; tin bot mang `poll_draft` (bản nháp chờ xác nhận)
export const pollById = (polls) => new Map(polls.map((p) => [p.id, p]));

// Bản nháp của bot còn xác nhận được không: chưa có bình chọn nào được tạo từ nó
export const draftUsed = (msg, polls) => polls.some((p) => p.draft_message_id === msg.id);

// Phần trăm phiếu của từng lựa chọn (để vẽ thanh); không có phiếu thì 0
export function pollShares(poll) {
  const total = poll.counts.reduce((a, b) => a + b, 0);
  return poll.counts.map((n) => (total ? Math.round((n / total) * 100) : 0));
}

// Nhãn trạng thái: "Còn 25 phút" / "Đã đóng" / "Đang mở"; `now` truyền vào để test được
export function pollStatus(poll, now = Date.now()) {
  if (poll.status !== "open") return poll.tie ? "Đã đóng · hoà" : "Đã đóng";
  if (!poll.closes_at) return "Đang mở";
  const mins = Math.ceil((new Date(poll.closes_at).getTime() - now) / 60000);
  if (Number.isNaN(mins)) return "Đang mở";
  if (mins <= 0) return "Sắp đóng";
  if (mins < 60) return `Còn ${mins} phút`;
  if (mins < 24 * 60) return `Còn ${Math.ceil(mins / 60)} giờ`;
  return `Còn ${Math.ceil(mins / (24 * 60))} ngày`;
}

// Ai đóng được: người tạo hoặc chủ nhóm
export const canClosePoll = (poll, conv, meId) => poll.status === "open" && (poll.created_by === meId || conv.role === "owner");

// Sự kiện poll_updated không kèm phiếu của riêng mình: suy ra từ danh sách phiếu công khai
export const withMyVote = (poll, meId) => ({ ...poll, my_vote: poll.votes.find((v) => v.user.id === meId)?.option_index ?? null });

// Danh sách quán của nhóm: nhãn "người gửi · 12/03 18:30" (giờ địa phương)
export function sentLabel(place, now = new Date()) {
  const d = new Date(place.sent_at);
  const by = place.sent_by ? `${place.sent_by} gửi` : "";
  if (Number.isNaN(+d)) return by;
  const hm = d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
  const sameDay = d.toDateString() === now.toDateString();
  const when = sameDay ? `hôm nay ${hm}` : `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")} ${hm}`;
  return [by, when].filter(Boolean).join(" · ");
}

// Gỡ quán khỏi danh sách (cập nhật lạc quan): bỏ quán có ref đó
export const withoutPlace = (places, ref) => places.filter((p) => p.ref !== ref);
