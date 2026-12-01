import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle, ArrowRight, BadgeCheck, Check, ChevronDown, Clipboard, Clock, Coins, ExternalLink,
  Layers, Loader2, Lock, LogOut, MapPin, MessageSquareQuote, Mic, Recycle, ScanText, Search,
  Sparkles, Tag, Trash2, UserRound, Utensils, Video, X,
} from "lucide-react";
import { api, ApiError } from "./api.js";

const ACTIVE = new Set(["queued", "running"]);

const STAGES = [
  { id: "metadata", label: "Đọc link", icon: Search },
  { id: "tier1", label: "Caption", icon: Tag },
  { id: "download", label: "Tải video", icon: Video },
  { id: "asr", label: "Nghe lời nói", icon: Mic },
  { id: "tier2", label: "Phân tích lời", icon: MessageSquareQuote },
  { id: "tier3", label: "Xem hình ảnh", icon: ScanText },
];

const STATUS = {
  queued: { label: "Đang chờ", cls: "bg-stone-100 text-stone-600 dark:bg-stone-800 dark:text-stone-300" },
  running: { label: "Đang xử lý", cls: "bg-brand-100 text-brand-700 dark:bg-brand-500/15 dark:text-brand-400" },
  done: { label: "Xong", cls: "bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-400" },
  partial: { label: "Một phần", cls: "bg-amber-100 text-amber-700 dark:bg-amber-500/15 dark:text-amber-400" },
  download_failed: { label: "Lỗi tải", cls: "bg-rose-100 text-rose-700 dark:bg-rose-500/15 dark:text-rose-400" },
  error: { label: "Lỗi", cls: "bg-rose-100 text-rose-700 dark:bg-rose-500/15 dark:text-rose-400" },
};

const EVIDENCE = {
  caption: { label: "Caption", icon: Tag },
  speech: { label: "Lời nói", icon: Mic },
  onscreen: { label: "Trên màn hình", icon: ScanText },
};

const PLATFORM = { tiktok: "TikTok", youtube: "YouTube", facebook: "Facebook", instagram: "Instagram" };

function cx(...a) {
  return a.filter(Boolean).join(" ");
}

function since(iso) {
  return Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
}

function fmtAgo(iso) {
  const s = since(iso);
  if (s < 60) return "vừa xong";
  if (s < 3600) return `${Math.floor(s / 60)} phút trước`;
  if (s < 86400) return `${Math.floor(s / 3600)} giờ trước`;
  return new Date(iso).toLocaleDateString("vi-VN");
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
      setError(
        err.status === 429 ? "Thử quá nhiều lần, đợi 1 phút." : err.status === 401 ? "Sai tên đăng nhập hoặc mật khẩu." : err.message,
      );
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto mt-12 max-w-sm">
      <div className="mb-8 text-center">
        <h1 className="text-3xl font-extrabold tracking-tight">
          Chào mừng <span className="bg-gradient-to-r from-brand-500 to-rose-500 bg-clip-text text-transparent">trở lại</span>
        </h1>
        <p className="mt-2 text-sm text-stone-500 dark:text-stone-400">Đăng nhập để xem các quán bạn đã lưu.</p>
      </div>
      <form onSubmit={submit} className="card space-y-4 p-6">
        <label className="block">
          <span className="mb-1.5 flex items-center gap-1.5 text-sm font-medium">
            <UserRound className="size-4 text-stone-400" /> Tên đăng nhập
          </span>
          <input className={input} autoFocus autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} />
        </label>
        <label className="block">
          <span className="mb-1.5 flex items-center gap-1.5 text-sm font-medium">
            <Lock className="size-4 text-stone-400" /> Mật khẩu
          </span>
          <input className={input} type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {error && <p className="rounded-xl bg-rose-50 px-3 py-2 text-sm text-rose-700 dark:bg-rose-500/10 dark:text-rose-300">{error}</p>}
        <button
          disabled={!username.trim() || !password || busy}
          className="flex w-full items-center justify-center gap-2 rounded-xl bg-brand-500 py-3 font-semibold text-white shadow-lg shadow-brand-500/25 transition hover:bg-brand-600 disabled:opacity-40 disabled:shadow-none"
        >
          {busy && <Loader2 className="size-4 animate-spin" />} Đăng nhập
        </button>
      </form>
      <p className="mt-4 text-center text-xs text-stone-400">Chưa có tài khoản? Liên hệ quản trị viên để được cấp.</p>
    </div>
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
      className="card flex items-center gap-2 p-2 pl-4 transition focus-within:border-brand-400 focus-within:ring-4 focus-within:ring-brand-500/10"
    >
      <Video className="size-5 shrink-0 text-stone-400" />
      <input
        value={url}
        onChange={(e) => setUrl(e.target.value)}
        placeholder="Dán link TikTok, YouTube hoặc Facebook…"
        className="min-w-0 flex-1 bg-transparent py-3 text-base outline-none placeholder:text-stone-400"
      />
      {!url && (
        <button type="button" onClick={paste} title="Dán"
          className="hidden rounded-xl p-2.5 text-stone-400 hover:bg-stone-100 hover:text-stone-700 sm:block dark:hover:bg-stone-800">
          <Clipboard className="size-5" />
        </button>
      )}
      {url && (
        <button type="button" onClick={() => setUrl("")} title="Xoá"
          className="rounded-xl p-2.5 text-stone-400 hover:bg-stone-100 hover:text-stone-700 dark:hover:bg-stone-800">
          <X className="size-5" />
        </button>
      )}
      <button
        disabled={!valid || busy}
        className="flex items-center gap-2 rounded-2xl bg-brand-500 px-5 py-3 font-semibold text-white shadow-lg shadow-brand-500/25 transition hover:bg-brand-600 disabled:cursor-not-allowed disabled:opacity-40 disabled:shadow-none"
      >
        {busy ? <Loader2 className="size-5 animate-spin" /> : <Sparkles className="size-5" />}
        <span className="hidden sm:inline">Trích xuất</span>
      </button>
    </form>
  );
}

