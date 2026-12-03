import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, Check, ChevronLeft, Copy, ExternalLink, Link2, ListChecks, Loader2, MapPin, MessageCircle, MoreHorizontal, Plus, Send, Settings, Sparkles, UtensilsCrossed, Users } from "lucide-react";
import { api, ApiError } from "./api.js";
import { onChatEvent } from "./chatStream.js";
import {
  applyMessage, canDelete, canReport, draftUsed, hasMention, joinUrl, markConversationRead, markDeleted, mergeMessages,
  notMembers, pollById, withMyVote, previewText, senderName, sendablePlaces, sortConversations,
} from "./chatLogic.js";
import { shortLabel, splitLinks } from "./link.js";
import { PlaceMini } from "./Lists.jsx";
import { CatBusy } from "./Logo.jsx";
import { CatArt, UserAvatar } from "./art.jsx";
import PlatformIcon from "./PlatformIcon.jsx";
import { GroupPlaces, PollCard, PollComposer } from "./Polls.jsx";

const field =
  "w-full rounded-2xl border border-line bg-paper px-4 py-2.5 text-sm outline-none transition placeholder:text-muted/70 focus:border-ink";
const btn = "rounded-full px-3 py-1.5 text-xs font-bold transition disabled:opacity-40";
const primary = `${btn} bg-brand-500 text-white hover:bg-brand-600`;
const ghost = `${btn} bg-paper text-ink hover:bg-line`;

// Đã mở nút gửi quán lần nào chưa: chưa thì có chú thích "Gửi quán ăn ngay" nổi trên nút và nút đập nhịp
const PLACE_HINT_KEY = "mealmeal_sent_place";

const REASONS =[["spam", "Spam / quảng cáo"], ["quay_roi", "Quấy rối"], ["gia_mao", "Giả mạo"], ["khac", "Lý do khác"]];

function Avatar({ name, className = "size-10" }) {
  return <UserAvatar name={name} className={className} />;
}

const timeOf = (iso) => {
  const d = new Date(iso);
  return Number.isNaN(+d) ? "" : d.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
};

