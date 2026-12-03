// Kết nối SSE tới /me/chat/stream: server đẩy tin xuống, gửi tin bằng POST thường.
// Trình duyệt tự kết nối lại và tự gửi Last-Event-ID, nên tin lỡ lúc mất mạng được bù lại.
// App giữ MỘT kết nối; các màn hình chat đăng ký nghe qua onChatEvent.

const listeners = new Set();
export const onChatEvent = (fn) => {
  listeners.add(fn);
  return () => listeners.delete(fn);
};
const emit = (ev) => listeners.forEach((fn) => fn(ev));

const TYPES = ["message", "message_updated", "message_deleted", "conversation_updated", "poll_updated", "places_updated", "ready", "resync"];

export function startChatStream() {
  if (typeof EventSource === "undefined") return () => {};
  let es = new EventSource("/me/chat/stream");
  let everOpened = false;
  for (const type of TYPES) {
    es.addEventListener(type, (e) => {
      try {
        const ev = JSON.parse(e.data);
        // "ready" sau lần kết nối lại = có thể đã lỡ tin không có id (xoá tin, đổi nhóm) → báo màn hình đồng bộ lại
        emit(type === "ready" && everOpened ? { type: "resync" } : ev);
        if (type === "ready") everOpened = true;
      } catch {
        /* sự kiện hỏng: bỏ qua */
      }
    });
  }
  es.addEventListener("error", () => {
    if (es.readyState === EventSource.CLOSED) es = null; // 401 hoặc server từ chối: không thử lại liên tục
  });
  return () => es?.close();
}
