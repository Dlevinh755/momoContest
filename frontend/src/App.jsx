import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Loader2, MapPin, Minus, Plus } from "lucide-react";
import { api, ApiError } from "./api.js";
import Bowl from "./Bowl.jsx";

const ACTIVE = new Set(["queued", "running"]);
const FAILED = new Set(["error", "download_failed"]);

const STAGE_LABEL = {
  metadata: "Đang đọc link",
  tier1: "Đang đọc caption",
  download: "Đang tải video",
  asr: "Đang nghe lời nói",
  tier2: "Đang phân tích",
  tier3: "Đang xem hình ảnh",
};

const EXAMPLES = ["cafe sân vườn giá rẻ", "quán ăn quận 1 dưới 50k", "món Nhật có máy lạnh", "ăn vặt vỉa hè"];

function cx(...a) {
  return a.filter(Boolean).join(" ");
}

function since(iso) {
  return Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
}

const reducedMotion = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

function mapsUrl(p) {
  if (p.maps_url) return p.maps_url;
  const q = [p.resolved_name || p.name, p.resolved_address || p.address, p.district, p.city].filter(Boolean).join(", ");
  const id = p.place_id?.startsWith("google:") ? `&query_place_id=${p.place_id.slice(7)}` : "";
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(q)}${id}`;
}

// Giá viết gọn như trên thực đơn: "55k–67k", "từ 35k". Không có số thì dùng chữ nếu đủ ngắn.
function formatPrice(p) {
  const k = (v) => (v >= 1_000_000 ? `${+(v / 1_000_000).toFixed(1)}tr` : `${Math.round(v / 1000)}k`);
  if (p.price_min && p.price_max && p.price_min !== p.price_max) return `${k(p.price_min)}–${k(p.price_max)}`;
  if (p.price_min && !p.price_max) return `từ ${k(p.price_min)}`;
  if (p.price_max && !p.price_min) return `dưới ${k(p.price_max)}`;
  if (p.price_min) return k(p.price_min);
  const t = (p.price_range || "").trim();
  return t && t.length <= 14 ? t : null;
}

const field =
  "w-full border-b-[3px] border-vien bg-transparent py-3 text-lg outline-none transition-colors placeholder:text-muc/40 focus:border-cham";

/* ---------- Đăng nhập ---------- */
function LoginForm({ onLogin }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      onLogin(await api.login(username.trim(), password));
    } catch (err) {
      setError(err.status === 429 ? "Thử quá nhiều lần, đợi 1 phút rồi thử lại." : err.status === 401 ? "Sai tên đăng nhập hoặc mật khẩu." : err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="relative pt-4">
      <Bowl variant={0} bare className="pointer-events-none absolute -right-24 -top-10 size-72 opacity-30 sm:-right-16 sm:size-96" />
      <h1 className="sign relative text-cham" style={{ fontSize: "clamp(3rem, 13vw, 5.5rem)" }}>
        Hôm nay
        <br />
        ăn gì?
      </h1>
      <form onSubmit={submit} className="relative mt-10 max-w-sm space-y-6">
        <label className="block">
          <span className="text-sm font-medium text-muc/70">Tên đăng nhập</span>
          <input className={field} autoFocus autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} />
        </label>
        <label className="block">
          <span className="text-sm font-medium text-muc/70">Mật khẩu</span>
          <input className={field} type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </label>
        {error && <p role="alert" className="font-medium text-ot">{error}</p>}
        <button
          disabled={!username.trim() || !password || busy}
          className="flex items-center gap-2 bg-cham px-7 py-3 text-lg font-semibold text-su transition hover:opacity-90 disabled:opacity-40"
        >
          {busy && <Loader2 className="size-5 animate-spin" />} Đăng nhập
        </button>
        <p className="text-sm text-muc/60">Chưa có tài khoản? Nhờ quản trị viên cấp cho bạn.</p>
      </form>
    </div>
  );
}

/* ---------- Hỏi momo: câu hỏi chính của cả trang ---------- */
function AskForm({ onAsk, busy }) {
  const [q, setQ] = useState("");
  const [i, setI] = useState(0);
  const [focused, setFocused] = useState(false);

  // Gợi ý đổi chậm trong ô trống, như người ta nghĩ xem hôm nay thèm gì
  useEffect(() => {
    if (q || focused || reducedMotion()) return;
    const t = setInterval(() => setI((x) => (x + 1) % EXAMPLES.length), 3200);
    return () => clearInterval(t);
  }, [q, focused]);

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
        className="flex items-end gap-3"
      >
        <label className="min-w-0 flex-1">
          <span className="sr-only">Bạn muốn ăn gì?</span>
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onFocus={() => setFocused(true)}
            onBlur={() => setFocused(false)}
            placeholder={EXAMPLES[i]}
            className="w-full border-b-[4px] border-cham bg-transparent pb-2 pt-3 text-2xl font-medium outline-none placeholder:text-muc/35 sm:text-3xl"
          />
        </label>
        <button
          disabled={q.trim().length < 2 || busy}
          className="mb-1.5 flex shrink-0 items-center gap-2 bg-cham px-5 py-2.5 text-lg font-semibold text-su transition hover:opacity-90 disabled:opacity-35"
        >
          {busy && <Loader2 className="size-5 animate-spin" />} Tìm quán
        </button>
      </form>
      <p className="mt-3 text-sm text-muc/60">
        Thử hỏi:{" "}
        {EXAMPLES.slice(0, 3).map((e, k) => (
          <span key={e}>
            {k > 0 && ", "}
            <button type="button" onClick={() => send(e)} className="text-cham underline decoration-dotted decoration-2 underline-offset-4 hover:decoration-solid">
              {e}
            </button>
          </span>
        ))}
      </p>
    </div>
  );
}

/* ---------- Lưu quán mới: tờ phiếu viền đứt ---------- */
function UrlForm({ onSubmit, busy, first }) {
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
      className={cx("border-2 border-dashed border-vien p-4 sm:p-5", first && "border-cham")}
    >
      <label className="block">
        <span className="font-semibold">{first ? "Dán link video review quán đầu tiên" : "Lưu quán mới"}</span>
        <span className="mt-0.5 block text-sm text-muc/60">TikTok, YouTube hoặc Facebook</span>
      </label>
      <div className="mt-2 flex items-center gap-2">
        <input
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://…"
          aria-label="Link video"
          className="min-w-0 flex-1 border-b-2 border-vien bg-transparent py-2 outline-none placeholder:text-muc/35 focus:border-cham"
        />
        {!url && (
          <button type="button" onClick={paste} className="shrink-0 px-2 py-2 text-sm font-medium text-cham underline decoration-dotted underline-offset-4">
            Dán
          </button>
        )}
        <button
          disabled={!valid || busy}
          className="flex shrink-0 items-center gap-2 bg-ot px-5 py-2 font-semibold text-su transition hover:opacity-90 disabled:opacity-35"
        >
          {busy && <Loader2 className="size-4 animate-spin" />} Lưu
        </button>
      </div>
    </form>
  );
}

/* ---------- Ảnh tròn như đáy chén ---------- */
function Plate({ src, seed, className = "size-[4.5rem] sm:size-20" }) {
  const [broken, setBroken] = useState(false);
  if (src && !broken)
    return (
      <img
        src={src}
        alt=""
        loading="lazy"
        referrerPolicy="no-referrer"
        onError={() => setBroken(true)}
        className={cx("rounded-full object-cover ring-[3px] ring-cham ring-offset-[3px] ring-offset-su", className)}
      />
    );
  return <Bowl seed={seed} className={className} />;
}

/* ---------- Video đang xử lý / lỗi ---------- */
function Pending({ item, onRemove }) {
  const j = item.job;
  const active = ACTIVE.has(j?.status);
  const [, tick] = useState(0);
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => tick((x) => x + 1), 1000);
    return () => clearInterval(t);
  }, [active]);

  return (
    <div className="flex items-center gap-4 border-2 border-dashed border-vien p-3">
      <Bowl seed={item.url} spin={active} className="size-12 shrink-0" />
      <div className="min-w-0 flex-1">
        <p className="font-medium">
          {active
            ? `${STAGE_LABEL[j?.stage] || "Đang xử lý"}… ${since(j.created_at).toFixed(0)}s`
            : FAILED.has(j?.status)
              ? "Không xử lý được video này"
              : "Không tìm thấy quán trong video này"}
        </p>
        <a href={item.url} target="_blank" rel="noreferrer" className="block truncate text-sm text-muc/55 hover:text-cham">
          {item.url}
        </a>
      </div>
      {!active && (
        <button onClick={() => onRemove(item)} className="shrink-0 text-sm font-medium text-muc/60 underline decoration-dotted underline-offset-4 hover:text-ot">
          Xoá
        </button>
      )}
    </div>
  );
}

/* ---------- Một quán trên tờ thực đơn ---------- */
function MenuRow({ entry, onRemove, reason, approx }) {
  const { place: p, item, job } = entry;
  const [open, setOpen] = useState(false);
  const r = job.result || {};
  const price = formatPrice(p);
  const where = p.resolved_address || [p.address, p.district, p.city].filter(Boolean).join(", ");
  const hasDetails = p.review || p.opening_hours || r.title;
  const track = (type, data) => api.track(type, job.id, { name: p.name, place_id: p.place_id, ...data });

  const toggle = () => {
    if (!open) track("details_opened");
    setOpen((v) => !v);
  };

  return (
    <article className="rule-dotted py-5">
      <div className="flex gap-4">
        <a href={item.url} target="_blank" rel="noreferrer" title="Xem video gốc" onClick={() => track("source_opened")} className="mt-1 shrink-0 self-start">
          <Plate src={r.thumbnail} seed={p.name || item.url} />
        </a>

        <div className="min-w-0 flex-1">
          <h3 className="flex items-baseline gap-2">
            <span className="sign min-w-0 text-[1.65rem] text-cham sm:text-[1.9rem]" style={{ lineHeight: 1.1 }}>
              {p.name || "Chưa rõ tên quán"}
            </span>
            {price && (
              <>
                <span className="leader" aria-hidden="true" />
                <span className="shrink-0 text-lg font-bold tabular-nums text-ot">{price}</span>
              </>
            )}
          </h3>

          {where && <p className="mt-1 line-clamp-2 text-[0.95rem] text-muc/70">{where}</p>}

          {reason && (
            <p className="mt-1.5 text-[0.95rem] font-medium text-cham">
              {approx && (
                <span className="mr-2 inline-block -rotate-2 border-2 border-dashed border-ot px-1.5 text-sm text-ot">gần giống</span>
              )}
              {reason}
            </p>
          )}

          {p.dishes?.length > 0 && <p className="mt-1.5 text-[0.95rem]">{p.dishes.slice(0, 5).join(", ")}</p>}

          <div className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2">
            {hasDetails && (
              <button onClick={toggle} aria-expanded={open} className="flex items-center gap-1.5 text-[0.95rem] font-semibold text-cham">
                <span className="grid size-5 place-items-center rounded-full border-2 border-cham">
                  {open ? <Minus className="size-3" strokeWidth={3} /> : <Plus className="size-3" strokeWidth={3} />}
                </span>
                {open ? "Ẩn mô tả" : "Xem mô tả"}
              </button>
            )}
            <a
              href={mapsUrl(p)}
              target="_blank"
              rel="noreferrer"
              onClick={() => track("maps_opened")}
              className="flex items-center gap-1.5 text-[0.95rem] font-semibold text-ot"
            >
              <MapPin className="size-4" strokeWidth={2.5} /> Mở bản đồ
            </a>
          </div>

          {open && (
            <div className="mt-4 space-y-2 border-l-[3px] border-cham pl-4 text-[0.95rem] leading-relaxed">
              {p.review && <p className="max-w-[60ch]">{p.review}</p>}
              {p.opening_hours && (
                <p className="text-muc/70">
                  <span className="font-semibold text-muc">Giờ mở cửa:</span> {p.opening_hours}
                </p>
              )}
              <p>
                <a href={item.url} target="_blank" rel="noreferrer" onClick={() => track("source_opened")}
                  className="text-cham underline decoration-dotted decoration-2 underline-offset-4 hover:decoration-solid">
                  {r.title ? `Xem video: ${r.title}` : "Xem video gốc"}
                </a>
              </p>
              <button onClick={() => onRemove(item)} title="Xoá video này và các quán trong video khỏi danh sách"
                className="text-sm font-medium text-muc/55 underline decoration-dotted underline-offset-4 hover:text-ot">
                Xoá khỏi danh sách
              </button>
            </div>
          )}
        </div>
      </div>
    </article>
  );
}

/* ---------- Câu trả lời cho một câu hỏi ---------- */
function Answer({ convo, onClose, renderPlace }) {
  const n = convo.results.length;
  return (
    <section aria-live="polite">
      <div className="flex items-start justify-between gap-4">
        <h2 className="sign text-3xl text-cham sm:text-4xl" style={{ lineHeight: 1.05 }}>
          “{convo.q}”
        </h2>
        <button onClick={onClose} className="mt-1 shrink-0 text-sm font-medium text-muc/60 underline decoration-dotted underline-offset-4 hover:text-ot">
          Xoá tìm kiếm
        </button>
      </div>

      {convo.loading ? (
        <p className="mt-4 flex items-center gap-3 text-muc/70">
          <Bowl variant={1} spin className="size-8" /> Đang lục lại các quán bạn đã lưu…
        </p>
      ) : (
        <>
          <p className="mt-3 text-muc/75">
            {convo.error
              ? convo.error
              : n === 0
                ? "Chưa có quán nào khớp. Thử bỏ bớt điều kiện (khu vực, mức giá) hoặc mô tả theo cách khác."
                : convo.relaxed.length && convo.results.every((r) => r.relaxed.length)
                  ? `Không quán nào khớp hết yêu cầu. Đây là ${n} quán gần giống nhất.`
                  : `Tìm được ${n} quán.`}
          </p>
          <div className="mt-2">{convo.results.map(renderPlace)}</div>
        </>
      )}
    </section>
  );
}

/* ---------- App ---------- */
export default function App() {
  const [user, setUser] = useState(undefined); // undefined = đang kiểm tra phiên, null = chưa đăng nhập
  const [items, setItems] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");
  const [convo, setConvo] = useState(null); // {q, loading, results, relaxed, error}
  const resultsRef = useRef(null);

  const handleErr = useCallback((e) => {
    if (e instanceof ApiError && e.status === 401) setUser(null);
    else setToast(e instanceof ApiError && e.status === 429 ? e.message || "Gửi quá nhanh, thử lại sau 1 phút." : e.message || "Có lỗi xảy ra");
  }, []);

  useEffect(() => {
    api.me().then(setUser).catch(() => setUser(null));
  }, []);

  const loadLibrary = useCallback(
    () => api.library(200).then((xs) => { setItems(xs); setLoaded(true); }).catch(handleErr),
    [handleErr],
  );

  useEffect(() => {
    if (user) loadLibrary();
    else {
      setItems([]);
      setLoaded(false);
    }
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
    const t = setTimeout(() => setToast(""), 4000);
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

  const ask = async (q) => {
    setConvo({ q, loading: true, results: [], relaxed: [] });
    // Chỉ cuộn khi kết quả nằm quá thấp (điện thoại); nếu đã thấy được thì giữ nguyên để ô hỏi còn trên màn hình
    const top = resultsRef.current?.getBoundingClientRect().top ?? 0;
    if (top > window.innerHeight * 0.55) {
      resultsRef.current.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" });
    }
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
          <Bowl variant={2} spin className="size-14" />
        </div>
      </Shell>
    );

  if (!user)
    return (
      <Shell>
        <LoginForm onLogin={setUser} />
      </Shell>
    );

  const empty = loaded && items.length === 0;

  return (
    <Shell
      right={
        <button onClick={logout} className="bg-su pl-2 text-sm font-medium text-muc/65 underline decoration-dotted underline-offset-4 hover:text-ot">
          Đăng xuất {user.display_name || user.username}
        </button>
      }
    >
      <div className="relative">
        <Bowl variant={0} bare className="pointer-events-none absolute -right-14 -top-8 size-44 opacity-30 sm:-right-12 sm:-top-14 sm:size-60" />
        <h1 className="sign relative text-cham" style={{ fontSize: "clamp(3rem, 13vw, 5.5rem)" }}>
          Hôm nay
          <br />
          ăn gì?
        </h1>

        <div className="relative mt-8 space-y-8">
          {empty ? <UrlForm onSubmit={submit} busy={busy} first /> : <AskForm onAsk={ask} busy={convo?.loading} />}
        </div>
      </div>

      <div ref={resultsRef} className="mt-12 scroll-mt-6">
        {convo && (
          <div className="mb-10">
            <Answer
              convo={convo}
              onClose={() => setConvo(null)}
              renderPlace={(r) => {
                const e = entryFor(r);
                return e && <MenuRow key={e.key} entry={e} onRemove={remove} reason={r.reason} approx={r.relaxed.length > 0} />;
              }}
            />
          </div>
        )}

        {!empty && (
          <div className="mb-8">
            <UrlForm onSubmit={submit} busy={busy} />
          </div>
        )}

        {pending.length > 0 && (
          <div className="mb-6 space-y-3">
            {pending.map((it) => <Pending key={it.id} item={it} onRemove={remove} />)}
          </div>
        )}

        {!convo && places.length > 0 && (
          <section>
            <h2 className="sign text-2xl text-muc">Đã lưu {places.length} quán</h2>
            <div className="mt-1 border-t-[3px] border-cham">
              {places.map((e) => <MenuRow key={e.key} entry={e} onRemove={remove} />)}
            </div>
          </section>
        )}
      </div>

      {toast && (
        <div role="status" className="fixed inset-x-4 bottom-6 z-50 mx-auto w-fit max-w-md bg-muc px-5 py-3 font-medium text-su shadow-lg">
          {toast}
        </div>
      )}
    </Shell>
  );
}

function Shell({ children, right }) {
  return (
    <div className="overflow-x-clip">
      <div className="mx-auto max-w-[46rem] px-5 pb-24 sm:px-8">
        <header className="relative z-10 flex items-center justify-between py-6">
          <div className="flex items-center gap-2.5">
            <Bowl variant={3} className="size-8" />
            <span className="sign text-[1.7rem] text-cham">momo</span>
          </div>
          {right}
        </header>
        <main>{children}</main>
      </div>
    </div>
  );
}