/* ---------- Tiến trình ---------- */
function Progress({ job }) {
  const [, tick] = useState(0);
  useEffect(() => {
    const t = setInterval(() => tick((x) => x + 1), 500);
    return () => clearInterval(t);
  }, []);
  const idx = STAGES.findIndex((s) => s.id === job.stage);

  return (
    <div className="card overflow-hidden">
      <div className="h-1 shimmer" />
      <div className="p-6">
        <div className="flex items-center justify-between gap-4">
          <div className="min-w-0">
            <p className="font-semibold">Đang trích xuất…</p>
            <p className="truncate text-sm text-stone-500" title={job.url}>{job.url}</p>
          </div>
          <div className="flex items-center gap-1.5 rounded-full bg-stone-100 px-3 py-1 text-sm font-semibold tabular-nums dark:bg-stone-800">
            <Clock className="size-4 text-brand-500" />
            {since(job.created_at).toFixed(0)}s
          </div>
        </div>
        <ol className="mt-6 grid grid-cols-3 gap-y-4 sm:grid-cols-6">
          {STAGES.map((s, i) => {
            const done = i < idx;
            const now = i === idx;
            const Icon = s.icon;
            return (
              <li key={s.id} className="flex flex-col items-center gap-2 text-center">
                <div
                  className={cx(
                    "grid size-10 place-items-center rounded-2xl transition",
                    done && "bg-emerald-500 text-white",
                    now && "bg-brand-500 text-white shadow-lg shadow-brand-500/30",
                    !done && !now && "bg-stone-100 text-stone-400 dark:bg-stone-800",
                  )}
                >
                  {done ? <Check className="size-5" /> : now ? <Loader2 className="size-5 animate-spin" /> : <Icon className="size-5" />}
                </div>
                <span className={cx("text-xs font-medium", now ? "text-stone-900 dark:text-white" : "text-stone-400")}>
                  {s.label}
                </span>
              </li>
            );
          })}
        </ol>
        <p className="mt-5 text-center text-xs text-stone-400">
          Pipeline dừng ngay khi đủ thông tin. Video cần xem hình có thể mất 1–2 phút.
        </p>
      </div>
    </div>
  );
}

