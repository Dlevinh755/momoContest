import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Copy, Loader2, MessageCircle, Search, UserMinus, X } from "lucide-react";
import { api, ApiError } from "./api.js";
import { inviteUrl } from "./authLinks.js";
import { FriendLists } from "./Lists.jsx";
import { CatArt, UserAvatar } from "./art.jsx";

const field =
  "w-full rounded-2xl border border-line bg-paper px-4 py-2.5 text-sm outline-none transition placeholder:text-muted/70 focus:border-ink";
const btn = "rounded-full px-3 py-1 text-xs font-bold transition disabled:opacity-40";
const primary = `${btn} bg-brand-500 text-white hover:bg-brand-600`;
const ghost = `${btn} bg-stone-100 text-stone-600 hover:bg-stone-200 dark:bg-stone-800 dark:text-stone-300`;

const REASONS = [
  ["spam", "Spam / quảng cáo"],
  ["quay_roi", "Quấy rối"],
  ["gia_mao", "Giả mạo"],
  ["khac", "Lý do khác"],
];

const label = (u) => u.display_name || u.username;

function Section({ title, count, children }) {
  return (
    <section>
      <h3 className="mb-2 flex items-baseline gap-2 text-sm font-extrabold">
        {title}
        {count != null && <span className="text-xs font-semibold text-stone-400">{count}</span>}
      </h3>
      {children}
    </section>
  );
}

function Person({ user, children }) {
  return (
    <li className="flex items-center gap-3 py-2">
      <UserAvatar name={label(user)} className="size-9" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold">{label(user)}</p>
        <p className="truncate text-xs text-stone-500">@{user.username}</p>
      </div>
      <div className="flex shrink-0 items-center gap-1.5">{children}</div>
    </li>
  );
}

