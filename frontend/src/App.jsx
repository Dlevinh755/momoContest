import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowUpRight, ChevronDown, Clipboard, Loader2, LogOut, MapPin, Trash2, X } from "lucide-react";
import { api, ApiError } from "./api.js";

const ACTIVE = new Set(["queued", "running"]);
const FAILED = new Set(["error", "download_failed"]);

const STAGE_LABEL = {
  metadata: "Đọc link",
  tier1: "Đọc caption",
  download: "Tải video",
  asr: "Nghe lời nói",
  tier2: "Phân tích",
  tier3: "Xem hình ảnh",
};

// Ảnh mặc định khi video không có thumbnail: chọn theo tên quán để ổn định giữa các lần tải
const FALLBACKS = [
  ["🍜", "from-orange-300 to-rose-400"],
  ["🍲", "from-amber-300 to-orange-500"],
  ["🍣", "from-rose-300 to-pink-500"],
  ["🥘", "from-yellow-300 to-amber-500"],
  ["🍛", "from-lime-300 to-emerald-500"],
  ["🥟", "from-sky-300 to-indigo-400"],
  ["🍢", "from-fuchsia-300 to-purple-500"],
  ["🧋", "from-stone-300 to-amber-600"],
];

function cx(...a) {
  return a.filter(Boolean).join(" ");
}

function hash(s) {
  let h = 0;
  for (const c of s || "") h = (h * 31 + c.charCodeAt(0)) | 0;
  return Math.abs(h);
}

function since(iso) {
  return Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
}