/* ---------- Thẻ quán ---------- */
function PlaceCard({ p, onMaps }) {
  const conf = Math.round((p.confidence || 0) * 100);
  const confCls = conf >= 80 ? "bg-emerald-500" : conf >= 50 ? "bg-amber-500" : "bg-rose-500";
  const where = p.resolved_address || [p.address, p.district, p.city].filter(Boolean).join(", ");
  const verified = p.place_id && (p.match ?? 0) >= 0.75;

  return (
    <article className="card group p-5 transition hover:-translate-y-0.5 hover:shadow-lg">
      <div className="flex items-start justify-between gap-3">
        <div className="flex min-w-0 items-start gap-3">
          <div className="grid size-11 shrink-0 place-items-center rounded-2xl bg-gradient-to-br from-brand-400 to-rose-500 text-white shadow-md shadow-brand-500/20">
            <Utensils className="size-5" />
          </div>
          <div className="min-w-0">
            <h3 className="text-lg font-bold leading-tight">{p.name || "Chưa rõ tên quán"}</h3>
            {p.place_id && (
              <span
                title={`Độ khớp ${Math.round((p.match ?? 0) * 100)}% với "${p.resolved_name}"`}
                className={cx(
                  "mt-1 inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold",
                  verified
                    ? "bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-400"
                    : "bg-amber-100 text-amber-700 dark:bg-amber-500/15 dark:text-amber-400",
                )}
              >
                {verified ? <BadgeCheck className="size-3.5" /> : <AlertTriangle className="size-3.5" />}
                {verified ? "Đã khớp Google Maps" : `Có thể là: ${p.resolved_name}`}
              </span>
            )}
            {where && (
              <p className="mt-1 flex items-start gap-1 text-sm text-stone-500 dark:text-stone-400">
                <MapPin className="mt-0.5 size-4 shrink-0" />
                <span>{where}</span>
              </p>
            )}
          </div>
        </div>
        <a href={mapsUrl(p)} target="_blank" rel="noreferrer" title="Mở Google Maps" onClick={() => onMaps?.(p)}
          className="flex shrink-0 items-center gap-1 rounded-xl border border-stone-200 px-3 py-1.5 text-sm font-medium hover:border-brand-400 hover:text-brand-600 dark:border-stone-700">
          Maps <ExternalLink className="size-3.5" />
        </a>
      </div>

      {p.dishes?.length > 0 && (
        <div className="mt-4 flex flex-wrap gap-1.5">
          {p.dishes.map((d) => (
            <span key={d} className="rounded-full bg-brand-50 px-2.5 py-1 text-xs font-medium text-brand-700 dark:bg-brand-500/10 dark:text-brand-400">
              {d}
            </span>
          ))}
        </div>
      )}

      {(p.price_range || p.opening_hours) && (
        <dl className="mt-4 grid gap-2 text-sm sm:grid-cols-2">
          {p.price_range && (
            <div className="rounded-xl bg-stone-50 px-3 py-2 dark:bg-stone-800/60">
              <dt className="text-xs text-stone-400">Giá</dt>
              <dd className="font-medium">{p.price_range}</dd>
            </div>
          )}
          {p.opening_hours && (
            <div className="rounded-xl bg-stone-50 px-3 py-2 dark:bg-stone-800/60">
              <dt className="text-xs text-stone-400">Giờ mở cửa</dt>
              <dd className="font-medium">{p.opening_hours}</dd>
            </div>
          )}
        </dl>
      )}

      {p.review && (
        <blockquote className="mt-4 border-l-2 border-brand-400 pl-3 text-sm italic text-stone-600 dark:text-stone-300">
          {p.review}
        </blockquote>
      )}

      <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-stone-100 pt-4 dark:border-stone-800">
        <div className="flex flex-wrap gap-1.5">
          {p.evidence?.map((e) => {
            const ev = EVIDENCE[e];
            if (!ev) return null;
            const Icon = ev.icon;
            return (
              <span key={e} className="flex items-center gap-1 rounded-lg bg-stone-100 px-2 py-1 text-xs text-stone-600 dark:bg-stone-800 dark:text-stone-300">
                <Icon className="size-3.5" /> {ev.label}
              </span>
            );
          })}
          {p.timestamps?.length > 0 && (
            <span className="flex items-center gap-1 rounded-lg bg-stone-100 px-2 py-1 text-xs text-stone-600 dark:bg-stone-800 dark:text-stone-300">
              <Clock className="size-3.5" /> {p.timestamps.join(", ")}
            </span>
          )}
        </div>
        <div className="flex items-center gap-2 text-xs text-stone-500">
          Độ tin cậy
          <div className="h-1.5 w-20 overflow-hidden rounded-full bg-stone-200 dark:bg-stone-700">
            <div className={cx("h-full rounded-full", confCls)} style={{ width: `${conf}%` }} />
          </div>
          <span className="font-semibold tabular-nums text-stone-700 dark:text-stone-200">{conf}%</span>
        </div>
      </div>
    </article>
  );
}

