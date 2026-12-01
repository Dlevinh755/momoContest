import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowUpRight, Clipboard, Loader2, LogOut, MapPin, Trash2, Utensils, X } from "lucide-react";
import { api, ApiError } from "./api.js";

const ACTIVE = new Set(["queued", "running"]);
const FAILED = new Set(["error", "download_failed"]);

// Nhãn ngắn cho bước đang chạy (chỉ hiện khi đang xử lý)
const STAGE_LABEL = {
  metadata: "Đọc link",
  tier1: "Đọc caption",
  download: "Tải video",
  asr: "Nghe lời nói",
  tier2: "Phân tích",
  tier3: "Xem hình ảnh",
};

function cx(...a) {
  return a.filter(Boolean).join(" ");
}

function since(iso) {
  return Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
}

function fmtAgo(iso) {
  const s = since(iso);
  if (s < 60) return "vừa xong";
  if (s < 3600) return `${Math.floor(s / 60)} phút`;
  if (s < 86400) return `${Math.floor(s / 3600)} giờ`;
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
        placeholder="Dán link video…"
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
        title="Lưu quán"
      >
        {busy ? <Loader2 className="size-5 animate-spin" /> : <ArrowUpRight className="size-5" />}
      </button>
    </form>
  );
}

/* ---------- Đang xử lý ---------- */
function Progress({ job }) {
  const [, tick] = useState(0);
  useEffect(() => {
    const t = setInterval(() => tick((x) => x + 1), 1000);
    return () => clearInterval(t);
  }, []);
  return (
    <div className="card overflow-hidden">
      <div className="h-1 shimmer" />
      <div className="flex items-center gap-3 p-5 text-sm text-stone-500">
        <Loader2 className="size-4 animate-spin text-brand-500" />
        <span>{STAGE_LABEL[job.stage] || "Đang xử lý"}…</span>
        <span className="ml-auto tabular-nums">{since(job.created_at).toFixed(0)}s</span>
      </div>
    </div>
  );
}

/* ---------- Thẻ quán ---------- */
function PlaceCard({ p, onMaps }) {
  const where = p.resolved_address || [p.address, p.district, p.city].filter(Boolean).join(", ");
  const meta = [p.price_range, p.opening_hours].filter(Boolean).join(" · ");

  return (
    <article className="card p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 className="text-lg font-bold leading-tight">{p.name || "Chưa rõ tên quán"}</h3>
          {where && <p className="mt-1 text-sm text-stone-500 dark:text-stone-400">{where}</p>}
        </div>
        <a
          href={mapsUrl(p)}
          target="_blank"
          rel="noreferrer"
          title="Mở Google Maps"
          onClick={() => onMaps?.(p)}
          className="grid size-10 shrink-0 place-items-center rounded-xl bg-brand-50 text-brand-600 transition hover:bg-brand-100 dark:bg-brand-500/10 dark:text-brand-400"
        >
          <MapPin className="size-5" />
        </a>
      </div>
      {(p.dishes?.length > 0 || meta) && (
        <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs">
          {p.dishes?.slice(0, 4).map((d) => (
            <span key={d} className="rounded-full bg-stone-100 px-2.5 py-1 text-stone-600 dark:bg-stone-800 dark:text-stone-300">
              {d}
            </span>
          ))}
          {meta && <span className="max-w-full truncate px-1 text-stone-400" title={meta}>{meta}</span>}
        </div>
      )}
    </article>
  );
}