function mapsUrl(p) {
  if (p.maps_url) return p.maps_url;
  const q = [p.resolved_name || p.name, p.resolved_address || p.address, p.district, p.city].filter(Boolean).join(", ");
  const id = p.place_id?.startsWith("google:") ? `&query_place_id=${p.place_id.slice(7)}` : "";
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(q)}${id}`;
}

/* ---------- Đăng nhập ---------- */
function LoginForm({ onLogin }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const input =
    "w-full rounded-xl border border-stone-200 bg-white px-4 py-3 outline-none transition focus:border-brand-500 focus:ring-4 focus:ring-brand-500/15 dark:border-stone-700 dark:bg-stone-950";

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onLogin(await api.login(username.trim(), password));
    } catch (err) {
      setError(err.status === 429 ? "Thử quá nhiều lần, đợi 1 phút." : err.status === 401 ? "Sai tên đăng nhập hoặc mật khẩu." : err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="mx-auto mt-20 max-w-xs space-y-3">
      <input className={input} placeholder="Tên đăng nhập" autoFocus autoComplete="username"
        value={username} onChange={(e) => setUsername(e.target.value)} />
      <input className={input} placeholder="Mật khẩu" type="password" autoComplete="current-password"
        value={password} onChange={(e) => setPassword(e.target.value)} />
      {error && <p className="text-sm text-rose-600">{error}</p>}
      <button
        disabled={!username.trim() || !password || busy}
        className="flex w-full items-center justify-center gap-2 rounded-xl bg-brand-500 py-3 font-semibold text-white transition hover:bg-brand-600 disabled:opacity-40"
      >
        {busy && <Loader2 className="size-4 animate-spin" />} Đăng nhập
      </button>
    </form>
  );
}

/* ---------- Ô nhập link ---------- */
function UrlForm({ onSubmit, busy }) {
  const [url, setUrl] = useState("");
  const valid = /^(https?:\/\/)?[\w.-]+\.[a-z]{2,}\/\S+/i.test(url.trim());

  const paste = async () => {
    try {
      setUrl((await navigator.clipboard.readText()).trim());
    } catch {
      /* không có quyền đọc clipboard */
    }
  };

  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (valid && !busy) onSubmit(url.trim()).then((ok) => ok && setUrl(""));
      }}
      className="card flex items-center gap-1 p-1.5 pl-4 transition focus-within:border-brand-400 focus-within:ring-4 focus-within:ring-brand-500/10"
    >
      <input
        value={url}
        onChange={(e) => setUrl(e.target.value)}
        placeholder="Dán link video review quán…"
        className="min-w-0 flex-1 bg-transparent py-2.5 outline-none placeholder:text-stone-400"
      />
      <button
        type="button"
        onClick={url ? () => setUrl("") : paste}
        title={url ? "Xoá" : "Dán"}
        className="rounded-xl p-2.5 text-stone-400 hover:text-stone-700 dark:hover:text-stone-200"
      >
        {url ? <X className="size-5" /> : <Clipboard className="size-5" />}
      </button>
      <button
        disabled={!valid || busy}
        className="grid size-11 place-items-center rounded-xl bg-brand-500 text-white transition hover:bg-brand-600 disabled:opacity-30"
        title="Thêm"
      >
        {busy ? <Loader2 className="size-5 animate-spin" /> : <ArrowUpRight className="size-5" />}
      </button>
    </form>
  );
}

/* ---------- Ảnh nhỏ ---------- */
function Thumb({ src, seed, className }) {
  const [broken, setBroken] = useState(false);
  const [emoji, grad] = FALLBACKS[hash(seed) % FALLBACKS.length];
  if (src && !broken)
    return (
      <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(true)}
        className={cx("object-cover", className)} />
    );
  return <div className={cx("grid place-items-center bg-gradient-to-br text-2xl", grad, className)}>{emoji}</div>;
}

/* ---------- Video đang xử lý / lỗi ---------- */
function PendingCard({ item, onRemove }) {
  const j = item.job;
  const active = ACTIVE.has(j?.status);
  const [, tick] = useState(0);
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => tick((x) => x + 1), 1000);
    return () => clearInterval(t);
  }, [active]);

  return (
    <div className="card relative flex items-center gap-3 overflow-hidden p-3 text-sm">
      {active && <div className="absolute inset-x-0 top-0 h-0.5 shimmer" />}
      <div className="grid size-10 shrink-0 place-items-center rounded-lg bg-stone-100 dark:bg-stone-800">
        {active ? <Loader2 className="size-4 animate-spin text-brand-500" /> : <X className="size-4 text-stone-400" />}
      </div>
      <div className="min-w-0 flex-1">
        <p className={cx("truncate", active ? "text-stone-600 dark:text-stone-300" : "text-stone-500")}>
          {active
            ? `${STAGE_LABEL[j?.stage] || "Đang xử lý"}… ${since(j.created_at).toFixed(0)}s`
            : FAILED.has(j?.status) ? "Không xử lý được video này" : "Không tìm thấy quán trong video"}
        </p>
        <a href={item.url} target="_blank" rel="noreferrer" className="block truncate text-xs text-stone-400 hover:text-brand-600">
          {item.url}
        </a>
      </div>
      {!active && (
        <button onClick={() => onRemove(item)} title="Xoá" className="rounded-lg p-1.5 text-stone-400 hover:text-rose-600">
          <Trash2 className="size-4" />
        </button>
      )}
    </div>
  );
}

/* ---------- Thẻ quán ---------- */
function PlaceCard({ entry, onRemove }) {
  const { place: p, item, job } = entry;
  const [open, setOpen] = useState(false);
  const r = job.result || {};
  const where = p.resolved_address || [p.address, p.district, p.city].filter(Boolean).join(", ");
  const hasDetails = p.review || p.opening_hours || r.title;
  const track = (type, data) => api.track(type, job.id, { name: p.name, place_id: p.place_id, ...data });

  const toggle = () => {
    if (!open) track("details_opened");
    setOpen((v) => !v);
  };

  return (
    <article className="card overflow-hidden">
      <div className="flex gap-3 p-3">
        <a href={item.url} target="_blank" rel="noreferrer" title="Xem video" onClick={() => track("source_opened")}
          className="shrink-0 overflow-hidden rounded-xl">
          <Thumb src={r.thumbnail} seed={p.name || item.url} className="size-20 sm:size-24" />
        </a>
        <div className="min-w-0 flex-1">
          <div className="flex items-start gap-2">
            <h3 className="min-w-0 flex-1 font-bold leading-snug">{p.name || "Chưa rõ tên quán"}</h3>
            <a href={mapsUrl(p)} target="_blank" rel="noreferrer" title="Mở Google Maps" onClick={() => track("maps_opened")}
              className="-mr-1 -mt-1 rounded-lg p-1.5 text-brand-500 hover:bg-brand-50 dark:hover:bg-brand-500/10">
              <MapPin className="size-5" />
            </a>
          </div>
          {where && <p className="mt-0.5 line-clamp-2 text-sm text-stone-500 dark:text-stone-400">{where}</p>}
          {p.price_range && <p className="mt-1 line-clamp-1 text-sm font-medium text-brand-600 dark:text-brand-400">{p.price_range}</p>}
          {p.dishes?.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1">
              {p.dishes.slice(0, 5).map((d) => (
                <span key={d} className="rounded-full bg-stone-100 px-2 py-0.5 text-xs text-stone-600 dark:bg-stone-800 dark:text-stone-300">
                  {d}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>

      {hasDetails && (
        <>
          <button onClick={toggle}
            className="flex w-full items-center justify-center gap-1 border-t border-stone-100 py-2 text-xs font-medium text-stone-500 hover:text-stone-900 dark:border-stone-800 dark:hover:text-white">
            {open ? "Ẩn mô tả" : "Xem mô tả"}
            <ChevronDown className={cx("size-3.5 transition", open && "rotate-180")} />
          </button>
          {open && (
            <div className="space-y-2 border-t border-stone-100 bg-stone-50/60 p-4 text-sm dark:border-stone-800 dark:bg-stone-900/40">
              {p.review && <p className="leading-relaxed text-stone-700 dark:text-stone-300">{p.review}</p>}
              {p.opening_hours && <p className="text-stone-500"><span className="font-medium">Giờ mở cửa:</span> {p.opening_hours}</p>}
              <div className="flex items-center justify-between gap-3 pt-1">
                <a href={item.url} target="_blank" rel="noreferrer" onClick={() => track("source_opened")}
                  className="flex min-w-0 items-center gap-1 text-stone-500 hover:text-brand-600">
                  <span className="truncate">{r.title || "Xem video gốc"}</span>
                  <ArrowUpRight className="size-4 shrink-0" />
                </a>
                <button onClick={() => onRemove(item)} title="Xoá video này (và các quán của nó) khỏi danh sách"
                  className="flex shrink-0 items-center gap-1 text-xs text-stone-400 hover:text-rose-600">
                  <Trash2 className="size-3.5" /> Xoá
                </button>
              </div>
            </div>
          )}
        </>
      )}
    </article>
  );
}

/* ---------- App ---------- */
export default function App() {
  const [user, setUser] = useState(undefined); // undefined = đang kiểm tra phiên, null = chưa đăng nhập
  const [items, setItems] = useState([]);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");

  const handleErr = useCallback((e) => {
    if (e instanceof ApiError && e.status === 401) setUser(null);
    else setToast(e instanceof ApiError && e.status === 429 ? "Gửi quá nhanh, thử lại sau 1 phút." : e.message || "Có lỗi xảy ra");
  }, []);

  useEffect(() => {
    api.me().then(setUser).catch(() => setUser(null));
  }, []);

  const loadLibrary = useCallback(() => api.library(200).then(setItems).catch(handleErr), [handleErr]);

  useEffect(() => {
    if (user) loadLibrary();
    else setItems([]);
  }, [user, loadLibrary]);

  // Còn video đang xử lý thì tải lại danh sách định kỳ
  const anyActive = items.some((it) => ACTIVE.has(it.job?.status));
  useEffect(() => {
    if (!anyActive) return;
    const t = setTimeout(loadLibrary, 2000);
    return () => clearTimeout(t);
  }, [anyActive, items, loadLibrary]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(""), 3500);
    return () => clearTimeout(t);
  }, [toast]);

  // Gom tất cả quán từ mọi video thành một danh sách
  const { pending, places } = useMemo(() => {
    const pending = [];
    const places = [];
    for (const it of items) {
      const ps = it.job?.result?.places || [];
      if (ACTIVE.has(it.job?.status) || ps.length === 0) pending.push(it);
      else ps.forEach((place, i) => places.push({ key: `${it.id}-${i}`, place, item: it, job: it.job }));
    }
    return { pending, places };
  }, [items]);

  const submit = async (url) => {
    setBusy(true);
    try {
      const { cached } = await api.extract(url);
      if (cached) setToast("Video này đã có trong danh sách.");
      await loadLibrary();
      return true;
    } catch (e) {
      handleErr(e);
      return false;
    } finally {
      setBusy(false);
    }
  };

  const remove = async (it) => {
    try {
      await api.remove(it.id);
      setItems((xs) => xs.filter((x) => x.id !== it.id));
    } catch (e) {
      handleErr(e);
    }
  };

  const logout = async () => {
    await api.logout().catch(() => {});
    setUser(null);
  };

  if (user === undefined)
    return (
      <Shell>
        <div className="grid place-items-center py-32">
          <Loader2 className="size-5 animate-spin text-brand-500" />
        </div>
      </Shell>
    );

  if (!user)
    return (
      <Shell>
        <LoginForm onLogin={setUser} />
      </Shell>
    );

  return (
    <Shell
      right={
        <button onClick={logout} title={`Đăng xuất (${user.display_name || user.username})`}
          className="rounded-xl p-2 text-stone-400 hover:text-stone-900 dark:hover:text-white">
          <LogOut className="size-5" />
        </button>
      }
    >
      <div className="space-y-4">
        <UrlForm onSubmit={submit} busy={busy} />

        {pending.map((it) => <PendingCard key={it.id} item={it} onRemove={remove} />)}

        {places.length > 0 && <p className="px-1 pt-2 text-xs font-medium text-stone-400">{places.length} quán</p>}
        {places.map((e) => <PlaceCard key={e.key} entry={e} onRemove={remove} />)}

        {items.length === 0 && (
          <p className="py-16 text-center text-sm text-stone-400">Dán link video review đồ ăn để lưu quán đầu tiên.</p>
        )}
      </div>

      {toast && (
        <div className="fixed inset-x-4 bottom-6 z-50 mx-auto w-fit max-w-md rounded-xl bg-stone-900 px-4 py-2.5 text-sm text-white shadow-xl dark:bg-white dark:text-stone-900">
          {toast}
        </div>
      )}
    </Shell>
  );
}

function Shell({ children, right }) {
  return (
    <div className="mx-auto max-w-2xl px-4 pb-16 sm:px-6">
      <header className="flex items-center justify-between py-5">
        <div className="flex items-center gap-2">
          <div className="grid size-8 place-items-center rounded-lg bg-gradient-to-br from-brand-400 to-rose-500 text-base">🍜</div>
          <span className="text-lg font-extrabold tracking-tight">momo</span>
        </div>
        {right}
      </header>
      {children}
    </div>
  );
}