/* ---------- Kết quả ---------- */
function Stat({ icon: Icon, label, value }) {
  return (
    <div className="flex items-center gap-2 rounded-2xl bg-stone-100/80 px-3 py-2 dark:bg-stone-800/60">
      <Icon className="size-4 text-brand-500" />
      <span className="text-xs text-stone-500">{label}</span>
      <span className="text-sm font-semibold tabular-nums">{value}</span>
    </div>
  );
}

function Result({ job }) {
  const track = (type, data) => api.track(type, job.id, data);
  const r = job.result;
  const [showTx, setShowTx] = useState(false);
  const st = STATUS[job.status] || STATUS.error;

  return (
    <section className="space-y-4">
      <div className="card flex flex-col gap-4 p-5 sm:flex-row sm:items-center">
        {r?.thumbnail && (
          <img src={r.thumbnail} alt="" referrerPolicy="no-referrer"
            onError={(e) => (e.currentTarget.style.display = "none")}
            className="h-24 w-full rounded-2xl object-cover sm:w-40" />
        )}
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className={cx("rounded-full px-2.5 py-0.5 text-xs font-semibold", st.cls)}>{st.label}</span>
            {r?.platform && <span className="text-xs font-medium text-stone-400">{PLATFORM[r.platform] || r.platform}</span>}
            {r?.reused_from && (
              <span className="flex items-center gap-1 rounded-full bg-sky-100 px-2.5 py-0.5 text-xs font-semibold text-sky-700 dark:bg-sky-500/15 dark:text-sky-400">
                <Recycle className="size-3.5" /> Dùng lại kết quả cũ
              </span>
            )}
          </div>
          <a href={job.url} target="_blank" rel="noreferrer" onClick={() => track("source_opened")} className="mt-1.5 line-clamp-2 break-all font-semibold hover:text-brand-600">
            {r?.title || job.url}
          </a>
          {r && (
            <div className="mt-3 flex flex-wrap gap-2">
              <Stat icon={Layers} label="Dừng ở tầng" value={r.stopped_at_tier || "—"} />
              <Stat icon={Clock} label="Thời gian" value={r.duration_s != null ? `${r.duration_s}s` : "—"} />
              <Stat icon={Coins} label="Chi phí" value={`$${(r.cost_usd || 0).toFixed(5)}`} />
            </div>
          )}
        </div>
      </div>

      {job.error && (
        <div className="flex gap-3 rounded-2xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300">
          <AlertTriangle className="size-5 shrink-0" />
          <p className="break-words">{job.error}</p>
        </div>
      )}
      {r?.needs_review && !job.error && (
        <div className="flex gap-3 rounded-2xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-800 dark:border-amber-500/30 dark:bg-amber-500/10 dark:text-amber-300">
          <AlertTriangle className="size-5 shrink-0" />
          <p>Kết quả chưa chắc chắn, nên kiểm tra lại thông tin quán.</p>
        </div>
      )}

      {r?.places?.length > 0 ? (
        <div className="grid gap-4">{r.places.map((p, i) => (
            <PlaceCard key={i} p={p} onMaps={(pl) => track("maps_opened", { name: pl.name, place_id: pl.place_id, dishes: pl.dishes })} />
          ))}</div>
      ) : (
        r && (
          <div className="card p-8 text-center text-stone-500">
            <Utensils className="mx-auto mb-2 size-8 text-stone-300" />
            Không tìm thấy quán nào trong video này.
          </div>
        )
      )}

      {r?.transcript && (
        <div className="card">
          <button onClick={() => { if (!showTx) track("transcript_opened"); setShowTx((v) => !v); }} className="flex w-full items-center justify-between p-4 text-sm font-semibold">
            <span className="flex items-center gap-2"><Mic className="size-4 text-brand-500" /> Lời nói trong video</span>
            <ChevronDown className={cx("size-4 transition", showTx && "rotate-180")} />
          </button>
          {showTx && <p className="px-4 pb-4 text-sm leading-relaxed text-stone-600 dark:text-stone-300">{r.transcript}</p>}
        </div>
      )}
    </section>
  );
}