function ReportForm({ user, onDone, onToast }) {
  const [reason, setReason] = useState("quay_roi");
  const [detail, setDetail] = useState("");
  const [busy, setBusy] = useState(false);
  const send = async () => {
    setBusy(true);
    try {
      await api.report(user.id, reason, detail.trim());
      onToast("Đã gửi báo cáo. Cảm ơn bạn.");
      onDone();
    } catch (e) {
      onToast(e.status === 429 ? "Bạn báo cáo quá nhiều lần, thử lại sau." : e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <li className="space-y-2 rounded-xl bg-orange-50/60 p-3 dark:bg-stone-900">
      <p className="text-xs font-semibold">Báo cáo {label(user)}</p>
      <select className={field} value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Lý do">
        {REASONS.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
      </select>
      <textarea className={`${field} resize-none`} rows={2} maxLength={500} placeholder="Mô tả thêm (tuỳ chọn)"
        value={detail} onChange={(e) => setDetail(e.target.value)} />
      <div className="flex justify-end gap-2">
        <button onClick={onDone} className={ghost}>Huỷ</button>
        <button onClick={send} disabled={busy} className={primary}>Gửi báo cáo</button>
      </div>
    </li>
  );
}

export default function FriendsPanel({ onToast, onChanged, onSaved, onOpenChat }) {
  const [data, setData] = useState(null);
  const [blocks, setBlocks] = useState([]);
  const [code, setCode] = useState("");
  const [query, setQuery] = useState("");
  const [found, setFound] = useState(null); // {user, error}
  const [searching, setSearching] = useState(false);
  const [reporting, setReporting] = useState(null);
  const [openingChat, setOpeningChat] = useState(null);
  const [confirm, setConfirm] = useState(null); // {kind: "remove"|"block", user}
  const [viewFriend, setViewFriend] = useState(null); // xem danh sách của một người bạn
  const changed = useRef(onChanged); // App truyền hàm mới mỗi lần render: giữ trong ref để không tải lại liên tục
  changed.current = onChanged;

  const load = useCallback(async () => {
    try {
      const [d, b, i] = await Promise.all([api.friends(), api.blocks(), api.invite()]);
      setData(d);
      setBlocks(b);
      setCode(i.code);
    } catch (e) {
      onToast(e.message);
    }
  }, [onToast]);

  useEffect(() => {
    load();
  }, [load]);

  const act = async (fn, okMsg) => {
    try {
      await fn();
      if (okMsg) onToast(okMsg);
      setConfirm(null);
      await load();
      changed.current?.();
    } catch (e) {
      onToast(e.message);
    }
  };

  const search = async (e) => {
    e.preventDefault();
    const u = query.trim().replace(/^@/, "");
    if (!u) return;
    setSearching(true);
    setFound(null);
    try {
      setFound({ user: await api.findUser(u) });
    } catch (err) {
      setFound({ error: err instanceof ApiError && err.status === 404 ? "Không tìm thấy username này." : err.message });
    } finally {
      setSearching(false);
    }
  };

  const request = (u) =>
    act(async () => {
      const r = await api.sendRequest(u.username);
      setFound({ user: { ...u, relation: r.status === "friends" ? "friends" : "request_sent" } });
    }, "Đã gửi lời mời.");

  const link = code ? inviteUrl(window.location.origin, code) : "";
  const openChat = async (friend) => {
    setOpeningChat(friend.id);
    try {
      const conversation = await api.openDirect(friend.id);
      onOpenChat?.(conversation.id);
    } catch (e) {
      onToast(e.message);
    } finally {
      setOpeningChat(null);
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

  if (!data) return <div className="grid place-items-center py-10"><Loader2 className="size-6 animate-spin text-brand-500" /></div>;

  if (viewFriend) return <FriendLists friend={viewFriend} onBack={() => setViewFriend(null)} onToast={onToast} onSaved={onSaved} />;

  return (
    <div className="space-y-6 pb-4">
      {data.incoming.length > 0 && (
        <Section title="Lời mời kết bạn" count={data.incoming.length}>
          <ul className="divide-y divide-orange-50 dark:divide-stone-800">
            {data.incoming.map((r) => (
              <Person key={r.id} user={r.user}>
                <button onClick={() => act(() => api.acceptRequest(r.id), `Đã kết bạn với ${label(r.user)}.`)} className={primary}>
                  <Check className="inline size-3.5" /> Đồng ý
                </button>
                <button onClick={() => act(() => api.declineRequest(r.id))} className={ghost} aria-label="Từ chối">
                  <X className="size-3.5" />
                </button>
              </Person>
            ))}
          </ul>
        </Section>
      )}

      <Section title="Thêm bạn">
        <form onSubmit={search} className="flex gap-2">
          <input className={field} placeholder="Nhập chính xác username" value={query} autoCapitalize="none"
            onChange={(e) => { setQuery(e.target.value); setFound(null); }} />
          <button disabled={!query.trim() || searching} className={primary} aria-label="Tìm">
            {searching ? <Loader2 className="size-4 animate-spin" /> : <Search className="size-4" />}
          </button>
        </form>
        {found?.error && <p className="mt-2 text-sm text-stone-500">{found.error}</p>}
        {found?.user && (
          <ul className="mt-1">
            <Person user={found.user}>
              {found.user.relation === "none" && <button onClick={() => request(found.user)} className={primary}>Kết bạn</button>}
              {found.user.relation === "request_received" && <button onClick={() => request(found.user)} className={primary}>Đồng ý</button>}
              {found.user.relation === "request_sent" && <span className="text-xs font-semibold text-stone-400">Đã gửi lời mời</span>}
              {found.user.relation === "friends" && <span className="text-xs font-semibold text-emerald-600">Đã là bạn</span>}
            </Person>
          </ul>
        )}
        <div className="card mt-3 p-3">
          <p className="text-sm font-extrabold">Link mời của bạn</p>
          <div className="mt-2 flex items-center gap-2">
            <input readOnly value={link} className={`${field} min-w-0 text-xs`} onFocus={(e) => e.target.select()} aria-label="Link mời" />
            <button onClick={copy} className={primary} aria-label="Sao chép"><Copy className="size-3.5" /></button>
          </div>
          <button onClick={() => act(async () => setCode((await api.regenerateInvite()).code), "Đã đổi link mời; link cũ không còn dùng được.")}
            className="mt-2 text-xs font-semibold text-stone-400 hover:text-brand-600">Đổi link mới</button>
        </div>
      </Section>

      <Section title="Bạn bè" count={data.friends.length}>
        {data.friends.length === 0 ? (
          <div className="py-3 text-center"><CatArt pose="friends" className="mx-auto h-24 w-auto" /><p className="mt-2 font-bold">Chưa có bạn nào</p></div>
        ) : (
          <ul className="divide-y divide-orange-50 dark:divide-stone-800">
            {data.friends.map((f) =>
              reporting === f.id ? (
                <ReportForm key={f.id} user={f} onDone={() => setReporting(null)} onToast={onToast} />
              ) : confirm?.user.id === f.id ? (
                <li key={f.id} className="space-y-2 py-2 text-sm">
                  <p>{confirm.kind === "block" ? `Chặn ${label(f)}? Hai bạn sẽ không còn là bạn và không tìm thấy nhau.` : `Huỷ kết bạn với ${label(f)}?`}</p>
                  <div className="flex justify-end gap-2">
                    <button onClick={() => setConfirm(null)} className={ghost}>Huỷ</button>
                    <button onClick={() => act(() => (confirm.kind === "block" ? api.block(f.id) : api.removeFriend(f.id)))}
                      className={`${btn} bg-rose-600 text-white`}>{confirm.kind === "block" ? "Chặn" : "Huỷ kết bạn"}</button>
                  </div>
                </li>
              ) : (
                <Person key={f.id} user={f}>
                  <button onClick={() => openChat(f)} disabled={openingChat === f.id}
                    className="grid size-11 place-items-center rounded-full text-ink hover:bg-line disabled:opacity-50"
                    aria-label="Nhắn tin" title="Nhắn tin"><MessageCircle className="size-5" /></button>
                  <button onClick={() => setViewFriend(f)} className="text-xs font-bold text-brand-600 hover:underline">Danh sách</button>
                  <button onClick={() => setConfirm({ kind: "remove", user: f })} className="p-1.5 text-stone-400 hover:text-rose-600"
                    title="Huỷ kết bạn" aria-label={`Huỷ kết bạn với ${label(f)}`}><UserMinus className="size-4" /></button>
                  <button onClick={() => setConfirm({ kind: "block", user: f })} className="text-xs font-semibold text-stone-400 hover:text-rose-600">Chặn</button>
                  <button onClick={() => setReporting(f.id)} className="text-xs font-semibold text-stone-400 hover:text-rose-600">Báo cáo</button>
                </Person>
              ),
            )}
          </ul>
        )}
      </Section>

      {data.outgoing.length > 0 && (
        <Section title="Lời mời đã gửi" count={data.outgoing.length}>
          <ul className="divide-y divide-orange-50 dark:divide-stone-800">
            {data.outgoing.map((r) => (
              <Person key={r.id} user={r.user}>
                <button onClick={() => act(() => api.cancelRequest(r.id))} className={ghost}>Thu hồi</button>
              </Person>
            ))}
          </ul>
        </Section>
      )}

      {blocks.length > 0 && (
        <Section title="Đã chặn" count={blocks.length}>
          <ul className="divide-y divide-orange-50 dark:divide-stone-800">
            {blocks.map((b) => (
              <Person key={b.id} user={b}>
                <button onClick={() => act(() => api.unblock(b.id))} className={ghost}>Bỏ chặn</button>
              </Person>
            ))}
          </ul>
        </Section>
      )}
    </div>
  );
}