/* ---------- Gửi quán: chọn từ thư viện của mình ---------- */
function PlacePicker({ places, onPick, onClose }) {
  const list = sendablePlaces(places);
  const [withRating, setWithRating] = useState(false);
  return (
    <div className="rounded-2xl border border-orange-100 bg-white p-3 shadow-lg dark:border-stone-700 dark:bg-stone-900">
      <div className="mb-2 flex items-center justify-between">
        <p className="text-sm font-bold">Gửi một quán</p>
        <button onClick={onClose} className={ghost}>Đóng</button>
      </div>
      <label className="mb-2 flex items-center gap-2 text-xs text-stone-500">
        <input type="checkbox" checked={withRating} onChange={(e) => setWithRating(e.target.checked)} />
        Kèm sao và nhận xét của tôi (ghi chú riêng không bao giờ được gửi)
      </label>
      {list.length === 0 ? (
        <p className="text-sm text-stone-500">Chưa có quán nào đủ thông tin (cần có địa chỉ) để gửi.</p>
      ) : (
        <ul className="max-h-56 space-y-1 overflow-y-auto">
          {list.map((e) => (
            <li key={e.id}>
              <button onClick={() => onPick(e, withRating)} className="w-full rounded-xl px-3 py-2 text-left hover:bg-orange-50 dark:hover:bg-stone-800">
                <p className="truncate text-sm font-semibold">{e.place.name}</p>
                <p className="truncate text-xs text-stone-500">{e.place.resolved_address || e.place.address || "Chưa có địa chỉ, sẽ tra từ vị trí khi gửi"}</p>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/* ---------- Bản nháp bình chọn do MealMeal AI soạn: cần một thành viên bấm xác nhận ---------- */
function DraftBox({ msg, used, onConfirm }) {
  const d = msg.poll_draft;
  return (
    <div className="mt-2 rounded-xl bg-white/80 p-2.5 text-sm dark:bg-stone-900/60">
      <p className="font-semibold">Bản nháp bình chọn: {d.question}</p>
      <p className="mt-0.5 text-xs text-stone-500">{d.names.join(" · ")}</p>
      {used ? (
        <p className="mt-1.5 text-xs text-stone-400">Đã tạo bình chọn từ bản nháp này.</p>
      ) : (
        <button onClick={() => onConfirm(msg)} className={`${primary} mt-1.5`}>Tạo bình chọn này</button>
      )}
    </div>
  );
}

/* ---------- Link trong tin nhắn: chip rút gọn + trạng thái "đang lấy quán" ---------- */
function linkStatus(l) {
  const n = (k, one) => (k > 0 ? one(k) : null);
  switch (l.status) {
    case "pending":
    case "working":
      return { tone: "busy", text: "MealMeal đang lấy quán từ link này…" };
    case "done": {
      const parts = [n(l.added, (k) => `Đã thêm ${k} quán vào danh sách`), n(l.already, (k) => `${k} quán đã có trong danh sách`)].filter(Boolean);
      return { tone: "ok", text: parts.join(" · ") || "Xong" };
    }
    case "empty":
      return { tone: "info", text: l.skipped > 0 ? `Có ${l.skipped} quán nhưng chưa có địa chỉ nên chưa thêm vào danh sách` : "Không tìm thấy quán nào trong link này" };
    case "failed":
    case "limited":
      return { tone: "error", text: l.error || "Không xử lý được link này" };
    default:
      return null;
  }
}

function LinkStatus({ link, mine }) {
  const st = linkStatus(link);
  if (!st) return null;
  const color = mine
    ? "text-canvas/90"
    : st.tone === "ok" ? "text-emerald-700 dark:text-emerald-400" : st.tone === "error" ? "text-rose-600 dark:text-rose-400" : "text-stone-500 dark:text-stone-400";
  return (
    <p role="status" className={`mt-1 flex items-center gap-1.5 text-xs font-semibold ${color}`}>
      {st.tone === "busy" ? <CatBusy className="size-6 shrink-0" {...(mine ? { body: "#fff6e8", face: "#f25c0a" } : {})} /> : st.tone === "ok" ? <Check className="size-3.5 shrink-0" strokeWidth={3} /> : <AlertCircle className="size-3.5 shrink-0" />}
      <span className="min-w-0">{st.text}</span>
    </p>
  );
}

function LinkChip({ link, mine }) {
  const href = /^https?:\/\//i.test(link.url) ? link.url : `https://${link.url}`;
  return (
    <a href={href} target="_blank" rel="noreferrer noopener" title={link.url}
      className={`my-1 flex max-w-full items-center gap-2 rounded-xl px-2.5 py-1.5 text-sm font-semibold no-underline transition ${mine ? "bg-canvas/15 text-canvas hover:bg-canvas/25" : "bg-canvas text-ink hover:bg-line"}`}>
      {link.kind === "maps" ? <MapPin className="size-5 shrink-0 text-rose-500" />
        : link.platform ? <PlatformIcon platform={link.platform} className="size-5" /> : <Link2 className="size-5 shrink-0" />}
      <span className="min-w-0 flex-1 truncate">{shortLabel(link.url)}</span>
      <ExternalLink className="size-3.5 shrink-0 opacity-60" />
    </a>
  );
}

/** Nội dung tin chữ: chữ thường + chip cho từng link; link xử lý được kèm dòng trạng thái từ msg.links. */
function MessageText({ msg, mine }) {
  const parts = splitLinks(msg.text || "");
  const byUrl = new Map((msg.links || []).map((l) => [l.url, l]));
  return (
    <div className="min-w-0">
      {parts.map((p, i) => {
        if (p.link)
          return (
            <div key={i}>
              <LinkChip link={p.link} mine={mine} />
              {byUrl.has(p.link.url) && <LinkStatus link={byUrl.get(p.link.url)} mine={mine} />}
            </div>
          );
        // khoảng trắng/xuống dòng sát chip bỏ đi (chip đã là một khối riêng), tránh dòng trống thừa
        const t = (i > 0 ? p.text.trimStart() : p.text);
        const text = i < parts.length - 1 ? t.trimEnd() : t;
        return text ? <span key={i} className="block whitespace-pre-wrap break-words">{text}</span> : null;
      })}
    </div>
  );
}

/* ---------- Một tin nhắn ---------- */
function Bubble({ msg, conv, meId, polls, onDelete, onReport, onSaveCard }) {
  const [menu, setMenu] = useState(false);
  if (msg.kind === "system") {
    const poll = msg.poll_id ? polls.map.get(msg.poll_id) : null;
    return (
      <li className="py-1">
        <p className="text-center text-xs text-stone-400">{msg.text}</p>
        {poll && <div className="mt-1.5"><PollCard poll={poll} conv={conv} meId={meId} onVote={polls.onVote} onClose={polls.onClose} onRevote={polls.onRevote} /></div>}
      </li>
    );
  }
  const bot = msg.kind === "bot";
  const mine = msg.sender?.id === meId;
  const showName = bot || (conv.kind === "group" && !mine);
  const del = canDelete(msg, conv, meId);
  const rep = canReport(msg, meId);
  const menuBtn = (
    <button onClick={() => setMenu((v) => !v)} aria-label="Tuỳ chọn tin nhắn" className="p-1 text-stone-300 opacity-60 hover:text-stone-500 group-hover:opacity-100">
      <MoreHorizontal className="size-4" />
    </button>
  );
  return (
    <li className={`flex ${mine ? "justify-end" : "justify-start"}`}>
      <div className={`group max-w-[85%] ${mine ? "items-end" : "items-start"} flex flex-col`}>
        {showName && (
          <span className="mb-0.5 flex items-center gap-1 px-1 text-xs font-semibold text-stone-500">
            {bot && <Sparkles className="size-3 text-brand-500" />}{bot ? "MealMeal AI" : senderName(msg.sender)}
          </span>
        )}
        <div className="flex items-end gap-1">
          {mine && (del || rep) && !msg.deleted && menuBtn}
          {msg.deleted ? (
            <p className="rounded-2xl border border-dashed border-line px-3 py-1.5 text-sm italic text-muted">Tin nhắn đã xoá</p>
          ) : msg.kind === "place" ? (
            <ul className="w-72 max-w-full"><PlaceMini card={msg.card} onSave={mine ? undefined : () => onSaveCard(msg)} /></ul>
          ) : bot ? (
            <div className="rounded-2xl rounded-bl-md bg-brand-100 px-3.5 py-2 text-[0.95rem] text-black dark:bg-brand-500/25 dark:text-ink">
              <p className="whitespace-pre-wrap break-words">{msg.text}</p>
              {msg.poll_draft && <DraftBox msg={msg} used={draftUsed(msg, polls.list)} onConfirm={polls.onConfirmDraft} />}
            </div>
          ) : (
            <div className={`min-w-0 rounded-2xl px-3.5 py-2 text-[0.95rem] ${mine ? "rounded-br-md bg-ink text-canvas" : "rounded-bl-md bg-paper text-ink"}`}>
              <MessageText msg={msg} mine={mine} />
            </div>
          )}
          {!mine && (del || rep) && !msg.deleted && menuBtn}
        </div>
        <span className="px-1 text-[0.65rem] text-stone-400">{timeOf(msg.created_at)}</span>
        {menu && (
          <div className="mt-1 flex gap-3 rounded-full bg-paper px-4 py-2 text-xs font-bold">
            {del && <button onClick={() => { setMenu(false); onDelete(msg); }} className="text-rose-600">Xoá tin</button>}
            {rep && <button onClick={() => { setMenu(false); onReport(msg); }} className="text-stone-600 dark:text-stone-300">Báo cáo</button>}
          </div>
        )}
      </div>
    </li>
  );
}

function ReportBox({ msg, onSend, onCancel }) {
  const [reason, setReason] = useState("quay_roi");
  const [detail, setDetail] = useState("");
  return (
    <div className="space-y-2 rounded-2xl bg-orange-50/70 p-3 dark:bg-stone-900">
      <p className="text-xs font-semibold">Báo cáo tin của {senderName(msg.sender)}</p>
      <select className={field} value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Lý do">
        {REASONS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <textarea className={`${field} resize-none`} rows={2} maxLength={500} placeholder="Mô tả thêm (tuỳ chọn)" value={detail} onChange={(e) => setDetail(e.target.value)} />
      <div className="flex justify-end gap-2">
        <button onClick={onCancel} className={ghost}>Huỷ</button>
        <button onClick={() => onSend(reason, detail.trim())} className={primary}>Gửi báo cáo</button>
      </div>
    </div>
  );
}

/* ---------- Một trang toàn màn hình trong tờ chat: thanh tiêu đề có nút quay lại + thân tự cuộn ---------- */
const backBtn = "grid size-11 shrink-0 place-items-center rounded-full bg-paper";
const bar = "-mx-4 flex shrink-0 items-center gap-3 px-4 pb-2 pt-4";

function Page({ title, onBack, children }) {
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className={bar}>
        <button onClick={onBack} aria-label="Quay lại" className={backBtn}><ChevronLeft className="size-6" /></button>
        <h2 className="min-w-0 flex-1 truncate text-2xl font-black tracking-tight">{title}</h2>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain pb-10 pt-4">{children}</div>
    </div>
  );
}

/* ---------- Cài đặt nhóm ---------- */
function GroupSettings({ conv, meId, friends, onBack, onToast, onChanged, onLeft, onOpenPlaces }) {
  const [name, setName] = useState(conv.name);
  const [picked, setPicked] = useState([]);
  const [reports, setReports] = useState([]);
  const owner = conv.role === "owner";
  const candidates = notMembers(friends, conv.members);
  const link = conv.join_token ? joinUrl(window.location.origin, conv.join_token) : "";

  useEffect(() => {
    if (owner) api.chatReports(conv.id).then(setReports).catch(() => {});
  }, [conv.id, owner]);

  const run = async (fn, msg) => {
    try {
      await fn();
      if (msg) onToast(msg);
      onChanged();
    } catch (e) {
      onToast(e.message);
    }
  };

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link);
      onToast("Đã sao chép link mời.");
    } catch {
      onToast(link);
    }
  };

  return (
    <Page title={`Cài đặt · ${conv.name}`} onBack={onBack}>
    <div className="space-y-6">

      {owner && (
        <div className="flex gap-2">
          <input className={field} value={name} maxLength={60} aria-label="Tên nhóm" onChange={(e) => setName(e.target.value)} />
          <button disabled={!name.trim() || name.trim() === conv.name} onClick={() => run(() => api.renameChat(conv.id, name.trim()), "Đã đổi tên nhóm.")} className={primary}>Lưu</button>
        </div>
      )}

      <section>
        <h3 className="mb-2 text-sm font-extrabold">Thành viên <span className="text-xs font-semibold text-stone-400">{conv.members.length}</span></h3>
        <ul className="divide-y divide-orange-50 dark:divide-stone-800">
          {conv.members.map((m) => (
            <li key={m.id} className="flex items-center gap-3 py-2">
              <Avatar name={senderName(m)} className="size-8" />
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold">{senderName(m)}{m.id === meId ? " (bạn)" : ""}</p>
                <p className="truncate text-xs text-stone-500">@{m.username}{m.role === "owner" ? " · chủ nhóm" : ""}</p>
              </div>
              {owner && m.id !== meId && (
                <button onClick={() => run(() => api.removeChatMember(conv.id, m.id), "Đã mời ra khỏi nhóm.")} className="text-xs font-semibold text-stone-400 hover:text-rose-600">Mời ra</button>
              )}
            </li>
          ))}
        </ul>
      </section>

      <section>
        <button onClick={onOpenPlaces} className="flex w-full items-center justify-between rounded-2xl border border-orange-100 px-3 py-2.5 text-left text-sm font-extrabold hover:bg-orange-50 dark:border-stone-800 dark:hover:bg-stone-900">
          Danh sách quán của nhóm <span className="text-xs font-semibold text-brand-600">Xem · gỡ quán</span>
        </button>
      </section>

      <section>
        <h3 className="mb-2 text-sm font-extrabold">Thêm bạn bè vào nhóm</h3>
        {candidates.length === 0 ? (
          <p className="text-sm text-stone-500">Bạn bè của bạn đều đã ở trong nhóm.</p>
        ) : (
          <>
            <ul className="max-h-44 space-y-1 overflow-y-auto">
              {candidates.map((f) => (
                <li key={f.id}>
                  <label className="flex items-center gap-2 text-sm">
                    <input type="checkbox" checked={picked.includes(f.id)} onChange={() => setPicked(picked.includes(f.id) ? picked.filter((x) => x !== f.id) : [...picked, f.id])} />
                    {senderName(f)} <span className="text-xs text-stone-400">@{f.username}</span>
                  </label>
                </li>
              ))}
            </ul>
            <button disabled={!picked.length} onClick={() => run(async () => { await api.addChatMembers(conv.id, picked); setPicked([]); }, "Đã thêm thành viên.")} className={`${primary} mt-2`}>
              Thêm {picked.length || ""} người
            </button>
          </>
        )}
      </section>

      {owner && (
        <section className="rounded-2xl border border-orange-100 p-3 dark:border-stone-800">
          <label className="flex items-center justify-between text-sm font-semibold">
            Link mời vào nhóm
            <input type="checkbox" checked={!!conv.join_token} onChange={(e) => run(() => api.chatJoinLink(conv.id, { enabled: e.target.checked }))} aria-label="Bật link mời" />
          </label>
          <p className="mt-1 text-xs text-stone-500">Ai có link (đã đăng nhập) đều vào được nhóm. Vào nhóm không tự thành bạn bè và không xem được thư viện của ai.</p>
          {link && (
            <div className="mt-2">
              <div className="flex items-center gap-2">
                <input readOnly value={link} className={`${field} min-w-0 text-xs`} onFocus={(e) => e.target.select()} aria-label="Link mời" />
                <button onClick={copy} className={primary} aria-label="Sao chép"><Copy className="size-3.5" /></button>
              </div>
              <button onClick={() => run(() => api.chatJoinLink(conv.id, { regenerate: true }), "Đã đổi link; link cũ không còn dùng được.")} className="mt-1.5 text-xs font-semibold text-stone-400 hover:text-brand-600">Đổi link mới</button>
            </div>
          )}
        </section>
      )}

      {owner && reports.length > 0 && (
        <section>
          <h3 className="mb-2 text-sm font-extrabold">Báo cáo tin nhắn <span className="text-xs font-semibold text-stone-400">{reports.length}</span></h3>
          <ul className="space-y-2">
            {reports.map((r) => (
              <li key={r.id} className="rounded-xl border border-orange-100 p-3 text-sm dark:border-stone-800">
                <p><b>@{r.reporter?.username}</b> báo cáo <b>@{r.reported?.username ?? "?"}</b> · {REASONS.find(([k]) => k === r.reason)?.[1]}</p>
                {r.detail && <p className="mt-0.5 text-xs italic text-stone-500">“{r.detail}”</p>}
                <p className="mt-1 line-clamp-2 text-xs text-stone-500">{r.context.at(-1)?.text || r.context.at(-1)?.card || ""}</p>
                <button onClick={async () => { try { await api.resolveChatReport(conv.id, r.id); setReports((x) => x.filter((y) => y.id !== r.id)); } catch (e) { onToast(e.message); } }} className="mt-1 text-xs font-bold text-emerald-600">Đã xử lý</button>
              </li>
            ))}
          </ul>
        </section>
      )}

      <button onClick={async () => { try { await api.leaveChat(conv.id); onToast("Đã rời nhóm."); onLeft(); } catch (e) { onToast(e.message); } }}
        className="text-sm font-semibold text-stone-400 hover:text-rose-600">Rời nhóm</button>
    </div>
    </Page>
  );
}

/* ---------- Khung chat ---------- */
function ChatView({ convId, meId, places, friends, onBack, onToast, onListChanged, hideBack = false }) {
  const [conv, setConv] = useState(null);
  const [messages, setMessages] = useState([]);
  const [hasMore, setHasMore] = useState(false);
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [picker, setPicker] = useState(false);
  const [seenPlaceHint, setSeenPlaceHint] = useState(() => {
    try { return localStorage.getItem(PLACE_HINT_KEY) === "1"; } catch { return false; }
  });
  const markPlaceHintSeen = () => {
    setSeenPlaceHint(true);
    try { localStorage.setItem(PLACE_HINT_KEY, "1"); } catch { /* không có localStorage: chỉ mất việc ghi nhớ gợi ý */ }
  };
  const [settings, setSettings] = useState(false);
  const [placesPage, setPlacesPage] = useState(false);
  const [reporting, setReporting] = useState(null);
  const [polls, setPolls] = useState([]);
  const [composer, setComposer] = useState(false);
  const [pinned, setPinned] = useState(false);
  const [aiPending, setAiPending] = useState(false);
  const aiTimer = useRef(null);
  const bottomRef = useRef(null);
  const lastRead = useRef(0);
  const nearBottom = useRef(true);
  const scroller = useRef(null);
  // Callback của cha đổi mỗi lần render: giữ trong ref để các hàm tải dữ liệu bên dưới không bị tạo lại (tránh tải lặp)
  const cb = useRef({});
  cb.current = { onToast, onBack, onListChanged };

  const markRead = useCallback((list) => {
    const top = list.at(-1)?.id || 0;
    if (top > lastRead.current && !document.hidden) {
      lastRead.current = top;
      api.markRead(convId, top).then(() => cb.current.onListChanged()).catch(() => {});
    }
  }, [convId]);

  const loadConv = useCallback(
    () => api.chat(convId).then(setConv).catch((e) => { cb.current.onToast(e.message); cb.current.onBack(); }),
    [convId],
  );

  const load = useCallback(async () => {
    try {
      const r = await api.chatMessages(convId);
      setMessages(r.messages);
      setHasMore(r.has_more);
      markRead(r.messages);
    } catch (e) {
      cb.current.onToast(e.message);
    }
  }, [convId, markRead]);

  const loadPolls = useCallback(() => api.polls(convId).then(setPolls).catch(() => {}), [convId]);
  const putPoll = useCallback((poll) => setPolls((ps) => (ps.some((p) => p.id === poll.id) ? ps.map((p) => (p.id === poll.id ? poll : p)) : [poll, ...ps])), []);
  const pollCall = useCallback(async (fn) => {
    try {
      putPoll(await fn());
    } catch (e) {
      cb.current.onToast(e.message);
      loadPolls();
    }
  }, [putPoll, loadPolls]);
  const stopAiPending = useCallback(() => { clearTimeout(aiTimer.current); setAiPending(false); }, []);
  useEffect(() => () => clearTimeout(aiTimer.current), []);

  useEffect(() => {
    loadConv();
    load();
    loadPolls();
  }, [loadConv, load, loadPolls]);

  // Sự kiện realtime của cuộc trò chuyện đang mở
  useEffect(
    () =>
      onChatEvent(async (ev) => {
        if (ev.type === "resync") {
          loadConv();
          load();
          loadPolls();
        } else if (ev.conversation_id !== convId) {
          return;
        } else if (ev.type === "message") {
          if (ev.message.kind === "bot") stopAiPending();
          setMessages((m) => {
            const merged = mergeMessages(m, [ev.message]);
            markRead(merged);
            return merged;
          });
        } else if (ev.type === "message_updated") {
          setMessages((m) => mergeMessages(m, [ev.message]));   // vd: link đang lấy quán → đã thêm N quán
        } else if (ev.type === "message_deleted") {
          setMessages((m) => markDeleted(m, ev.message_id));
        } else if (ev.type === "poll_updated") {
          putPoll(withMyVote(ev.poll, meId));
        } else if (ev.type === "conversation_updated") {
          loadConv();
        }
      }),
    [convId, meId, load, loadConv, loadPolls, putPoll, markRead, stopAiPending],
  );

  // Cuộn xuống khi có tin mới, trừ khi người dùng đang đọc tin cũ
  useEffect(() => {
    if (nearBottom.current) bottomRef.current?.scrollIntoView({ block: "end" });
  }, [messages, picker, reporting]);

  const onScroll = () => {
    const el = scroller.current;
    if (el) nearBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 120;
  };

  const older = async () => {
    try {
      const r = await api.chatMessages(convId, { before: messages[0]?.id });
      nearBottom.current = false;
      setMessages((m) => mergeMessages(m, r.messages));
      setHasMore(r.has_more);
    } catch (e) {
      onToast(e.message);
    }
  };

  const send = async (e) => {
    e?.preventDefault();
    const t = text.trim();
    if (!t || sending) return;
    setSending(true);
    try {
      const m = await api.sendText(convId, t);
      setText("");
      nearBottom.current = true;
      setMessages((x) => mergeMessages(x, [m]));
      if (hasMention(t)) {
        setAiPending(true);
        clearTimeout(aiTimer.current);
        aiTimer.current = setTimeout(() => setAiPending(false), 45000);
      }
    } catch (err) {
      onToast(err instanceof ApiError && err.status === 429 ? "Bạn gửi quá nhanh, chậm lại một chút." : err.message);
    } finally {
      setSending(false);
    }
  };

  const sendPlace = async (entry, withRating) => {
    setPicker(false);
    try {
      const m = await api.sendPlace(convId, entry.id, withRating && !!entry.stars);
      nearBottom.current = true;
      setMessages((x) => mergeMessages(x, [m]));
    } catch (err) {
      onToast(err.message);
    }
  };

  const del = async (msg) => {
    try {
      await api.deleteMessage(convId, msg.id);
      setMessages((m) => markDeleted(m, msg.id));
    } catch (e) {
      onToast(e.message);
    }
  };

  const saveCard = async (msg) => {
    try {
      const { outcome } = await api.saveCard(convId, msg.id);
      onToast(outcome === "saved" ? "Đã lưu quán vào thư viện của bạn." : "Bạn đã lưu quán này rồi.");
      onListChanged({ library: outcome === "saved" });
    } catch (e) {
      onToast(e.message);
    }
  };

  const pollHandlers = {
    onVote: (poll, i) => pollCall(() => api.votePoll(convId, poll.id, i)),
    onClose: (poll) => pollCall(() => api.closePoll(convId, poll.id)),
    onRevote: (poll) => pollCall(() => api.revotePoll(convId, poll.id)),
  };
  const pollCtx = {
    list: polls, map: useMemo(() => pollById(polls), [polls]), ...pollHandlers,
    onConfirmDraft: (msg) => pollCall(() => api.createPoll(convId, { ...msg.poll_draft, draft_message_id: msg.id, closes_in_minutes: null })),
  };
  const openPolls = polls.filter((p) => p.status === "open");

  if (!conv) return <div className="grid place-items-center py-10"><Loader2 className="size-6 animate-spin text-brand-500" /></div>;

  if (settings && placesPage)
    return (
      <Page title={`Danh sách quán · ${conv.name}`} onBack={() => setPlacesPage(false)}>
        <GroupPlaces convId={convId} onToast={onToast}
          onCreatePoll={() => { setPlacesPage(false); setSettings(false); setComposer(true); }} />
      </Page>
    );

  if (settings)
    return (
      <GroupSettings conv={conv} meId={meId} friends={friends} onToast={onToast} onBack={() => setSettings(false)} onOpenPlaces={() => setPlacesPage(true)}
        onChanged={() => { loadConv(); onListChanged(); }} onLeft={() => { onListChanged(); onBack(); }} />
    );

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <header className={`${bar} mb-1`}>
        {!hideBack && <button onClick={onBack} aria-label="Quay lại" className={backBtn}><ChevronLeft className="size-6" /></button>}
        <Avatar name={conv.name} className="size-9" />
        <div className="min-w-0 flex-1">
          <p className="truncate font-bold leading-tight">{conv.name}</p>
          <p className="text-xs text-muted">{conv.kind === "group" ? `${conv.members.length} thành viên` : "Nhắn riêng"}</p>
        </div>
        {conv.kind === "group" && (
          <button onClick={() => setComposer((v) => !v)} aria-label="Tạo bình chọn" title="Tạo bình chọn" className="grid size-11 place-items-center rounded-full bg-paper"><ListChecks className="size-5" /></button>
        )}
        {conv.kind === "group" && (
          <button onClick={() => setSettings(true)} aria-label="Cài đặt nhóm" className="grid size-11 place-items-center rounded-full bg-paper"><Settings className="size-5" /></button>
        )}
      </header>
      <p className="mb-1 px-1 text-[0.68rem] text-muted">@MealMeal đọc khoảng 30 tin gần đây và gửi cho nhà cung cấp AI.</p>
      {openPolls.length > 0 && (
        <div className="mb-1">
          <button onClick={() => setPinned((v) => !v)} aria-expanded={pinned} className="flex items-center gap-1.5 rounded-full bg-moss px-3.5 py-1.5 text-xs font-bold text-white">
            <ListChecks className="size-3.5" /> {openPolls.length} bình chọn đang mở
          </button>
          {pinned && (
            <div className="mt-1.5 max-h-72 space-y-2 overflow-y-auto">
              {openPolls.map((p) => <PollCard key={p.id} poll={p} conv={conv} meId={meId} {...pollHandlers} />)}
            </div>
          )}
        </div>
      )}

      <div ref={scroller} onScroll={onScroll} className="-mx-1 flex-1 space-y-2 overflow-y-auto px-1 py-2">
        {hasMore && <button onClick={older} className="mx-auto block text-xs font-semibold text-brand-600 hover:underline">Tải tin cũ hơn</button>}
        <ul className="space-y-2">
          {messages.map((m) => (
            <Bubble key={m.id} msg={m} conv={conv} meId={meId} polls={pollCtx} onDelete={del} onReport={setReporting} onSaveCard={saveCard} />
          ))}
          {aiPending && <li className="flex items-center gap-1.5 px-1 text-xs italic text-stone-400"><Sparkles className="size-3 animate-pulse text-brand-500" /> MealMeal AI đang trả lời…</li>}
        </ul>
        {reporting && (
          <ReportBox msg={reporting} onCancel={() => setReporting(null)}
            onSend={async (reason, detail) => {
              try {
                await api.reportMessage(convId, reporting.id, reason, detail);
                onToast("Đã gửi báo cáo. Cảm ơn bạn.");
              } catch (e) {
                onToast(e.status === 429 ? "Bạn báo cáo quá nhiều lần, thử lại sau." : e.message);
              }
              setReporting(null);
            }} />
        )}
        <div ref={bottomRef} />
      </div>

      {composer && conv.kind === "group" && (
        <div className="mb-2">
          <PollComposer convId={convId} onToast={onToast} onClose={() => setComposer(false)}
            onCreated={(poll) => { putPoll(poll); setComposer(false); nearBottom.current = true; }} />
        </div>
      )}
      {picker && <div className="mb-2"><PlacePicker places={places} onPick={sendPlace} onClose={() => setPicker(false)} /></div>}
      <form onSubmit={send} className="flex items-end gap-2 pb-3 pt-2">
        <div className="relative shrink-0">
          {!picker && !seenPlaceHint && (
            <span role="tooltip" className="place-hint pointer-events-none absolute bottom-full left-0 mb-3 whitespace-nowrap rounded-2xl bg-stone-900 px-4 py-2.5 text-base font-extrabold text-white shadow-xl dark:bg-white dark:text-stone-900">
              Gửi quán ăn ngay
              <span aria-hidden="true" className="absolute -bottom-1.5 left-4 size-3 rotate-45 bg-stone-900 dark:bg-white" />
            </span>
          )}
          <button type="button" onClick={() => { setPicker((v) => !v); markPlaceHintSeen(); }} aria-label="Gửi quán ăn ngay" title="Gửi quán ăn ngay" aria-expanded={picker}
            className={`grid size-11 place-items-center rounded-full bg-gradient-to-br from-brand-400 to-brand-600 text-white shadow-lg shadow-orange-300/60 ring-2 ring-orange-200 transition hover:brightness-105 active:scale-95 dark:ring-brand-500/40 dark:shadow-none ${seenPlaceHint ? "" : "place-pulse"}`}>
            <UtensilsCrossed className="size-5" strokeWidth={2.4} />
          </button>
        </div>
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={1} maxLength={2000} placeholder="Nhắn tin… (gọi @MealMeal)" aria-label="Tin nhắn"
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) send(e); }}
          className={`${field} max-h-28 min-h-10 resize-none py-2`} />
        <button disabled={!text.trim() || sending} aria-label="Gửi" className="grid size-10 shrink-0 place-items-center rounded-full bg-ink text-canvas hover:opacity-85 disabled:opacity-40">
          <Send className="size-4" />
        </button>
      </form>
    </div>
  );
}