/* ---------- Thư viện ---------- */
function Library({ items, selectedId, onSelect, onRemove }) {
  if (!items.length) return <p className="px-2 py-6 text-center text-sm text-stone-400">Chưa lưu video nào.</p>;
  return (
    <ul className="space-y-1.5">
      {items.map((it) => {
        const j = it.job;
        const st = STATUS[j?.status] || STATUS.error;
        const first = j?.result?.places?.[0]?.name;
        return (
          <li key={it.id} className="group relative">
            <button
              onClick={() => j && onSelect(j.id)}
              className={cx(
                "flex w-full items-center gap-3 rounded-2xl p-2.5 pr-10 text-left transition",
                j?.id === selectedId ? "bg-white shadow-sm dark:bg-stone-800" : "hover:bg-white/60 dark:hover:bg-stone-800/50",
              )}
            >
              <div className="grid size-11 shrink-0 place-items-center overflow-hidden rounded-xl bg-stone-200 dark:bg-stone-800">
                {j?.result?.thumbnail ? (
                  <img src={j.result.thumbnail} alt="" referrerPolicy="no-referrer" className="size-full object-cover"
                    onError={(e) => (e.currentTarget.style.display = "none")} />
                ) : ACTIVE.has(j?.status) ? (
                  <Loader2 className="size-5 animate-spin text-brand-500" />
                ) : (
                  <Video className="size-5 text-stone-400" />
                )}
              </div>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-semibold">{first || j?.result?.title || it.url}</p>
                <div className="mt-0.5 flex items-center gap-2 text-xs text-stone-400">
                  <span className={cx("rounded-full px-1.5 py-px font-semibold", st.cls)}>{st.label}</span>
                  {j?.result?.places?.length > 1 && <span>{j.result.places.length} quán</span>}
                  <span>{fmtAgo(it.updated_at)}</span>
                </div>
              </div>
            </button>
            <button
              onClick={() => onRemove(it)}
              title="Xoá khỏi thư viện"
              className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-stone-400 transition hover:bg-rose-50 hover:text-rose-600 sm:opacity-0 sm:group-hover:opacity-100 dark:hover:bg-rose-500/10"
            >
              <Trash2 className="size-4" />
            </button>
          </li>
        );
      })}
    </ul>
  );
}