/* ---------- Kết quả ---------- */
function Result({ job }) {
  const r = job.result;
  const track = (type, data) => api.track(type, job.id, data);
  const places = r?.places || [];

  return (
    <section className="space-y-3">
      <div className="flex items-center justify-between gap-3 px-1">
        <p className="min-w-0 truncate text-sm text-stone-500">{r?.title}</p>
        <a
          href={job.url}
          target="_blank"
          rel="noreferrer"
          onClick={() => track("source_opened")}
          title="Mở video gốc"
          className="flex shrink-0 items-center gap-1 text-sm text-stone-400 hover:text-brand-600"
        >
          Video <ArrowUpRight className="size-4" />
        </a>
      </div>

      {FAILED.has(job.status) && places.length === 0 ? (
        <div className="card p-6 text-center text-sm text-rose-600">
          {job.status === "download_failed" ? "Không tải được video này." : "Xử lý thất bại, thử lại sau."}
        </div>
      ) : places.length > 0 ? (
        places.map((p, i) => (
          <PlaceCard key={i} p={p} onMaps={(pl) => track("maps_opened", { name: pl.name, place_id: pl.place_id, dishes: pl.dishes })} />
        ))
      ) : (
        <div className="card p-6 text-center text-sm text-stone-500">Không tìm thấy quán trong video này.</div>
      )}
    </section>
  );
}

/* ---------- Thư viện ---------- */
function Library({ items, selectedId, onSelect, onRemove }) {
  if (!items.length) return <p className="px-2 py-6 text-center text-sm text-stone-400">Chưa lưu video nào.</p>;
  return (
    <ul className="space-y-1">
      {items.map((it) => {
        const j = it.job;
        const name = j?.result?.places?.[0]?.name || j?.result?.title || it.url;
        const more = (j?.result?.places?.length || 0) - 1;
        return (
          <li key={it.id} className="group relative">
            <button
              onClick={() => j && onSelect(j.id)}
              className={cx(
                "flex w-full items-center gap-3 rounded-xl p-2 pr-9 text-left transition",
                j?.id === selectedId ? "bg-white shadow-sm dark:bg-stone-800" : "hover:bg-white/60 dark:hover:bg-stone-800/50",
              )}
            >
              <div className="grid size-10 shrink-0 place-items-center overflow-hidden rounded-lg bg-stone-200 dark:bg-stone-800">
                {j?.result?.thumbnail ? (
                  <img src={j.result.thumbnail} alt="" referrerPolicy="no-referrer" className="size-full object-cover"
                    onError={(e) => (e.currentTarget.style.display = "none")} />
                ) : ACTIVE.has(j?.status) ? (
                  <Loader2 className="size-4 animate-spin text-brand-500" />
                ) : (
                  <Utensils className="size-4 text-stone-400" />
                )}
              </div>
              <div className="min-w-0 flex-1">
                <p className={cx("truncate text-sm font-medium", FAILED.has(j?.status) && "text-rose-600")}>{name}</p>
                <p className="text-xs text-stone-400">
                  {fmtAgo(it.updated_at)}
                  {more > 0 && ` · +${more} quán`}
                </p>
              </div>
            </button>
            <button
              onClick={() => onRemove(it)}
              title="Xoá"
              className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-stone-400 transition hover:text-rose-600 sm:opacity-0 sm:group-hover:opacity-100"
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
    const t = setTimeout(() => setToast(""), 3500);
    return () => clearTimeout(t);
  }, [toast]);

  const submit = async (url) => {
    setBusy(true);
    try {
      const { job_id } = await api.extract(url);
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
        <button
          onClick={logout}
          title={`Đăng xuất (${user.display_name || user.username})`}
          className="rounded-xl p-2 text-stone-400 hover:text-stone-900 dark:hover:text-white"
        >
          <LogOut className="size-5" />
        </button>
      }
    >
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[minmax(0,1fr)_300px]">
        <main className="min-w-0 space-y-5">
          <UrlForm onSubmit={submit} busy={busy} />
          {selected && (ACTIVE.has(selected.status) ? <Progress job={selected} /> : <Result job={selected} />)}
        </main>

        <aside className="lg:sticky lg:top-6 lg:self-start">
          <div className="max-h-[75vh] overflow-y-auto rounded-2xl bg-stone-100/60 p-1.5 dark:bg-stone-900/50">
            <Library items={items} selectedId={selectedId} onSelect={select} onRemove={remove} />
          </div>
        </aside>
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
    <div className="mx-auto max-w-5xl px-4 pb-16 sm:px-6">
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
