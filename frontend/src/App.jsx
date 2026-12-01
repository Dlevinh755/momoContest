import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowUpRight, ChevronDown, Clipboard, Loader2, LogOut, MapPin, Search, Sparkles, Trash2, X } from "lucide-react";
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

// Mỗi loại quán có biểu tượng và màu riêng: nhìn lướt là phân biệt được, và ảnh mặc định không còn "ngẫu nhiên"
const CATEGORY = {
  "cafe": { emoji: "☕", label: "Cafe", tint: "from-amber-200 to-orange-400", bar: "bg-amber-400", chip: "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300" },
  "trà sữa": { emoji: "🧋", label: "Trà sữa", tint: "from-orange-100 to-amber-300", bar: "bg-orange-300", chip: "bg-orange-100 text-orange-800 dark:bg-orange-500/15 dark:text-orange-300" },
  "quán ăn": { emoji: "🍜", label: "Quán ăn", tint: "from-orange-300 to-rose-400", bar: "bg-brand-500", chip: "bg-brand-100 text-brand-700 dark:bg-brand-500/15 dark:text-brand-400" },
  "nhà hàng": { emoji: "🍽️", label: "Nhà hàng", tint: "from-rose-300 to-pink-500", bar: "bg-rose-500", chip: "bg-rose-100 text-rose-800 dark:bg-rose-500/15 dark:text-rose-300" },
  "ăn vặt": { emoji: "🍡", label: "Ăn vặt", tint: "from-pink-200 to-fuchsia-400", bar: "bg-pink-400", chip: "bg-pink-100 text-pink-800 dark:bg-pink-500/15 dark:text-pink-300" },
  "lẩu nướng": { emoji: "🔥", label: "Lẩu nướng", tint: "from-red-300 to-orange-600", bar: "bg-red-500", chip: "bg-red-100 text-red-800 dark:bg-red-500/15 dark:text-red-300" },
  "bar": { emoji: "🍸", label: "Bar", tint: "from-violet-300 to-indigo-500", bar: "bg-violet-500", chip: "bg-violet-100 text-violet-800 dark:bg-violet-500/15 dark:text-violet-300" },
  "tiệm bánh": { emoji: "🥐", label: "Tiệm bánh", tint: "from-yellow-200 to-amber-400", bar: "bg-yellow-400", chip: "bg-yellow-100 text-yellow-800 dark:bg-yellow-500/15 dark:text-yellow-300" },
};

const catOf = (p) => CATEGORY[(p?.category || "").trim().toLowerCase()] || null;

// Giá viết gọn: "55k–67k", "từ 35k". Không có số thì dùng chữ nếu đủ ngắn.
function formatPrice(p) {
  const k = (v) => (v >= 1_000_000 ? `${+(v / 1_000_000).toFixed(1)}tr` : `${Math.round(v / 1000)}k`);
  if (p.price_min && p.price_max && p.price_min !== p.price_max) return `${k(p.price_min)}–${k(p.price_max)}`;
  if (p.price_min && !p.price_max) return `từ ${k(p.price_min)}`;
  if (p.price_max && !p.price_min) return `dưới ${k(p.price_max)}`;
  if (p.price_min) return k(p.price_min);
  const t = (p.price_range || "").trim();
  return t && t.length <= 14 ? t : null;
}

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

/* ---------- Hỏi momo ---------- */
const EXAMPLES = ["cafe sân vườn giá rẻ", "quán ăn quận 1 dưới 50k", "món Nhật có máy lạnh"];