/* ---------- App ---------- */
export default function App() {
  const [user, setUser] = useState(undefined); // undefined = đang kiểm tra phiên, null = chưa đăng nhập
  const [items, setItems] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [selected, setSelected] = useState(null);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");
  const pollRef = useRef(null);

  const handleErr = useCallback((e) => {
    if (e instanceof ApiError && e.status === 401) {
      setUser(null);
      setToast("Phiên đăng nhập đã hết, vui lòng đăng nhập lại.");
    } else {
      setToast(e instanceof ApiError && e.status === 429 ? "Gửi quá nhanh, thử lại sau 1 phút." : e.message || "Có lỗi xảy ra");
    }
  }, []);

  useEffect(() => {
    api.me().then(setUser).catch(() => setUser(null));
  }, []);

  const loadLibrary = useCallback(() => api.library().then(setItems).catch(handleErr), [handleErr]);

  useEffect(() => {
    if (user) loadLibrary();
    else {
      setItems([]);
      setSelectedId(null);
    }
  }, [user, loadLibrary]);

  // Theo dõi job đang chọn; poll khi còn đang chạy
  useEffect(() => {
    clearTimeout(pollRef.current);
    if (!selectedId) return setSelected(null);
    let stop = false;
    const tick = async () => {
      try {
        const j = await api.job(selectedId);
        if (stop) return;
        setSelected(j);
        setItems((xs) => xs.map((it) => (it.job?.id === j.id ? { ...it, job: j } : it)));
        if (ACTIVE.has(j.status)) pollRef.current = setTimeout(tick, 1500);
      } catch (e) {
        handleErr(e);
      }
    };
    tick();
    return () => {
      stop = true;
      clearTimeout(pollRef.current);
    };
  }, [selectedId, handleErr]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(""), 4000);
    return () => clearTimeout(t);
  }, [toast]);

  const submit = async (url) => {
    setBusy(true);
    try {
      const { job_id, cached } = await api.extract(url);
      if (cached) setToast("Video này đã được xử lý — dùng lại kết quả, không tốn thêm phí.");
      setSelectedId(job_id);
      await loadLibrary();
      return true;
    } catch (e) {
      handleErr(e);
      return false;
    } finally {
      setBusy(false);
    }
  };

  const select = (jobId) => {
    setSelectedId(jobId);
    api.track("result_viewed", jobId);
  };

  const remove = async (it) => {
    try {
      await api.remove(it.id);
      setItems((xs) => xs.filter((x) => x.id !== it.id));
      if (it.job?.id === selectedId) setSelectedId(null);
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
          <Loader2 className="size-6 animate-spin text-brand-500" />
        </div>
      </Shell>
    );

  if (!user)
    return (
      <Shell>
        <LoginForm onLogin={setUser} />
        {toast && <Toast text={toast} />}
      </Shell>
    );

  const name = user.display_name || user.username;

  return (
    <Shell
      right={
        <div className="flex items-center gap-1">
          <span className="hidden items-center gap-2 px-2 text-sm font-medium sm:flex">
            <span className="grid size-7 place-items-center rounded-full bg-brand-100 text-xs font-bold uppercase text-brand-700 dark:bg-brand-500/15 dark:text-brand-400">
              {name.slice(0, 1)}
            </span>
            {name}
          </span>
          <button
            onClick={logout}
            title="Đăng xuất"
            className="flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm text-stone-500 hover:bg-white/70 hover:text-stone-900 dark:hover:bg-stone-800 dark:hover:text-white"
          >
            <LogOut className="size-4" /> Đăng xuất
          </button>
        </div>
      }
    >
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_320px]">
        <main className="min-w-0 space-y-6">
          <div>
            <h1 className="text-3xl font-extrabold tracking-tight sm:text-4xl">
              Lưu quán ngon <span className="bg-gradient-to-r from-brand-500 to-rose-500 bg-clip-text text-transparent">từ một cái link.</span>
            </h1>
            <p className="mt-2 text-stone-500 dark:text-stone-400">
              Dán link video review đồ ăn, momo tự đọc caption, nghe lời nói và xem hình để lấy tên quán, địa chỉ, món và giá.
            </p>
          </div>
          <UrlForm onSubmit={submit} busy={busy} />
          {selected ? (
            ACTIVE.has(selected.status) ? <Progress job={selected} /> : <Result job={selected} />
          ) : (
            <div className="card grid place-items-center p-12 text-center">
              <div className="grid size-14 place-items-center rounded-3xl bg-brand-50 text-brand-500 dark:bg-brand-500/10">
                <ArrowRight className="size-6 -rotate-45" />
              </div>
              <p className="mt-4 font-semibold">Dán link để bắt đầu</p>
              <p className="mt-1 text-sm text-stone-500">hoặc chọn một video trong thư viện của bạn</p>
            </div>
          )}
        </main>

        <aside className="lg:sticky lg:top-6 lg:self-start">
          <div className="mb-3 flex items-center justify-between px-2">
            <h2 className="text-sm font-bold uppercase tracking-wider text-stone-400">Thư viện của bạn</h2>
            <span className="text-xs text-stone-400">{items.length} video</span>
          </div>
          <div className="max-h-[70vh] overflow-y-auto rounded-3xl bg-stone-100/60 p-2 dark:bg-stone-900/50">
            <Library items={items} selectedId={selectedId} onSelect={select} onRemove={remove} />
          </div>
        </aside>
      </div>

      {toast && <Toast text={toast} />}
    </Shell>
  );
}

function Toast({ text }) {
  return (
    <div className="fixed inset-x-4 bottom-6 z-50 mx-auto w-fit max-w-md rounded-2xl bg-stone-900 px-4 py-3 text-sm text-white shadow-2xl dark:bg-white dark:text-stone-900">
      {text}
    </div>
  );
}

function Shell({ children, right }) {
  return (
    <div className="mx-auto max-w-6xl px-4 pb-16 sm:px-6">
      <header className="flex items-center justify-between py-5">
        <div className="flex items-center gap-2.5">
          <div className="grid size-9 place-items-center rounded-xl bg-gradient-to-br from-brand-400 to-rose-500 text-lg shadow-md shadow-brand-500/30">
            🍜
          </div>
          <span className="text-xl font-extrabold tracking-tight">momo</span>
        </div>
        {right}
      </header>
      {children}
    </div>
  );
}