/* ---------- Tạo cuộc trò chuyện mới ---------- */
function NewChat({ friends, onOpen, onBack, onToast }) {
  const [group, setGroup] = useState(false);
  const [name, setName] = useState("");
  const [picked, setPicked] = useState([]);
  const [busy, setBusy] = useState(false);

  const direct = async (f) => {
    try {
      onOpen((await api.openDirect(f.id)).id);
    } catch (e) {
      onToast(e.message);
    }
  };

  const create = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      onOpen((await api.createGroup(name.trim(), picked)).id);
    } catch (err) {
      onToast(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Page title="Cuộc trò chuyện mới" onBack={onBack}>
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-1 rounded-xl bg-stone-100 p-1 dark:bg-stone-800" role="tablist">
        {[[false, "Nhắn bạn"], [true, "Tạo nhóm"]].map(([g, label]) => (
          <button key={label} role="tab" aria-selected={group === g} onClick={() => setGroup(g)}
            className={`rounded-lg py-2 text-xs font-bold ${group === g ? "bg-white shadow dark:bg-stone-700" : "text-stone-500"}`}>{label}</button>
        ))}
      </div>
      {friends.length === 0 ? (
        <div className="py-4 text-center"><CatArt pose="friends" /><p className="mt-2 text-sm text-stone-500">Bạn chưa có bạn bè nào. Hãy kết bạn trước trong mục Bạn bè.</p></div>
      ) : group ? (
        <form onSubmit={create} className="space-y-3">
          <input className={field} placeholder="Tên nhóm (vd: Hội ăn vặt)" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} aria-label="Tên nhóm" />
          <ul className="max-h-60 space-y-1 overflow-y-auto">
            {friends.map((f) => (
              <li key={f.id}>
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={picked.includes(f.id)} onChange={() => setPicked(picked.includes(f.id) ? picked.filter((x) => x !== f.id) : [...picked, f.id])} />
                  {senderName(f)} <span className="text-xs text-stone-400">@{f.username}</span>
                </label>
              </li>
            ))}
          </ul>
          <button disabled={!name.trim() || busy} className={`${primary} w-full py-2.5 text-sm`}>
            {busy && <Loader2 className="mr-1 inline size-4 animate-spin" />} Tạo nhóm{picked.length ? ` với ${picked.length} người` : ""}
          </button>
        </form>
      ) : (
        <ul className="divide-y divide-orange-50 dark:divide-stone-800">
          {friends.map((f) => (
            <li key={f.id}>
              <button onClick={() => direct(f)} className="flex w-full items-center gap-3 py-2.5 text-left hover:bg-orange-50/60 dark:hover:bg-stone-900">
                <Avatar name={senderName(f)} className="size-9" />
                <div className="min-w-0">
                  <p className="truncate text-sm font-semibold">{senderName(f)}</p>
                  <p className="truncate text-xs text-stone-500">@{f.username}</p>
                </div>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
    </Page>
  );
}

/* ---------- Danh sách cuộc trò chuyện (tờ "Trò chuyện") ---------- */
/** `split` (desktop): danh sách hội thoại luôn ở cột trái, cuộc trò chuyện đang chọn ở cột phải. */
export default function ChatPanel({ meId, places, onToast, onUnread, onLibraryChanged, onClose, initialId, split = false }) {
  const [convs, setConvs] = useState(null);
  const [friends, setFriends] = useState([]);
  const [openId, setOpenId] = useState(initialId ?? null);
  const [creating, setCreating] = useState(false);
  const openRef = useRef(openId);
  openRef.current = openId;

  const load = useCallback(async () => {
    try {
      const list = await api.chats();
      setConvs(sortConversations(list));
      onUnread?.(list.reduce((n, c) => n + c.unread, 0));
    } catch (e) {
      onToast(e.message);
    }
  }, [onToast, onUnread]);

  useEffect(() => {
    load();
    api.friends().then((d) => setFriends(d.friends)).catch(() => {});
  }, [load]);

  useEffect(
    () =>
      onChatEvent((ev) => {
        if (ev.type === "resync" || ev.type === "conversation_updated") return load();
        if (ev.type === "message") {
          setConvs((cs) => {
            if (!cs) return cs;
            const r = applyMessage(cs, ev, meId, openRef.current);
            if (r.missing) load();
            return r.convs;
          });
        }
      }),
    [load, meId],
  );

  // Báo số chưa đọc lên App mỗi khi danh sách đổi
  useEffect(() => {
    if (convs) onUnread?.(convs.reduce((n, c) => n + c.unread, 0));
  }, [convs, onUnread]);

  const refresh = (opts) => {
    load();
    if (opts?.library) onLibraryChanged?.();
  };

  const chatView = openId != null && (
    <ChatView key={openId} convId={openId} meId={meId} places={places} friends={friends} onToast={onToast} hideBack={split}
      onBack={() => { setOpenId(null); load(); }} onListChanged={(o) => refresh(o)} />
  );
  const newChat = creating && (
    <NewChat friends={friends} onToast={onToast} onBack={() => setCreating(false)} onOpen={(id) => { setCreating(false); setOpenId(id); load(); }} />
  );

  if (!split && openId != null) return chatView;
  if (!split && creating) return newChat;

  const newButton = (
    <button onClick={() => { setOpenId(null); setCreating(true); }} className={`${primary} flex items-center gap-1.5 py-2.5 pl-3 pr-4 text-sm`}>
      <Plus className="size-4" strokeWidth={3} /> Mới
    </button>
  );

  const body = (
    <div className="space-y-3">
      {!split && newButton}
      {!convs ? (
        <div className="grid place-items-center py-8"><Loader2 className="size-5 animate-spin text-brand-500" /></div>
      ) : convs.length === 0 ? (
        <div className="py-8 text-center">
          <CatArt pose="chat" />
          <p className="mt-2 font-bold">Chưa có cuộc trò chuyện</p>
        </div>
      ) : (
        <ul className="space-y-2">
          {convs.map((c) => (
            <li key={c.id}>
              <button onClick={() => { setOpenId(c.id); setConvs((x) => markConversationRead(x, c.id)); }}
                aria-current={split && c.id === openId ? "true" : undefined}
                className={`card flex w-full items-center gap-3 p-3 text-left transition hover:bg-line ${split && c.id === openId ? "ring-2 ring-ink" : ""}`}>
                {c.kind === "group" ? (
                  <div className="grid size-11 shrink-0 place-items-center rounded-full bg-canvas"><Users className="size-5" /></div>
                ) : (
                  <Avatar name={c.name} className="size-11" />
                )}
                <div className="min-w-0 flex-1">
                  <p className="flex items-center gap-2 truncate font-bold">{c.name}{c.kind === "group" && <span className="text-xs font-semibold text-muted">{c.members.length}</span>}</p>
                  <p className={`truncate text-sm ${c.unread ? "font-semibold text-stone-800 dark:text-stone-100" : "text-stone-500"}`}>
                    {c.kind === "group" && c.last_message?.sender && c.last_message.sender.id !== meId && c.last_message.kind !== "system" ? `${senderName(c.last_message.sender)}: ` : ""}
                    {previewText(c.last_message, meId)}
                  </p>
                </div>
                {c.unread > 0 && <span className="grid min-w-5 place-items-center rounded-full bg-brand-500 px-1.5 text-xs font-bold leading-5 text-white">{c.unread}</span>}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );

  if (split)
    return (
      <div className="flex h-full min-h-0">
        <aside className="flex w-80 shrink-0 flex-col border-r border-line px-4 pt-6">
          <div className="flex items-center justify-between gap-3">
            <h2 className="text-3xl font-black tracking-tight">Chat</h2>
            {newButton}
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain pb-8 pt-4">{body}</div>
        </aside>
        <div className="flex min-h-0 min-w-0 flex-1 flex-col px-6">
          {chatView || newChat || (
            <div className="grid flex-1 place-items-center text-center">
              <CatArt pose="chat" className="mx-auto h-40 w-auto" />
            </div>
          )}
        </div>
      </div>
    );

  return (
    <Page title="Trò chuyện" onBack={onClose}>
      {body}
    </Page>
  );
}

/* ---------- Trang tham gia nhóm qua link mời: /g/<mã> ---------- */
export function JoinPage({ code, user, onLogin, onJoined, onHome }) {
  const [info, setInfo] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.joinInfo(code).then(setInfo).catch((e) => setError(e.status === 404 ? "Link mời này không còn dùng được." : e.message));
  }, [code]);

  const join = async () => {
    if (!user) return onLogin();
    setBusy(true);
    try {
      onJoined((await api.joinChat(code)).id);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto min-h-screen max-w-md px-5 py-16 text-center">
      {error ? (
        <>
          <p className="text-lg font-extrabold">Không vào được nhóm</p>
          <p className="mt-1 text-sm text-stone-500">{error}</p>
        </>
      ) : !info ? (
        <Loader2 className="mx-auto size-6 animate-spin text-brand-500" />
      ) : (
        <>
          <div className="mx-auto grid size-16 place-items-center rounded-full bg-orange-100 text-brand-600"><Users className="size-8" /></div>
          <p className="mt-4 text-sm text-stone-500">Bạn được mời tham gia nhóm</p>
          <h1 className="mt-1 text-2xl font-extrabold">{info.name}</h1>
          <p className="mt-1 text-sm text-stone-500">{info.members} thành viên</p>
          <button onClick={join} disabled={busy || info.full}
            className="mt-6 w-full rounded-full bg-ink py-3 font-bold text-canvas hover:opacity-85 disabled:opacity-50">
            {info.full ? "Nhóm đã đủ thành viên" : user ? "Tham gia nhóm" : "Đăng nhập để tham gia"}
          </button>
          <p className="mt-3 text-xs text-stone-400">Vào nhóm không tự thành bạn bè và không ai xem được thư viện của bạn.</p>
        </>
      )}
      <button onClick={onHome} className="mt-6 text-sm font-semibold text-brand-600">Về MealMeal</button>
    </div>
  );
}
