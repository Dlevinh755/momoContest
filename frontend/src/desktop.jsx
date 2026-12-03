// Bố cục riêng cho màn rộng (>= 1024px): thanh đen bên trái, cột danh sách, vùng làm việc (bản đồ mặc định).
// Bản điện thoại / tablet không dùng file này ngoài NavBadge.
import { useSyncExternalStore } from "react";
import { Compass, Map as MapIcon, MessageCircle, Plus, Users, X } from "lucide-react";

const DESKTOP = "(min-width: 1024px)";
const WIDE = "(min-width: 1280px)";

const useMedia = (query) =>
  useSyncExternalStore(
    (cb) => {
      const mq = window.matchMedia(query);
      mq.addEventListener("change", cb);
      return () => mq.removeEventListener("change", cb);
    },
    () => window.matchMedia(query).matches,
    () => false,
  );

/** true khi cửa sổ đủ rộng cho bố cục desktop; tự đổi khi người dùng kéo giãn cửa sổ. */
export const useDesktop = () => useMedia(DESKTOP);
/** >= 1280px: đủ chỗ để chat tách 2 ô (hẹp hơn thì chat vẫn là một cột như điện thoại). */
export const useWide = () => useMedia(WIDE);

const cx = (...a) => a.filter(Boolean).join(" ");

export function NavBadge({ n }) {
  if (!n) return null;
  return <span aria-hidden="true" className="absolute -right-2.5 -top-1.5 grid min-w-[1.1rem] place-items-center rounded-full bg-brand-500 px-1 text-[0.65rem] font-extrabold leading-[1.1rem] text-white ring-2 ring-black">{n > 99 ? "99+" : n}</span>;
}

/** Thanh đen bên trái. `active` = "map" | "chat" | "friends" | "discover" | "account" | ... (panel đang mở trong vùng làm việc). */
export function Rail({ logo, active, onPick, onAdd, initial, chatUnread = 0, friendRequests = 0 }) {
  const item = "relative flex w-[4.25rem] flex-col items-center gap-1 rounded-2xl py-2.5 text-[0.7rem] font-bold transition active:scale-95";
  const entries = [
    ["map", "Bản đồ", MapIcon, 0, "Bản đồ"],
    ["chat", "Chat", MessageCircle, chatUnread, `Chat${chatUnread ? `, ${chatUnread} tin chưa đọc` : ""}`],
    ["friends", "Bạn bè", Users, friendRequests, `Bạn bè${friendRequests ? `, ${friendRequests} lời mời` : ""}`],
    ["discover", "Khám phá", Compass, 0, "Khám phá"],
  ];
  return (
    <nav aria-label="Điều hướng" className="flex w-[5.25rem] shrink-0 flex-col items-center bg-black py-5 text-white">
      <div className="mb-7 text-[2.1rem]">{logo}</div>
      <div className="flex flex-1 flex-col items-center gap-1">
        {entries.map(([key, label, Icon, badge, aria]) => (
          <button key={key} onClick={() => onPick(key)} aria-label={aria} aria-current={active === key ? "page" : undefined}
            className={cx(item, active === key ? "bg-white/10 text-white" : "text-white/60 hover:text-white")}>
            {active === key && <span aria-hidden="true" className="absolute -left-2 bottom-3 top-3 w-[3px] rounded-full bg-brand-500" />}
            <span className="relative grid place-items-center"><Icon className="size-6" /><NavBadge n={badge} /></span>
            {label}
          </button>
        ))}
        <button onClick={onAdd} aria-label="Thêm quán"
          className="mt-4 grid size-12 place-items-center rounded-full bg-brand-500 text-white transition hover:bg-brand-400 active:scale-95">
          <Plus className="size-7" strokeWidth={3} />
        </button>
      </div>
      <button onClick={() => onPick("account")} aria-label="Tài khoản" aria-current={active === "account" ? "page" : undefined}
        className={cx("grid size-11 place-items-center rounded-full text-base font-extrabold uppercase transition",
          active === "account" ? "bg-brand-500 text-black" : "bg-white text-black hover:bg-brand-100")}>
        {initial}
      </button>
    </nav>
  );
}

/** Khung của một panel trong vùng làm việc. `bare`: nội dung tự vẽ đầu trang (chat); `flush`: nội dung tự chia chiều cao. */
export function Pane({ title, onClose, children, bare = false, flush = false }) {
  return (
    <section aria-label={title} className="flex h-full min-h-0 flex-col">
      {!bare && (
        <header className="flex shrink-0 items-center gap-3 px-8 pb-2 pt-6">
          <h2 className="min-w-0 flex-1 truncate text-3xl font-black tracking-tight">{title}</h2>
          <button onClick={onClose} aria-label="Đóng" className="grid size-11 place-items-center rounded-full bg-paper hover:bg-line"><X className="size-5" /></button>
        </header>
      )}
      {flush ? (
        <div className="flex min-h-0 flex-1 flex-col">{children}</div>
      ) : (
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-8 pb-12 pt-3">
          <div className="mx-auto max-w-3xl">{children}</div>
        </div>
      )}
    </section>
  );
}