function AskForm({ onAsk, busy, chips }) {
  const [q, setQ] = useState("");
  const send = (text) => {
    const t = text.trim();
    if (t.length >= 2 && !busy) onAsk(t).then((ok) => ok && setQ(""));
  };
  return (
    <div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          send(q);
        }}
        className="flex items-center gap-2 rounded-2xl border border-stone-200/70 bg-white/60 px-4 py-1.5 transition focus-within:border-brand-400 focus-within:bg-white dark:border-stone-800 dark:bg-stone-900/50"
      >
        <Sparkles className="size-4 shrink-0 text-brand-500" />
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Hỏi momo: quán nào…"
          className="min-w-0 flex-1 bg-transparent py-2 text-sm outline-none placeholder:text-stone-400"
        />
        <button disabled={q.trim().length < 2 || busy} title="Tìm" className="p-1.5 text-stone-400 hover:text-brand-600 disabled:opacity-30">
          {busy ? <Loader2 className="size-4 animate-spin" /> : <Search className="size-4" />}
        </button>
      </form>
      {chips && (
        <div className="mt-2.5 flex flex-wrap gap-1.5">
          {EXAMPLES.map((e) => (
            <button key={e} type="button" onClick={() => send(e)} disabled={busy}
              className="rounded-full border border-brand-200/70 bg-brand-50/70 px-3 py-1 text-xs font-medium text-brand-700 transition hover:border-brand-400 hover:bg-brand-100 dark:border-brand-500/20 dark:bg-brand-500/10 dark:text-brand-400">
              {e}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function Answer({ convo, onClose, onExample, renderPlace }) {
  return (
    <section className="space-y-3">
      <div className="flex justify-end">
        <div className="max-w-[85%] rounded-2xl rounded-br-md bg-brand-500 px-4 py-2 text-sm text-white">{convo.q}</div>
      </div>
      {convo.loading ? (
        <div className="flex items-center gap-2 px-1 text-sm text-stone-500">
          <Loader2 className="size-4 animate-spin text-brand-500" /> Đang tìm trong các quán bạn đã lưu…
        </div>
      ) : (
        <>
          <div className="flex items-start justify-between gap-3 px-1">
            <p className="text-sm text-stone-600 dark:text-stone-300">
              {convo.error
                ? convo.error
                : convo.results.length === 0
                  ? "Chưa có quán nào trong danh sách khớp yêu cầu này."
                  : convo.relaxed.length && convo.results.every((r) => r.relaxed.length)
                    ? `Không có quán khớp hết, đây là ${convo.results.length} quán gần giống nhất:`
                    : `Mình tìm được ${convo.results.length} quán:`}
            </p>
            <button onClick={onClose} title="Đóng" className="shrink-0 rounded-lg p-1 text-stone-400 hover:text-stone-900 dark:hover:text-white">
              <X className="size-4" />
            </button>
          </div>
          {convo.results.length === 0 && !convo.error && (
            <div className="flex flex-wrap gap-1.5 px-1">
              {EXAMPLES.map((e) => (
                <button key={e} onClick={() => onExample(e)}
                  className="rounded-full border border-stone-200 px-3 py-1 text-xs text-stone-500 hover:border-brand-400 hover:text-brand-600 dark:border-stone-700">
                  {e}
                </button>
              ))}
            </div>
          )}
          {convo.results.map(renderPlace)}
        </>
      )}
    </section>
  );
}

/* ---------- Ảnh nhỏ ---------- */
function Thumb({ src, seed, cat, className }) {
  const [broken, setBroken] = useState(false);
  const [emoji, grad] = cat ? [cat.emoji, cat.tint] : FALLBACKS[hash(seed) % FALLBACKS.length];
  if (src && !broken)
    return (
      <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(true)}
        className={cx("object-cover", className)} />
    );
  return <div className={cx("grid place-items-center bg-gradient-to-br text-3xl", grad, className)}>{emoji}</div>;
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
function PlaceCard({ entry, onRemove, reason, approx }) {
  const { place: p, item, job } = entry;
  const [open, setOpen] = useState(false);
  const r = job.result || {};
  const where = p.resolved_address || [p.address, p.district, p.city].filter(Boolean).join(", ");
  const cat = catOf(p);
  const price = formatPrice(p);
  const hasDetails = p.review || p.opening_hours || r.title;
  const track = (type, data) => api.track(type, job.id, { name: p.name, place_id: p.place_id, ...data });

  const toggle = () => {
    if (!open) track("details_opened");
    setOpen((v) => !v);
  };

  return (
    <article className="card relative overflow-hidden transition hover:shadow-md">
      {cat && <span aria-hidden="true" className={cx("absolute inset-y-0 left-0 w-1", cat.bar)} />}
      <div className="flex gap-3 p-3 pl-4">
        <a href={item.url} target="_blank" rel="noreferrer" title="Xem video" onClick={() => track("source_opened")}
          className="shrink-0 overflow-hidden rounded-xl">
          <Thumb src={r.thumbnail} seed={p.name || item.url} cat={cat} className="size-20 sm:size-24" />
        </a>
        <div className="min-w-0 flex-1">
          <div className="flex items-start gap-2">
            <h3 className="min-w-0 flex-1 font-bold leading-snug">{p.name || "Chưa rõ tên quán"}</h3>
            <a href={mapsUrl(p)} target="_blank" rel="noreferrer" title="Mở Google Maps" onClick={() => track("maps_opened")}
              className="-mr-1 -mt-1 rounded-lg p-1.5 text-brand-500 hover:bg-brand-50 dark:hover:bg-brand-500/10">
              <MapPin className="size-5" />
            </a>
          </div>
          {reason && (
            <p className="mt-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-400">
              {approx && <span className="mr-1 rounded bg-amber-100 px-1 text-amber-700 dark:bg-amber-500/15 dark:text-amber-400">gần giống</span>}
              {reason}
            </p>
          )}
          {where && <p className="mt-0.5 line-clamp-2 text-sm text-stone-500 dark:text-stone-400">{where}</p>}
          {(cat || price) && (
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
              {cat && (
                <span className={cx("rounded-full px-2 py-0.5 text-xs font-semibold", cat.chip)}>
                  {cat.emoji} {cat.label}
                </span>
              )}
              {price && (
                <span className="rounded-full bg-stone-900 px-2.5 py-0.5 text-xs font-bold tabular-nums text-white dark:bg-white dark:text-stone-900">
                  {price}
                </span>
              )}
            </div>
          )}
          {p.dishes?.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-1">
              {p.dishes.slice(0, 5).map((d) => (
                <span key={d} className="rounded-full bg-stone-100 px-2 py-0.5 text-xs text-stone-600 dark:bg-stone-800 dark:text-stone-300">
                  {d}
                </span>
              ))}
            </div>
          )}
          {p.vibe_tags?.length > 0 && (
            <p className="mt-1.5 line-clamp-1 text-xs text-stone-400">{p.vibe_tags.slice(0, 4).map((t) => `#${t.replace(/\s+/g, "")}`).join(" ")}</p>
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
  const [convo, setConvo] = useState(null); // {q, loading, results, relaxed, error}
  const [filter, setFilter] = useState(null); // nhãn loại quán đang lọc, null = tất cả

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

  // Đếm theo loại quán để làm thanh lọc
  const cats = useMemo(() => {
    const m = new Map();
    for (const e of places) {
      const c = catOf(e.place);
      if (c) m.set(c.label, { ...c, n: (m.get(c.label)?.n || 0) + 1 });
    }
    return [...m.values()].sort((a, b) => b.n - a.n);
  }, [places]);
  const shown = filter ? places.filter((e) => catOf(e.place)?.label === filter) : places;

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

  const ask = async (q) => {
    setConvo({ q, loading: true, results: [], relaxed: [] });
    try {
      const res = await api.search(q);
      setConvo({ q, loading: false, results: res.results, relaxed: res.relaxed });
      return true;
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setUser(null);
      setConvo({ q, loading: false, results: [], relaxed: [], error: e.message || "Có lỗi khi tìm." });
      return false;
    }
  };

  const entryFor = (r) => {
    const item = items.find((it) => it.job?.id === r.job_id);
    const place = item?.job?.result?.places?.[r.index];
    return item && place ? { key: `s-${r.job_id}-${r.index}`, place, item, job: item.job } : null;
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
        <div className="pb-1 pt-2">
          <h1 className="text-3xl font-extrabold tracking-tight sm:text-4xl">
            Hôm nay <span className="bg-gradient-to-r from-brand-500 to-rose-500 bg-clip-text text-transparent">ăn gì?</span>
          </h1>
          <p className="mt-1 text-sm text-stone-500 dark:text-stone-400">Chào {user.display_name || user.username}, mình đã giữ sẵn các quán bạn lưu.</p>
        </div>
        <UrlForm onSubmit={submit} busy={busy} />
        {items.length > 0 && <AskForm onAsk={ask} busy={convo?.loading} chips={!convo} />}

        {convo && (
          <Answer
            convo={convo}
            onClose={() => setConvo(null)}
            onExample={ask}
            renderPlace={(r) => {
              const e = entryFor(r);
              return e && <PlaceCard key={e.key} entry={e} onRemove={remove} reason={r.reason} approx={r.relaxed.length > 0} />;
            }}
          />
        )}

        {pending.map((it) => <PendingCard key={it.id} item={it} onRemove={remove} />)}

        {!convo && places.length > 0 && (
          <div className="flex items-center gap-2 pt-2">
            <p className="shrink-0 px-1 text-xs font-medium text-stone-400">{shown.length} quán</p>
            {cats.length > 1 && (
              <div className="-mr-4 flex gap-1.5 overflow-x-auto pb-1 pr-4 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
                {[{ label: null, text: "Tất cả" }, ...cats.map((c) => ({ label: c.label, text: `${c.emoji} ${c.label} ${c.n}` }))].map((c) => (
                  <button key={c.text} onClick={() => setFilter(c.label)}
                    className={cx(
                      "shrink-0 rounded-full border px-3 py-1 text-xs font-semibold transition",
                      filter === c.label
                        ? "border-brand-500 bg-brand-500 text-white"
                        : "border-stone-200 bg-white/70 text-stone-600 hover:border-brand-400 dark:border-stone-700 dark:bg-stone-900/60 dark:text-stone-300",
                    )}>
                    {c.text}
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
        {!convo && shown.map((e) => <PlaceCard key={e.key} entry={e} onRemove={remove} />)}

        {items.length === 0 && (
          <div className="py-14 text-center">
            <div className="mx-auto grid size-16 place-items-center rounded-3xl bg-gradient-to-br from-orange-300 to-rose-400 text-3xl shadow-lg shadow-brand-500/20">🍜</div>
            <p className="mt-4 font-bold">Chưa có quán nào</p>
            <p className="mt-1 text-sm text-stone-500 dark:text-stone-400">Dán link video review đồ ăn ở trên, momo sẽ ghi lại quán cho bạn.</p>
          </div>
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
