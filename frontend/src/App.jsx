import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowUpRight, ChevronDown, ChevronLeft, Clipboard, Link2, Loader2, LogOut, MapPin, Plus, Search, Sparkles, Compass,
  Download, Lock, MessageCircle, ShieldCheck, Star, Trash2, Users, UtensilsCrossed, X, House, UserRound, RotateCw, Pencil, Map as MapIcon,
} from "lucide-react";
import { api, ApiError } from "./api.js";
import { FOOD_KINDS, FoodIcon } from "./FoodIcons.jsx";
import { CatBusy } from "./Logo.jsx";
import { CatArt, PlaceArt, UserAvatar } from "./art.jsx";
import { readInput, readShareTarget } from "./link.js";
import AdminPanel from "./Admin.jsx";
import ChatPanel, { JoinPage } from "./Chat.jsx";
import { onChatEvent, startChatStream } from "./chatStream.js";
import { parseGroupPath } from "./chatLogic.js";
import FriendsPanel from "./Friends.jsx";
import ListsPanel, { ListMembership } from "./Lists.jsx";
import DiscoverPanel from "./Discover.jsx";
import PlatformIcon, { PLATFORM_LABEL } from "./PlatformIcon.jsx";
import { ConfirmBadge, OriginBadge, PlaceFixBody } from "./PlaceFix.jsx";
import AddLocal from "./AddLocal.jsx";
import { NavBadge, Pane, Rail, useDesktop, useWide } from "./desktop.jsx";

const MapView = lazy(() => import("./MapView.jsx")); // Leaflet chỉ nạp khi mở bản đồ
import SharedPage from "./SharedPage.jsx";
import { parseSharePath, placeUrl, VISIBILITY_LABEL } from "./shareLinks.js";
import { readAuthLink, signupProblem, withoutAuthParams } from "./authLinks.js";
import { formatPrice, mapsUrl } from "./placeText.js";
import { entryForResult, pendingItems, ratingLabel, toEntries, withoutPlace, withRating } from "./places.js";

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

// Ảnh mặc định khi quán chưa có loại: chọn icon theo tên để ổn định giữa các lần tải (xem FoodIcons.jsx)

// Mỗi loại quán có biểu tượng, màu pastel (ô danh mục) và màu đậm (ảnh mặc định, thanh bên thẻ)
const CATEGORY = {
  "cafe": { icon: "drink", label: "Cafe", pastel: "bg-amber-100 dark:bg-amber-500/15", tint: "from-amber-200 to-orange-400", bar: "bg-amber-400", chip: "bg-amber-100 text-amber-800 dark:bg-amber-500/15 dark:text-amber-300" },
  "trà sữa": { icon: "drink", label: "Trà sữa", pastel: "bg-orange-100 dark:bg-orange-500/15", tint: "from-orange-100 to-amber-300", bar: "bg-orange-300", chip: "bg-orange-100 text-orange-800 dark:bg-orange-500/15 dark:text-orange-300" },
  "quán ăn": { icon: "bowl", label: "Quán ăn", pastel: "bg-brand-100 dark:bg-brand-500/15", tint: "from-orange-300 to-rose-400", bar: "bg-brand-500", chip: "bg-brand-100 text-brand-700 dark:bg-brand-500/15 dark:text-brand-400" },
  "nhà hàng": { icon: "dome", label: "Nhà hàng", pastel: "bg-rose-100 dark:bg-rose-500/15", tint: "from-rose-300 to-pink-500", bar: "bg-rose-500", chip: "bg-rose-100 text-rose-800 dark:bg-rose-500/15 dark:text-rose-300" },
  "ăn vặt": { icon: "roll", label: "Ăn vặt", pastel: "bg-pink-100 dark:bg-pink-500/15", tint: "from-pink-200 to-fuchsia-400", bar: "bg-pink-400", chip: "bg-pink-100 text-pink-800 dark:bg-pink-500/15 dark:text-pink-300" },
  "lẩu nướng": { icon: "bowl", label: "Lẩu nướng", pastel: "bg-red-100 dark:bg-red-500/15", tint: "from-red-300 to-orange-600", bar: "bg-red-500", chip: "bg-red-100 text-red-800 dark:bg-red-500/15 dark:text-red-300" },
  "bar": { icon: "drink", label: "Bar", pastel: "bg-violet-100 dark:bg-violet-500/15", tint: "from-violet-300 to-indigo-500", bar: "bg-violet-500", chip: "bg-violet-100 text-violet-800 dark:bg-violet-500/15 dark:text-violet-300" },
  "tiệm bánh": { icon: "banhmi", label: "Tiệm bánh", pastel: "bg-yellow-100 dark:bg-yellow-500/15", tint: "from-yellow-200 to-amber-400", bar: "bg-yellow-400", chip: "bg-yellow-100 text-yellow-800 dark:bg-yellow-500/15 dark:text-yellow-300" },
};

const catOf = (p) => CATEGORY[(p?.category || "").trim().toLowerCase()] || null;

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

const reducedMotion = () => window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/* ---------- Logo: tấm tag nhỏ + chữ ---------- */
function TagGlyph({ className = "h-[1.15em] w-[0.85em]" }) {
  return (
    <span aria-hidden="true" style={{ "--notch": "0.28em" }}
      className={cx("tag-shape relative inline-block shrink-0 rounded-t-[0.28em] bg-brand-500", className)}>
      <span className="absolute bottom-[20%] right-[18%] size-[20%] rounded-full bg-canvas" />
    </span>
  );
}

function Wordmark({ className = "text-[1.6rem]" }) {
  return (
    <span className={cx("inline-flex items-center gap-2 font-black leading-none tracking-[-0.05em]", className)}>
      <TagGlyph />MealMeal
    </span>
  );
}

const field =
  "w-full rounded-full border border-line bg-paper px-5 py-3 outline-none transition placeholder:text-muted/70 focus:border-ink";

/* ---------- Khung chung của các màn hình đăng nhập: một tấm tag cam-đỏ, biểu mẫu nằm ngay trên tag ---------- */
function AuthShell({ children, footer }) {
  return (
    <div className="min-h-screen bg-canvas">
      <div className="mx-auto flex min-h-screen max-w-md flex-col px-5 pt-[6vh]">
        <div className="tag-shape relative flex flex-1 flex-col rounded-t-[3.5rem] bg-brand-500 px-7 pb-8 pt-24 text-black">
          <span aria-hidden="true" className="absolute right-7 top-[8.4rem] size-9 rounded-full bg-canvas" />
          <div className="border-t-[3px] border-black pt-5">
            <h1 className="logo-pop select-none text-[5.4rem] font-black leading-[0.8] tracking-[-0.06em]">
              Meal
              <br />
              Meal
            </h1>
          </div>
          <div className="mt-auto pt-10">{children}</div>
          {footer && <p className="mt-5 border-t-[3px] border-black pt-4 text-sm font-semibold">{footer}</p>}
        </div>
      </div>
    </div>
  );
}

const authField =
  "w-full rounded-full bg-white px-5 py-3.5 text-black outline-none placeholder:text-black/45 focus:ring-4 focus:ring-black/25";
const authBtn =
  "flex w-full items-center justify-center gap-2 rounded-full bg-black py-3.5 text-base font-extrabold text-white transition hover:bg-neutral-800 disabled:bg-black/20 disabled:text-black/45";
const tagLink = "font-extrabold underline underline-offset-2";
const authNote = "rounded-2xl bg-black px-4 py-2.5 text-sm font-semibold text-white";

/* ---------- Đăng nhập / đăng ký / quên mật khẩu ---------- */
function LoginForm({ onLogin, notice, invite }) {
  const [mode, setMode] = useState("login"); // login | signup | forgot
  const [signupMode, setSignupMode] = useState("closed"); // closed | invite | open
  const [f, setF] = useState({ username: "", password: "", email: "", accept: false });
  const [error, setError] = useState("");
  const [info, setInfo] = useState(notice || "");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.signupStatus().then((r) => setSignupMode(r.mode || (r.open ? "open" : "closed"))).catch(() => {});
  }, []);
  useEffect(() => {
    if (notice) setInfo(notice);
  }, [notice]);
  const canSignup = signupMode === "open" || (signupMode === "invite" && !!invite);
  useEffect(() => {
    if (invite && canSignup) setMode("signup"); // mở link mời thì vào thẳng form đăng ký
  }, [invite, canSignup]);

  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const go = (m) => { setMode(m); setError(""); setInfo(""); };

  const ready =
    mode === "login" ? f.username.trim() && f.password : mode === "signup" ? f.email.trim() && f.username.trim() && f.password : f.email.trim();

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setInfo("");
    if (mode === "signup") {
      const problem = signupProblem(f);
      if (problem) return setError(problem);
    }
    setBusy(true);
    try {
      if (mode === "login") onLogin(await api.login(f.username.trim(), f.password));
      else if (mode === "signup")
        onLogin(
          await api.signup({ email: f.email.trim(), username: f.username.trim(), password: f.password, accept_terms: true, invite: invite?.code }),
          { invited: !!invite },
        );
      else {
        await api.forgotPassword(f.email.trim());
        setInfo("Đã gửi link đặt lại mật khẩu nếu email này có tài khoản.");
      }
    } catch (err) {
      setError(err.status === 429 ? "Thử quá nhiều lần, hãy đợi một lúc." : err.status === 401 ? "Sai tên đăng nhập hoặc mật khẩu." : err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell
      footer={
        mode === "login" ? (
          canSignup ? (
            <>Chưa có tài khoản? <button onClick={() => go("signup")} className={tagLink}>Đăng ký</button></>
          ) : signupMode === "invite" ? "Đăng ký cần link mời từ bạn bè." : "Tài khoản do quản trị viên cấp."
        ) : (
          <button onClick={() => go("login")} className={tagLink}>Quay lại đăng nhập</button>
        )
      }
    >
      <form onSubmit={submit} className="space-y-2.5">
        {invite && <p className={authNote}>{invite.display_name || invite.username} mời bạn tham gia</p>}
        {mode === "signup" && <p className="text-lg font-black">Tạo tài khoản</p>}
        {mode === "forgot" && <p className="text-lg font-black">Quên mật khẩu</p>}
        {(mode === "signup" || mode === "forgot") && (
          <input className={authField} placeholder="Email" type="email" autoComplete="email" autoFocus
            value={f.email} onChange={set("email")} />
        )}
        {mode !== "forgot" && (
          <input className={authField} placeholder={mode === "login" ? "Tên đăng nhập hoặc email" : "Tên đăng nhập"}
            autoFocus={mode === "login"} autoComplete="username" value={f.username} onChange={set("username")} />
        )}
        {mode !== "forgot" && (
          <input className={authField} placeholder={mode === "signup" ? "Mật khẩu, tối thiểu 8 ký tự" : "Mật khẩu"} type="password"
            autoComplete={mode === "signup" ? "new-password" : "current-password"} value={f.password} onChange={set("password")} />
        )}
        {mode === "signup" && (
          <label className="flex items-start gap-2 text-xs font-semibold">
            <input type="checkbox" className="mt-0.5 accent-black" checked={f.accept} onChange={set("accept")} />
            <span>
              Tôi đồng ý với <a href="/terms.html" target="_blank" rel="noreferrer" className={tagLink}>điều khoản</a> và{" "}
              <a href="/privacy.html" target="_blank" rel="noreferrer" className={tagLink}>chính sách riêng tư</a>
            </span>
          </label>
        )}
        {info && <p role="status" className={authNote}>{info}</p>}
        {error && <p role="alert" className={authNote}>{error}</p>}
        <button disabled={!ready || busy} className={authBtn}>
          {busy && <Loader2 className="size-4 animate-spin" />}
          {mode === "login" ? "Đăng nhập" : mode === "signup" ? "Đăng ký" : "Gửi link đặt lại"}
        </button>
        {mode === "login" && (
          <p className="text-center text-sm"><button type="button" onClick={() => go("forgot")} className={tagLink}>Quên mật khẩu?</button></p>
        )}
      </form>
    </AuthShell>
  );
}

/* ---------- Đặt mật khẩu mới (từ link trong email) ---------- */
function ResetForm({ token, onDone }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    if (password.length < 8) return setError("Mật khẩu tối thiểu 8 ký tự.");
    setBusy(true);
    setError("");
    try {
      await api.resetPassword(token, password);
      onDone(true);
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <AuthShell footer={<button onClick={() => onDone(false)} className={tagLink}>Về trang đăng nhập</button>}>
      <form onSubmit={submit} className="space-y-2.5">
        <p className="text-lg font-black">Mật khẩu mới</p>
        <input className={authField} placeholder="Tối thiểu 8 ký tự" type="password" autoComplete="new-password" autoFocus
          value={password} onChange={(e) => setPassword(e.target.value)} />
        {error && <p role="alert" className={authNote}>{error}</p>}
        <button disabled={!password || busy} className={authBtn}>
          {busy && <Loader2 className="size-4 animate-spin" />} Đổi mật khẩu
        </button>
      </form>
    </AuthShell>
  );
}

/* ---------- Lưu quán mới ---------- */
function UrlForm({ onSubmit, busy }) {
  const [url, setUrl] = useState("");
  const link = readInput(url); // dán cả đoạn chia sẻ cũng tách được link
  const valid = link.kind === "video" || link.kind === "maps"; // cùng luật với ô hỏi: TikTok, YouTube, Facebook, Google Maps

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
        if (valid && !busy) onSubmit(link.url || url.trim()).then((ok) => ok && setUrl(""));
      }}
      className="space-y-3"
    >
      <div className="flex items-center gap-1 rounded-full bg-paper pl-5 pr-1.5 ring-1 ring-line transition focus-within:ring-2 focus-within:ring-ink">
        <input
          autoFocus
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="Dán link video hoặc Google Maps"
          aria-label="Link video"
          className="min-w-0 flex-1 bg-transparent py-3.5 outline-none placeholder:text-muted/70"
        />
        <button type="button" onClick={url ? () => setUrl("") : paste} aria-label={url ? "Xoá" : "Dán"}
          className="grid size-10 place-items-center rounded-full text-muted hover:text-ink">
          {url ? <X className="size-5" /> : <Clipboard className="size-5" />}
        </button>
      </div>
      <p aria-live="polite" className={cx("min-h-5 px-2 text-sm", link.kind === "other" ? "font-semibold text-brand-700 dark:text-brand-400" : "text-muted")}>
        {valid && `${link.platform}${link.count > 1 ? `, lưu link đầu trong ${link.count} link` : ""}`}
        {link.kind === "other" && "Chỉ nhận link TikTok, YouTube, Facebook hoặc một quán trên Google Maps."}
      </p>
      <button disabled={!valid || busy}
        className="flex w-full items-center justify-center gap-2 rounded-full bg-ink py-3.5 font-extrabold text-canvas transition hover:opacity-85 disabled:opacity-30">
        {busy ? <Loader2 className="size-5 animate-spin" /> : <Plus className="size-5" strokeWidth={3} />} Lưu quán
      </button>
    </form>
  );
}

/* ---------- Ô tìm / dán link ----------
   Dán link video vào đây thì ô tự chuyển sang chế độ lưu (không gửi như câu hỏi). */
function AskForm({ onAsk, onSave, busy, saving, inputRef }) {
  const [q, setQ] = useState("");
  const link = readInput(q);
  const isVideo = link.kind === "video" || link.kind === "maps"; // link lưu được (video hoặc một quán trên Maps)
  const working = isVideo ? saving : busy;
  const pasteLink = async () => {
    try {
      const t = (await navigator.clipboard.readText()).trim();
      if (t) setQ(t); // có link video thì ô tự chuyển sang chế độ lưu
    } catch {
      /* không có quyền đọc clipboard: người dùng dán tay */
    }
  };
  const send = (text) => {
    const t = text.trim();
    const l = readInput(t);
    if (l.kind === "other") return;
    if (l.kind === "video" || l.kind === "maps") {
      if (!saving) onSave(l.url).then((ok) => ok && setQ(""));
    } else if (t.length >= 2 && !busy) onAsk(t).then((ok) => ok && setQ(""));
  };
  return (
    <div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          send(q);
        }}
        className="flex items-center gap-2 rounded-full bg-paper py-1.5 pl-5 pr-1.5 ring-1 ring-line transition focus-within:ring-2 focus-within:ring-ink"
      >
        {isVideo ? <Link2 className="size-5 shrink-0 text-brand-500" /> : <Search className="size-5 shrink-0 text-muted" />}
        <input
          ref={inputRef}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Tìm quán hoặc dán link"
          aria-label="Tìm quán hoặc dán link video"
          className="min-w-0 flex-1 bg-transparent py-2.5 text-[0.95rem] outline-none placeholder:text-muted/70"
        />
        {link.kind !== "ask" ? (
          <button type="button" onClick={() => setQ("")} aria-label="Xoá"
            className="grid size-9 shrink-0 place-items-center rounded-full text-muted hover:text-ink">
            <X className="size-5" />
          </button>
        ) : !q && (
          <button type="button" onClick={pasteLink} aria-label="Dán từ clipboard"
            className="grid size-9 shrink-0 place-items-center rounded-full text-muted hover:text-ink">
            <Clipboard className="size-5" />
          </button>
        )}
        <button disabled={q.trim().length < 2 || working || link.kind === "other"} aria-label={isVideo ? "Lưu quán" : "Tìm"}
          className={cx("flex h-11 shrink-0 items-center justify-center gap-1.5 rounded-full bg-ink text-sm font-extrabold text-canvas transition hover:opacity-85 disabled:opacity-30",
            isVideo ? "px-5" : "w-11")}>
          {working ? <Loader2 className="size-5 animate-spin" /> : isVideo ? <Plus className="size-5" strokeWidth={3} /> : <Sparkles className="size-5" />}
          {isVideo && "Lưu"}
        </button>
      </form>
      {(isVideo || link.kind === "other") && (
        <p aria-live="polite" className={cx("mt-2 px-4 text-sm", link.kind === "other" ? "font-semibold text-brand-700 dark:text-brand-400" : "text-muted")}>
          {isVideo && `${link.platform}${link.count > 1 ? `, lưu link đầu trong ${link.count} link` : ""}`}
          {link.kind === "other" && "Chỉ nhận link TikTok, YouTube, Facebook hoặc một quán trên Google Maps."}
        </p>
      )}
    </div>
  );
}

function Answer({ convo, onClose, renderPlace }) {
  const n = convo.results?.length || 0;
  return (
    <section className="space-y-2.5">
      <div className="flex items-center justify-between gap-3 pl-2">
        <p className="min-w-0 truncate text-lg font-black tracking-tight">{convo.q}</p>
        <button onClick={onClose} aria-label="Đóng kết quả" className="grid size-9 shrink-0 place-items-center rounded-full bg-paper">
          <X className="size-4" />
        </button>
      </div>
      {convo.loading ? (
        <div className="flex items-center gap-2 px-2 text-sm text-muted">
          <Loader2 className="size-4 animate-spin" /> Đang tìm
        </div>
      ) : (
        <>
          <p className="px-2 text-sm text-muted">
            {convo.error
              ? convo.error
              : n === 0
                ? "Không có quán nào khớp."
                : convo.relaxed.length && convo.results.every((r) => r.relaxed.length)
                  ? `${n} quán gần giống, đã nới: ${convo.relaxed.join(", ")}`
                  : `${n} quán`}
          </p>
          {convo.results.map(renderPlace)}
        </>
      )}
    </section>
  );
}

/* ---------- Ảnh ---------- */
function Thumb({ src, seed, cat, className }) {
  const [broken, setBroken] = useState(false);
  const kind = cat ? cat.icon : FOOD_KINDS[hash(seed) % FOOD_KINDS.length];
  if (src && !broken)
    return (
      <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(true)}
        className={cx("object-cover", className)} />
    );
  return <PlaceArt label={cat?.label} seed={seed} className={className} />;
}

/* ---------- Video đang xử lý / lỗi ---------- */
function PendingCard({ item, onRemove, onRetry }) {
  const j = item.job;
  const active = ACTIVE.has(j?.status);
  const failed = FAILED.has(j?.status);
  const [retrying, setRetrying] = useState(false);
  const [, tick] = useState(0);
  useEffect(() => {
    if (!active) return;
    const t = setInterval(() => tick((x) => x + 1), 1000);
    return () => clearInterval(t);
  }, [active]);

  if (active)
    return (
      <div className="card relative overflow-hidden p-3" role="status" aria-live="polite">
        <div className="absolute inset-x-0 top-0 h-0.5 shimmer" />
        <div className="flex items-center gap-3">
          <CatBusy className="size-16 shrink-0" />
          <div className="min-w-0 flex-1">
            <p className="font-bold leading-snug">
              Đang lấy thông tin
              <span aria-hidden="true"><span className="wait-dot">.</span><span className="wait-dot">.</span><span className="wait-dot">.</span></span>
            </p>
            <p className="mt-0.5 text-sm text-muted">{STAGE_LABEL[j?.stage] || "Đang xử lý"}, {since(j.created_at).toFixed(0)}s</p>
            {j?.preview?.places?.map((p, i) => <p key={`${p.name}-${i}`} className="mt-1 truncate text-sm text-muted/70">{p.name}{p.address ? ` · ${p.address}` : ""}</p>)}
            {j?.preview?.places?.length > 0 && <p className="text-[0.65rem] text-muted/60">đang đọc địa chỉ…</p>}
            <a href={item.url} target="_blank" rel="noreferrer" className="mt-1 block truncate text-xs text-muted/70 hover:text-ink">{item.url}</a>
          </div>
        </div>
      </div>
    );

  return (
    <div className="card flex items-center gap-3 p-3">
      <div className="grid size-12 shrink-0 place-items-center rounded-2xl bg-canvas">
        <X className="size-5 text-muted" />
      </div>
      <div className="min-w-0 flex-1">
        <p className="font-bold leading-snug">{failed ? "Không xử lý được video" : "Không thấy quán trong video"}</p>
        {j?.error_message && <p className="mt-0.5 text-sm leading-snug text-muted">{j.error_message}</p>}
        <a href={item.url} target="_blank" rel="noreferrer" className="block truncate text-xs text-muted/70 hover:text-ink">{item.url}</a>
      </div>
      <div className="flex shrink-0 items-center gap-1">
        {onRetry && (
          <button
            disabled={retrying}
            onClick={async () => { setRetrying(true); try { await onRetry(item); } finally { setRetrying(false); } }}
            className="flex items-center gap-1.5 rounded-full bg-ink px-3.5 py-2 text-xs font-extrabold text-canvas hover:opacity-85 disabled:opacity-50"
          >
            {retrying ? <Loader2 className="size-3.5 animate-spin" /> : <RotateCw className="size-3.5" />} Thử lại
          </button>
        )}
        <button onClick={() => onRemove(item)} aria-label="Xoá" className="grid size-9 place-items-center rounded-full text-muted hover:text-brand-600">
          <Trash2 className="size-4" />
        </button>
      </div>
    </div>
  );
}

/* ---------- Chấm sao: 1–5 sao + nhận xét ngắn, chỉ cho quán đã lưu ---------- */
function Rating({ entry, onRate }) {
  const { stars, comment } = entry;
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(comment || "");

  const pick = (n) => onRate(entry, n === stars ? null : n, comment);
  const saveComment = () => {
    onRate(entry, stars, text.trim());
    setEditing(false);
  };

  return (
    <div>
      <div className="flex items-center gap-1">
        <div role="group" aria-label="Chấm sao" className="-ml-1 flex">
          {[1, 2, 3, 4, 5].map((n) => (
            <button key={n} onClick={() => pick(n)} aria-label={`${n} sao`} aria-pressed={n <= (stars || 0)}
              className="-m-0.5 p-1 text-line transition active:scale-90 aria-pressed:text-brand-500">
              <Star className="size-5" fill={n <= (stars || 0) ? "currentColor" : "none"} />
            </button>
          ))}
        </div>
        {stars ? (
          <>
            <span className="ml-1 text-xs font-bold text-brand-700 dark:text-brand-400">{ratingLabel(stars)}</span>
            {!editing && (
              <button onClick={() => { setText(comment || ""); setEditing(true); }}
                className="ml-auto text-xs font-semibold text-brand-600 hover:underline dark:text-brand-400">
                {comment ? "Sửa" : "Nhận xét"}
              </button>
            )}
          </>
        ) : (
          <span className="sr-only">Chấm sao quán này</span>
        )}
      </div>
      {stars && comment && !editing && <p className="mt-1 text-sm italic text-stone-600 dark:text-stone-300">“{comment}”</p>}
      {stars && editing && (
        <div className="mt-2 space-y-2">
          <textarea value={text} onChange={(e) => setText(e.target.value)} maxLength={300} rows={2} autoFocus
            placeholder="Nhận xét ngắn"
            className="w-full resize-none rounded-xl border border-orange-200 bg-white p-2.5 text-sm text-stone-800 outline-none focus:border-brand-500 dark:border-stone-700 dark:bg-stone-900 dark:text-stone-100" />
          <div className="flex justify-end gap-2">
            <button onClick={() => setEditing(false)} className="rounded-full px-3 py-1 text-xs font-semibold text-stone-500">Huỷ</button>
            <button onClick={saveComment} className="rounded-full bg-ink px-3.5 py-1.5 text-xs font-extrabold text-canvas hover:opacity-85">Lưu</button>
          </div>
        </div>
      )}
    </div>
  );
}

/* ---------- Sao của bạn bè đã lưu cùng quán (chỉ phần họ để chế độ "bạn bè") ---------- */
function FriendsRow({ entry }) {
  const { friends, friendsAvg, friendsRated } = entry;
  if (!friends.length) return null;
  return (
    <div className="mt-2 rounded-2xl bg-canvas p-2.5 text-xs">
      <p className="flex items-center gap-1.5 font-bold">
        <Users className="size-3.5" />
        {friendsAvg != null
          ? `${friendsAvg.toFixed(1)}★ từ ${friendsRated} bạn`
          : `${friends.length} bạn đã lưu`}
      </p>
      <ul className="mt-1 space-y-0.5">
        {friends.slice(0, 5).map((f) => (
          <li key={f.id} className="flex flex-wrap items-baseline gap-x-1.5 text-stone-600 dark:text-stone-300">
            <b>{f.display_name || f.username}</b>
            {f.stars ? <span className="font-bold text-brand-600">{"★".repeat(f.stars)}</span> : <span className="text-muted">đã lưu</span>}
            {f.comment && <span className="italic">“{f.comment}”</span>}
          </li>
        ))}
      </ul>
      {friends.length > 5 && <p className="mt-1 text-muted">+{friends.length - 5}</p>}
    </div>
  );
}

/* ---------- Ai thấy quán này: theo cài đặt chung hoặc ghi đè (kể cả link xem công khai) ---------- */
function VisibilityPicker({ entry, onVisibility, onToast }) {
  const value = entry.visibility || "default";
  const eff = entry.effectiveVisibility === "private" ? "riêng tư" : "bạn bè";
  const link = entry.visibility === "link" && entry.shareToken ? placeUrl(window.location.origin, entry.shareToken) : "";
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(link);
      onToast("Đã sao chép link của quán.");
    } catch {
      onToast(link);
    }
  };
  const regen = async () => {
    try {
      await api.regenPlaceLink(entry.id);
      onToast("Đã đổi link; link cũ không còn dùng được.");
      onVisibility(entry, "link"); // tải lại để lấy link mới
    } catch (e) {
      onToast(e.message);
    }
  };
  return (
    <div className="space-y-1.5">
      <label className="flex items-center gap-1.5 text-xs text-stone-500">
        <Lock className="size-3.5" />
        <span>Ai thấy:</span>
        <select value={value} aria-label="Ai thấy quán này"
          onChange={(e) => onVisibility(entry, e.target.value === "default" ? null : e.target.value)}
          className="rounded-lg border border-orange-100 bg-white px-1.5 py-0.5 text-xs font-semibold text-stone-700 dark:border-stone-700 dark:bg-stone-900 dark:text-stone-200">
          <option value="default">Theo cài đặt chung ({eff})</option>
          <option value="friends">{VISIBILITY_LABEL.friends}</option>
          <option value="link">{VISIBILITY_LABEL.link} (xem không cần đăng nhập)</option>
          <option value="private">{VISIBILITY_LABEL.private}</option>
        </select>
      </label>
      {link && (
        <div className="flex items-center gap-2">
          <input readOnly value={link} aria-label="Link của quán" onFocus={(e) => e.target.select()}
            className="min-w-0 flex-1 rounded-lg border border-orange-100 bg-white px-2 py-1 text-xs dark:border-stone-700 dark:bg-stone-900" />
          <button onClick={copy} className="rounded-full bg-ink px-3 py-1 text-xs font-extrabold text-canvas" aria-label="Sao chép link">Chép</button>
          <button onClick={regen} className="text-xs font-semibold text-stone-400 hover:text-brand-600">Đổi link</button>
        </div>
      )}
    </div>
  );
}

/* ---------- Thẻ quán: ảnh vuông bên trái, tên, một dòng thông tin; chạm vào tên để mở chi tiết ---------- */
function PlaceCard({ entry, onRemove, onUnsave, onRate, onVisibility, onFix, lists, onListsChanged, onCreateList, onToast, onFocus, reason, relaxed, highlight }) {
  const { place: p, item, job } = entry;
  const [open, setOpen] = useState(false);
  const [fixing, setFixing] = useState(false); // tờ trượt "Kiểm tra quán"
  const r = job.result || {};
  const where = p.resolved_address || [p.address, p.district, p.city].filter(Boolean).join(", ");
  const cat = catOf(p);
  const price = formatPrice(p);
  const sources = entry.sources || [];
  const platform = sources[0]?.platform ? PLATFORM_LABEL[sources[0].platform] || sources[0].platform : null;
  const partial = sources.some((s) => s.status === "partial");
  const own = !!entry.origin; // quán thêm tại chỗ / từ link Maps / bạn bè chia sẻ: không có video nguồn
  const hasDetails = p.review || p.opening_hours || r.title || sources.length > 0 || own;
  const track = (type, data) => api.track(type, job.id, { name: p.name, place_id: p.place_id, ...data });

  const toggle = () => {
    if (!open) {
      track("details_opened");
      if (reason) track("result_viewed", { from: "search" }); // mở một kết quả tìm kiếm (không ghi nội dung câu hỏi)
      onFocus?.(entry.key); // desktop: bản đồ bay tới ghim của quán này
    }
    setOpen((v) => !v);
  };

  const thumb = "size-[4.75rem] sm:size-24";
  return (
    <article id={`place-${entry.key}`} className={cx("card transition", highlight && "ring-2 ring-ink")}>
      <div className="flex gap-3 p-3">
        {own ? (
          <div className="shrink-0 self-start overflow-hidden rounded-2xl">
            <Thumb seed={p.name || "quan"} cat={cat} className={thumb} />
          </div>
        ) : (
          <a href={item.url} target="_blank" rel="noreferrer" aria-label="Xem video" onClick={() => track("source_opened")}
            className="shrink-0 self-start overflow-hidden rounded-2xl">
            <Thumb src={r.thumbnail} seed={p.name || item.url} cat={cat} className={thumb} />
          </a>
        )}
        <div className="min-w-0 flex-1 py-0.5">
          <div className="flex items-start gap-2">
            <button onClick={hasDetails ? toggle : undefined} aria-expanded={hasDetails ? open : undefined}
              className={cx("flex min-w-0 flex-1 items-start gap-1 text-left", !hasDetails && "cursor-default")}>
              <h3 className="min-w-0 text-[1.0625rem] font-bold leading-snug tracking-tight">{p.name || "Chưa rõ tên quán"}</h3>
              {hasDetails && <ChevronDown className={cx("mt-1 size-4 shrink-0 text-muted transition", open && "rotate-180")} />}
            </button>
            <a href={mapsUrl(p)} target="_blank" rel="noreferrer" aria-label="Mở Google Maps" onClick={() => track("maps_opened")}
              className="-mr-0.5 -mt-0.5 grid size-9 shrink-0 place-items-center rounded-full bg-canvas text-ink hover:bg-line">
              <MapPin className="size-4" />
            </a>
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[0.8125rem] text-muted">
            {platform && <PlatformIcon platform={sources[0].platform} className="size-[1.125rem]" />}
            {cat && (
              <span className="inline-flex items-center gap-1">
                <FoodIcon kind={cat.icon} className="size-4" />{cat.label}
              </span>
            )}
            {price && <span className="rounded-full bg-ink px-2 py-0.5 text-xs font-extrabold tabular-nums text-canvas">{price}</span>}
            {p.district && <span className="inline-flex items-center gap-1"><MapPin className="size-3.5" />{p.district}</span>}
            {entry.stars ? (
              <span className="inline-flex items-center gap-1 font-extrabold text-ink">
                <Star className="size-3.5 fill-brand-500 text-brand-500" />{entry.stars}
              </span>
            ) : null}
          </div>
          {onFix && entry.id != null && <ConfirmBadge entry={entry} onOpen={() => setFixing(true)} />}
          {own && <OriginBadge entry={entry} />}
          {reason && (
            <p className="mt-1 text-xs font-semibold text-open">
              {relaxed?.length > 0 && <span className="mr-1.5 rounded-full bg-canvas px-2 py-0.5 text-muted">gần giống, đã nới: {relaxed.join(", ")}</span>}
              {reason}
            </p>
          )}
        </div>
      </div>

      {open && hasDetails && (
        <div className="space-y-2.5 border-t border-line px-4 pb-4 pt-3 text-sm">
          {onRate && entry.id != null && <Rating entry={entry} onRate={onRate} />}
          {entry.id != null && <FriendsRow entry={entry} />}
          {where && <p className="text-muted">{where}</p>}
          {p.dishes?.length > 0 && (
            <div className="flex flex-wrap gap-1.5">
              {p.dishes.slice(0, 6).map((d) => (
                <span key={d} className="rounded-full bg-canvas px-2.5 py-1 text-xs font-semibold">{d}</span>
              ))}
            </div>
          )}
          {p.review && <p className="leading-relaxed">{p.review}</p>}
          {p.opening_hours && <p className="text-muted">Mở cửa: {p.opening_hours}</p>}
          {p.vibe_tags?.length > 0 && (
            <p className="text-xs text-muted">{p.vibe_tags.slice(0, 4).map((t) => `#${t.replace(/\s+/g, "")}`).join(" ")}</p>
          )}
          {entry.note && <p className="rounded-2xl bg-canvas px-3 py-2">{entry.note}</p>}
          {partial && <p className="text-xs font-semibold text-brand-700 dark:text-brand-400">Video này mới xử lý được một phần, có thể thiếu thông tin.</p>}
          {entry.savedFrom && <p className="text-xs text-muted">Từ danh sách của {entry.savedFrom.display_name || entry.savedFrom.username}</p>}
          <div className="space-y-1.5">
            {entry.sourceUrl && (
              <a href={entry.sourceUrl} target="_blank" rel="noreferrer" onClick={() => track("source_opened")}
                className="flex min-w-0 items-center gap-1 text-muted hover:text-ink">
                <span className="truncate">Link Google Maps</span>
                <ArrowUpRight className="size-4 shrink-0" />
              </a>
            )}
            {(own ? [] : sources.length ? sources : [{ item_id: item.id, url: item.url, title: r.title }]).map((s) => (
              <div key={s.item_id ?? s.job_id} className="flex items-center justify-between gap-3">
                <a href={s.url} target="_blank" rel="noreferrer" onClick={() => track("source_opened")}
                  className="flex min-w-0 items-center gap-1.5 text-muted hover:text-ink">
                  {s.platform && <PlatformIcon platform={s.platform} className="size-4" />}
                  <span className="truncate">{s.title || (s.platform && PLATFORM_LABEL[s.platform]) || "Video gốc"}</span>
                  <ArrowUpRight className="size-4 shrink-0" />
                </a>
                {s.item_id != null && (
                  <button onClick={() => onRemove({ id: s.item_id })} aria-label="Xoá video này và các quán chỉ có trong video này"
                    className="flex shrink-0 items-center gap-1 text-xs font-semibold text-muted hover:text-brand-700">
                    <Trash2 className="size-3.5" /> Xoá video
                  </button>
                )}
              </div>
            ))}
          </div>
          <p className="text-xs text-muted/80">{own ? "Do bạn hoặc người chia sẻ nhập, không phải AI." : "AI trích xuất từ video, có thể chưa chính xác."}</p>
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2 pt-1">
            {onFix && entry.id != null && (
              <button onClick={() => setFixing(true)} className="flex items-center gap-1.5 text-xs font-bold hover:text-brand-700">
                <Pencil className="size-3.5" /> Sửa thông tin
              </button>
            )}
            {onUnsave && entry.id != null && (
              <button onClick={() => onUnsave(entry)} className="flex items-center gap-1.5 text-xs font-bold text-muted hover:text-brand-700">
                <Trash2 className="size-3.5" /> Bỏ lưu
              </button>
            )}
          </div>
          {lists && entry.id != null && (
            <ListMembership entry={entry} lists={lists} onChanged={onListsChanged} onToast={onToast} onCreate={onCreateList} />
          )}
          {onVisibility && entry.id != null && <VisibilityPicker entry={entry} onVisibility={onVisibility} onToast={onToast} />}
        </div>
      )}
      {onFix && entry.id != null && (
        <Sheet compact open={fixing} onClose={() => setFixing(false)} title="Kiểm tra quán">
          <PlaceFixBody entry={entry} onAction={(kind, arg) => onFix(entry, kind, arg)} onClose={() => setFixing(false)} />
        </Sheet>
      )}
    </article>
  );
}

/* ---------- Hàng pill lọc: loại quán (đang chọn = nền đen), rồi các danh sách của tôi ---------- */
function FilterPills({ cats, total, filter, onPick, lists, onOpenList, onNewList }) {
  const base = "inline-flex shrink-0 items-center gap-1.5 rounded-full py-2.5 pl-4 pr-4 text-sm font-bold transition active:scale-95";
  const tiles = [{ key: null, label: "Tất cả", n: total }, ...cats.map((c) => ({ key: c.label, ...c }))];
  return (
    <div className="-mx-4 flex items-center gap-2 overflow-x-auto px-4 pb-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden" role="toolbar" aria-label="Lọc quán">
      {tiles.map((t) => {
        const on = filter === t.key;
        return (
          <button key={t.label} onClick={() => onPick(t.key)} aria-pressed={on}
            className={cx(base, on ? "bg-ink text-canvas" : "bg-paper text-ink hover:bg-line")}>
            {t.icon && <FoodIcon kind={t.icon} className="size-4" />}
            {t.label}
            <span className={cx("text-xs font-semibold tabular-nums", on ? "opacity-70" : "text-muted")}>{t.n}</span>
          </button>
        );
      })}
      {lists.length > 0 && <span aria-hidden="true" className="mx-1 h-6 w-px shrink-0 bg-line" />}
      {lists.map((l) => (
        <button key={l.id} onClick={() => onOpenList(l.id)} className={cx(base, "bg-transparent text-ink ring-1 ring-inset ring-ink/20 hover:bg-paper")}>
          {l.name} <span className="text-xs font-semibold tabular-nums text-muted">{l.count}</span>
        </button>
      ))}
      <button onClick={onNewList} aria-label="Tạo danh sách" className="grid size-10 shrink-0 place-items-center rounded-full text-ink ring-1 ring-inset ring-ink/20 hover:bg-paper">
        <Plus className="size-4" strokeWidth={2.5} />
      </button>
    </div>
  );
}

/* ---------- Tờ trượt: toàn màn hình (mặc định) hoặc `compact` = tờ thấp trượt từ dưới lên cho form ngắn ----------
   `flush`: phần thân không tự cuộn/không đệm, để nội dung (chat) tự chia chiều cao.
   `bare`: không vẽ thanh tiêu đề, nội dung tự lo nút quay lại (chat). */
function Sheet({ open, onClose, title, children, compact = false, flush = false, bare = false }) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  if (compact)
    return (
      <div className="fixed inset-0 z-50 flex items-end bg-black/50 lg:items-center" onClick={onClose}>
        <div role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}
          className="sheet-in mx-auto max-h-[90vh] w-full max-w-xl overflow-y-auto overscroll-contain rounded-t-[2.25rem] bg-canvas p-5 pb-8 lg:max-w-md lg:rounded-[2.25rem] lg:pb-6">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-2xl font-black tracking-tight">{title}</h2>
            <button onClick={onClose} aria-label="Đóng" className="grid size-10 place-items-center rounded-full bg-paper"><X className="size-4" /></button>
          </div>
          {children}
        </div>
      </div>
    );
  return (
    <div role="dialog" aria-modal="true" aria-label={title} className="sheet-in fixed inset-0 z-50 bg-canvas md:bg-backdrop">
      <div className="mx-auto flex h-full w-full max-w-xl flex-col bg-canvas md:my-5 md:h-[calc(100%-2.5rem)] md:overflow-hidden md:rounded-[2.25rem] md:shadow-[0_24px_60px_-32px_rgba(0,0,0,0.45)] md:ring-1 md:ring-line">
        {!bare && (
          <header className="flex shrink-0 items-center gap-3 px-4 pb-2 pt-4">
            <button onClick={onClose} aria-label="Quay lại" className="grid size-11 place-items-center rounded-full bg-paper">
              <ChevronLeft className="size-6" />
            </button>
            <h2 className="text-2xl font-black tracking-tight">{title}</h2>
          </header>
        )}
        <div className={flush ? "flex min-h-0 flex-1 flex-col px-4 pt-1" : "min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-12 pt-3"}>
          {children}
        </div>
      </div>
    </div>
  );
}

/* ---------- Thanh điều hướng đen: Quán, Bản đồ, nút + cam-đỏ, Chat, Bạn bè (huy hiệu số chưa đọc / lời mời) ---------- */

function BottomNav({ onHome, onMap, onAdd, onChat, onFriends, chatUnread = 0, friendRequests = 0 }) {
  const item = "flex flex-col items-center gap-1 py-1 text-[0.72rem] font-bold text-white/60 transition hover:text-white active:scale-95";
  const icon = "relative grid place-items-center";
  return (
    <nav aria-label="Điều hướng" className="fixed inset-x-0 bottom-0 z-40 bg-black pb-[env(safe-area-inset-bottom)] text-white md:inset-x-auto md:bottom-5 md:left-1/2 md:w-full md:max-w-xl md:-translate-x-1/2 md:overflow-hidden md:rounded-b-[2.25rem] md:pb-0">
      <div className="mx-auto grid max-w-xl grid-cols-5 items-center px-2 pb-3 pt-2.5">
        <button onClick={onHome} className={cx(item, "!text-white")}><House className="size-6" strokeWidth={2.4} />Quán</button>
        <button onClick={onMap} className={item}><MapIcon className="size-6" />Bản đồ</button>
        <div className="grid place-items-center">
          <button onClick={onAdd} aria-label="Thêm quán"
            className="grid size-12 place-items-center rounded-full bg-brand-500 text-white transition hover:bg-brand-400 active:scale-95">
            <Plus className="size-7" strokeWidth={3} />
          </button>
        </div>
        <button onClick={onChat} aria-label={`Chat${chatUnread ? `, ${chatUnread} tin chưa đọc` : ""}`} className={item}>
          <span className={icon}><MessageCircle className="size-6" /><NavBadge n={chatUnread} /></span>Chat
        </button>
        <button onClick={onFriends} aria-label={`Bạn bè${friendRequests ? `, ${friendRequests} lời mời` : ""}`} className={item}>
          <span className={icon}><Users className="size-6" /><NavBadge n={friendRequests} /></span>Bạn bè
        </button>
      </div>
    </nav>
  );
}

/* ---------- Nhắc xác minh email (tài khoản tự đăng ký chưa xác minh không dùng được AI) ---------- */
function VerifyBanner({ email, onToast }) {
  const [busy, setBusy] = useState(false);
  const resend = async () => {
    setBusy(true);
    try {
      await api.resendVerification();
      onToast("Đã gửi lại email xác minh.");
    } catch (e) {
      onToast(e.status === 429 ? "Bạn đã yêu cầu quá nhiều lần, thử lại sau." : e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div role="status" className="rounded-[1.75rem] bg-brand-500 p-4 text-sm text-black">
      <p className="font-black">Xác minh email để lưu quán</p>
      <p className="mt-0.5 font-medium">Đã gửi link tới <b>{email}</b>.</p>
      <button onClick={resend} disabled={busy} className="mt-2 font-extrabold underline underline-offset-2 disabled:opacity-50">
        {busy ? "Đang gửi" : "Gửi lại"}
      </button>
    </div>
  );
}

/* ---------- Lời mời kết bạn từ link mời ---------- */
function InviteBanner({ inviter, onAccept, onDismiss, busy }) {
  return (
    <div role="status" className="card flex items-center gap-3 p-4 text-sm">
      <p className="min-w-0 flex-1 font-bold">{inviter.display_name || inviter.username} mời bạn kết bạn</p>
      <button onClick={onAccept} disabled={busy} className="rounded-full bg-ink px-4 py-2 text-xs font-extrabold text-canvas hover:opacity-85 disabled:opacity-50">Đồng ý</button>
      <button onClick={onDismiss} className="rounded-full px-2 py-2 text-xs font-semibold text-muted">Bỏ qua</button>
    </div>
  );
}

/* ---------- Tài khoản: thông tin, tải dữ liệu, xoá tài khoản ---------- */
function AccountSheet({ user, name, videos, friends, onFriends, onLogout, onAdmin, onDeleted, onError }) {
  const [visibility, setVisibility] = useState(null); // cài đặt riêng tư chung: friends | private
  useEffect(() => {
    api.privacy().then((r) => setVisibility(r.default_visibility)).catch(() => {});
  }, []);
  const changeVisibility = async (v) => {
    const prev = visibility;
    setVisibility(v);
    try {
      await api.setPrivacy(v);
    } catch (e) {
      setVisibility(prev);
      onError(e);
    }
  };
  const [confirming, setConfirming] = useState(false);
  const [password, setPassword] = useState("");
  const [eraseMessages, setEraseMessages] = useState(true);
  const [busy, setBusy] = useState(false);

  const remove = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.deleteAccount(password, eraseMessages);
      onDeleted();
    } catch (err) {
      onError(err);
    } finally {
      setBusy(false);
    }
  };

  const row = "flex w-full items-center gap-3 rounded-[1.5rem] bg-paper px-5 py-4 text-left font-bold transition hover:bg-line";
  return (
    <>
      <div className="flex items-center gap-4">
        <UserAvatar name={name} className="size-16" />
        <div className="min-w-0">
          <p className="truncate text-2xl font-black tracking-tight">{name}</p>
          <p className="truncate text-sm text-muted">@{user.username}{user.email_verified ? " (đã xác minh)" : ""}</p>
        </div>
      </div>

      <div className="mt-6 space-y-2">
        <button onClick={onFriends} className={row}>
          <Users className="size-5" /> <span className="flex-1">Bạn bè</span>
          {friends?.incoming > 0 && <span className="rounded-full bg-brand-500 px-2.5 py-0.5 text-xs font-extrabold text-white">{friends.incoming}</span>}
        </button>
        <label className={cx(row, "cursor-pointer hover:bg-paper")}>
          <Lock className="size-5" /> <span className="flex-1">Ai thấy sao của tôi</span>
          <select value={visibility || "friends"} disabled={!visibility} onChange={(e) => changeVisibility(e.target.value)}
            className="rounded-full bg-canvas px-3 py-1.5 text-sm font-bold">
            <option value="friends">Bạn bè</option>
            <option value="private">Chỉ mình tôi</option>
          </select>
        </label>
        {user.is_admin && (
          <button onClick={onAdmin} className={row}><ShieldCheck className="size-5" /> Quản trị</button>
        )}
        <a href="/me/export" download className={row}><Download className="size-5" /> Tải dữ liệu của tôi</a>
        <button onClick={onLogout} className={row}><LogOut className="size-5" /> Đăng xuất</button>
      </div>

      <div className="mt-8">
        {!confirming ? (
          <button onClick={() => setConfirming(true)} className="px-2 text-sm font-semibold text-muted hover:text-brand-700">
            Xoá tài khoản
          </button>
        ) : (
          <form onSubmit={remove} className="card space-y-3 p-4">
            <p className="text-sm font-semibold">Xoá vĩnh viễn tài khoản, video, quán, sao và nhận xét. Không hoàn tác được.</p>
            <label className="flex items-start gap-2 text-xs text-muted">
              <input type="checkbox" className="mt-0.5 accent-black" checked={eraseMessages} onChange={(e) => setEraseMessages(e.target.checked)} />
              Xoá luôn nội dung tin nhắn tôi đã gửi
            </label>
            <input className={field} type="password" placeholder="Nhập mật khẩu để xác nhận" autoComplete="current-password" autoFocus
              value={password} onChange={(e) => setPassword(e.target.value)} />
            <div className="flex gap-2">
              <button type="button" onClick={() => { setConfirming(false); setPassword(""); }}
                className="flex-1 rounded-full bg-canvas py-3 text-sm font-extrabold">Huỷ</button>
              <button disabled={!password || busy}
                className="flex flex-1 items-center justify-center gap-2 rounded-full bg-brand-600 py-3 text-sm font-extrabold text-white disabled:opacity-40">
                {busy && <Loader2 className="size-4 animate-spin" />} Xoá
              </button>
            </div>
          </form>
        )}
        <p className="mt-6 px-2 text-xs text-muted">
          <a href="/terms.html" target="_blank" rel="noreferrer" className="hover:underline">Điều khoản</a>
          <span className="mx-2">/</span>
          <a href="/privacy.html" target="_blank" rel="noreferrer" className="hover:underline">Quyền riêng tư</a>
        </p>
      </div>
    </>
  );
}

const PANE_TITLE = { account: "Tài khoản", friends: "Bạn bè", discover: "Khám phá", chat: "Trò chuyện", lists: "Danh sách", admin: "Quản trị" };

/* ---------- App ---------- */
export default function App() {
  const [user, setUser] = useState(undefined); // undefined = đang kiểm tra phiên, null = chưa đăng nhập
  const [items, setItems] = useState([]); // video đã lưu (kể cả đang xử lý)
  const [rawPlaces, setRawPlaces] = useState([]); // quán đã lưu, đã gộp qua các video (GET /me/places)
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");
  const [toastLink, setToastLink] = useState(null); // { msg, href, label }: nút mở link (vd. quán trong Google Maps), chỉ hiện khi toast đang đúng là `msg`
  const [convo, setConvo] = useState(null); // {q, loading, results, relaxed, error}
  const [filter, setFilter] = useState(null); // nhãn loại quán đang lọc, null = tất cả
  const [sheet, setSheet] = useState(null); // "add" | "account" | "admin" | null
  const [authLink, setAuthLink] = useState(() => readAuthLink(window.location.search)); // link trong email
  const [notice, setNotice] = useState(""); // thông báo hiện ở màn hình đăng nhập
  const [inviteCode, setInviteCode] = useState(null); // mã từ link /?invite=...
  const [inviter, setInviter] = useState(null); // ai đã mời (từ GET /invite/{mã})
  const [friendsSummary, setFriendsSummary] = useState({ friends: 0, incoming: 0 });
  const [chatUnread, setChatUnread] = useState(0); // tổng tin chưa đọc (huy hiệu trên nút Trò chuyện)
  const [chatOpenId, setChatOpenId] = useState(null); // mở thẳng một cuộc trò chuyện (vd: vừa vào nhóm bằng link)
  const [joinCode, setJoinCode] = useState(() => parseGroupPath(window.location.pathname)); // /g/<mã>: link mời vào nhóm
  const [myLists, setMyLists] = useState([]); // danh sách của tôi (kèm id các quán bên trong)
  const [sharePath] = useState(() => parseSharePath(window.location.pathname)); // /l/<mã> hoặc /p/<mã>
  const [wantLogin, setWantLogin] = useState(false); // người xem link bấm "Đăng nhập" để lưu quán
  const [listsOpenId, setListsOpenId] = useState(null); // mở thẳng một danh sách khi vừa tạo
  const [flash, setFlash] = useState(null); // key thẻ vừa được chọn từ dải "Mới lưu"
  const [addTab, setAddTab] = useState("link"); // tờ "Lưu quán mới": "link" (video / Google Maps) | "here" (tại chỗ)
  const [incoming, setIncoming] = useState(() => readShareTarget(window.location.pathname, window.location.search)); // nội dung "Chia sẻ" từ Android
  const placeIdsRef = useRef(new Set()); // id các quán đang hiện, để nhận ra quán mới khi video xử lý xong
  const askRef = useRef(null);
  const tilesRef = useRef(null);
  const sheetTopRef = useRef(null);
  const listRef = useRef(null); // desktop: cột danh sách tự cuộn (điện thoại cuộn cả trang)
  const desktop = useDesktop();
  const wide = useWide();
  const [focus, setFocus] = useState(null); // desktop: { key, n } quán để bản đồ bay tới
  const [adding, setAdding] = useState(false); // desktop: hộp thoại "Thêm quán" mở chồng lên panel đang xem (không làm mất panel)
  const closeAdd = () => { setAdding(false); setSheet((s) => (s === "add" ? null : s)); };

  const handleErr = useCallback((e) => {
    if (e instanceof ApiError && e.status === 401) setUser(null);
    else setToast(e instanceof ApiError && e.status === 429 ? e.message || "Gửi quá nhanh, thử lại sau 1 phút." : e.message || "Có lỗi xảy ra");
  }, []);

  useEffect(() => {
    api.me().then(setUser).catch(() => setUser(null));
  }, []);

  // Bấm link xác minh trong email: xác minh rồi bỏ token khỏi thanh địa chỉ. Link đặt lại mật khẩu thì hiện form (bên dưới).
  useEffect(() => {
    if (!authLink) return;
    window.history.replaceState(null, "", withoutAuthParams(window.location.pathname, window.location.search));
    if (authLink.kind === "invite") {
      setInviteCode(authLink.token);
      setAuthLink(null);
      return;
    }
    if (authLink.kind !== "verify") return;
    setAuthLink(null);
    api.verify(authLink.token)
      .then(() => {
        setNotice("Đã xác minh email. Hãy đăng nhập để bắt đầu lưu quán.");
        setToast("Đã xác minh email. Cảm ơn bạn!");
        return api.me().then(setUser).catch(() => {});
      })
      .catch((e) => {
        setNotice(e.message);
        setToast(e.message);
      });
  }, [authLink]);

  // Ai đã gửi link mời (công khai: người chưa đăng nhập cũng thấy tên người mời)
  useEffect(() => {
    if (!inviteCode) return setInviter(null);
    api.inviteInfo(inviteCode).then(setInviter).catch(() => {
      setInviteCode(null);
      setNotice("Link mời không hợp lệ hoặc đã bị đổi.");
    });
  }, [inviteCode]);

  const loadLists = useCallback(() => api.lists().then(setMyLists).catch(() => {}), []);

  // Một kết nối SSE cho cả app; mỗi tin mới thì cập nhật huy hiệu chưa đọc (gộp lại để không gọi liên tục)
  const loadChatSummary = useCallback(() => api.chatSummary().then((r) => setChatUnread(r.unread)).catch(() => {}), []);
  useEffect(() => {
    if (!user) return;
    loadChatSummary();
    const stop = startChatStream();
    let timer;
    const off = onChatEvent((ev) => {
      if (ev.type === "message" || ev.type === "resync" || ev.type === "conversation_updated") {
        clearTimeout(timer);
        timer = setTimeout(loadChatSummary, 400);
      }
    });
    return () => {
      stop();
      off();
      clearTimeout(timer);
    };
  }, [user, loadChatSummary]);

  const loadFriendsSummary = useCallback(() => api.friendsSummary().then(setFriendsSummary).catch(() => {}), []);
  useEffect(() => {
    if (!user) return;
    loadFriendsSummary();
    const t = setInterval(() => !document.hidden && loadFriendsSummary(), 60000); // lời mời mới hiện dần, không cần realtime
    return () => clearInterval(t);
  }, [user, loadFriendsSummary]);

  const loadLibrary = useCallback(
    () => Promise.all([api.library(200), api.places(), api.lists()])
      .then(([xs, ps, ls]) => { setItems(xs); setRawPlaces(ps); setMyLists(ls); setLoaded(true); return { items: xs, places: ps }; })
      .catch(handleErr),
    [handleErr],
  );

  useEffect(() => {
    if (user) loadLibrary();
    else {
      setItems([]);
      setRawPlaces([]);
      setMyLists([]);
      setLoaded(false);
    }
  }, [user, loadLibrary]);

  // Còn video đang xử lý thì hỏi tiến độ (giãn dần 2s → 5s); video nào xong mới tải lại cả danh sách.
  // Vòng lặp tự hẹn lần sau kể cả khi lỗi mạng, nên không bị đứng giữa chừng.
  const activeIds = items.filter((it) => ACTIVE.has(it.job?.status)).map((it) => it.job.id).sort().join();
  useEffect(() => {
    if (!user || !activeIds) return;
    const ids = activeIds.split(",");
    let stop = false;
    let delay = 2000;
    let timer;
    const tick = async () => {
      if (!document.hidden) {
        try {
          const now = new Map((await api.progress()).map((j) => [j.id, j]));
          if (stop) return;
          if (ids.some((id) => !now.has(id))) {
            const before = placeIdsRef.current;
            const lib = await loadLibrary();
            if (stop || !lib) return;
            // Video vừa xong: báo kết quả và làm nổi quán mới (hoặc nói rõ video nào lỗi)
            const fresh = lib.places.filter((p) => !before.has(p.id));
            const failedNow = lib.items.filter((it) => ids.includes(it.job?.id) && FAILED.has(it.job.status));
            if (fresh.length) {
              setToast(fresh.length === 1 ? `Đã lưu quán: ${fresh[0].place.name || "chưa rõ tên"}` : `Đã lưu ${fresh.length} quán mới từ video.`);
              setFlash(`p${fresh[0].id}`);
              setTimeout(() => document.getElementById(`place-p${fresh[0].id}`)?.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "center" }), 120);
            } else if (failedNow.length) setToast("Không xử lý được video. Xem lý do ở thẻ video và bấm Thử lại.");
          } else
            setItems((xs) => xs.map((it) => {
              const j = now.get(it.job?.id);
              return j ? { ...it, job: { ...it.job, ...j } } : it;
            }));
        } catch (e) {
          if (stop) return;
          if (e instanceof ApiError && e.status === 401) return setUser(null);
        }
        delay = Math.min(delay * 1.15, 5000);
      }
      if (!stop) timer = setTimeout(tick, delay);
    };
    timer = setTimeout(tick, delay);
    return () => {
      stop = true;
      clearTimeout(timer);
    };
  }, [user, activeIds, loadLibrary]);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => { setToast(""); setToastLink(null); }, toastLink?.msg === toast ? 15000 : 4000);
    return () => clearTimeout(t);
  }, [toast]);

  useEffect(() => {
    if (!flash) return;
    const t = setTimeout(() => setFlash(null), 2200);
    return () => clearTimeout(t);
  }, [flash]);

  useEffect(() => { placeIdsRef.current = new Set(rawPlaces.map((p) => p.id)); }, [rawPlaces]);

  // Quán đã lưu (một quán xuất hiện ở nhiều video chỉ là một thẻ) + video chưa ra quán
  const places = useMemo(() => toEntries(rawPlaces), [rawPlaces]);
  const pending = useMemo(() => pendingItems(items, ACTIVE), [items]);

  // Đếm theo loại quán để làm ô danh mục
  const cats = useMemo(() => {
    const m = new Map();
    for (const e of places) {
      const c = catOf(e.place);
      if (c) m.set(c.label, { ...c, n: (m.get(c.label)?.n || 0) + 1 });
    }
    return [...m.values()].sort((a, b) => b.n - a.n);
  }, [places]);
  const shown = filter ? places.filter((e) => catOf(e.place)?.label === filter) : places;

  // Thêm một quán không có video (tại chỗ hoặc từ link Maps): lưu xong tải lại thư viện, báo và làm nổi quán mới
  const addPlace = async (call) => {
    setBusy(true);
    try {
      const entry = await call();
      closeAdd();
      setConvo(null);
      setFilter(null);
      await loadLibrary();
      setToast(`Đã lưu quán: ${entry.place.name}`);
      setFlash(`p${entry.id}`);
      setTimeout(() => document.getElementById(`place-p${entry.id}`)?.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "center" }), 150);
      return true;
    } catch (e) {
      if (e.extra?.place_name) {   // link chỉ có tên quán: mở Google Maps theo tên để người dùng bấm Chia sẻ lấy link có toạ độ
        setToastLink({ msg: e.message, href: mapsUrl({ name: e.extra.place_name }), label: "Mở trong Google Maps" });
        setToast(e.message);
      } else handleErr(e);
      return false;
    } finally {
      setBusy(false);
    }
  };

  const submit = async (url) => {
    if (readInput(url).kind === "maps") return addPlace(() => api.addPlaceFromMapsLink(url));
    setBusy(true);
    try {
      const { cached, processing } = await api.extract(url);
      setToast(cached && !processing ? "Video này đã có trong danh sách." : "Đang xử lý video, quán sẽ hiện ngay khi xong.");
      closeAdd();
      setConvo(null); // đóng kết quả tìm kiếm để thấy video đang xử lý
      goTop();
      await loadLibrary();
      return true;
    } catch (e) {
      handleErr(e);
      return false;
    } finally {
      setBusy(false);
    }
  };

  // Mở từ "Chia sẻ" của Android: bỏ ?title&text&url khỏi thanh địa chỉ (tải lại trang không lưu lần nữa),
  // rồi lưu link ngay khi đã đăng nhập (chưa đăng nhập thì nhắc, nội dung được giữ lại trong lúc đăng nhập).
  useEffect(() => {
    if (incoming !== null) window.history.replaceState(null, "", "/");
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (incoming === null || user === undefined) return;
    if (!user) return setNotice("Đăng nhập để lưu quán từ link bạn vừa chia sẻ.");
    setIncoming(null);
    setNotice("");
    const link = readInput(incoming);
    if (link.kind === "video") submit(link.url);
    else setToast(link.kind === "other" ? "MealMeal chỉ lưu được link TikTok, YouTube, Facebook." : "Không thấy link video trong nội dung chia sẻ.");
  }, [user, incoming]); // eslint-disable-line react-hooks/exhaustive-deps

  const ask = async (q) => {
    setConvo({ q, loading: true, results: [], relaxed: [] });
    // Chỉ cuộn khi kết quả nằm quá thấp (điện thoại)
    const top = sheetTopRef.current?.getBoundingClientRect().top ?? 0;
    if (!desktop && top > window.innerHeight * 0.6) {
      sheetTopRef.current.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" });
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

  const entryFor = (r) => entryForResult(places, r.job_id, r.index, r.user_place_id);

  // Xoá một video: các quán chỉ có trong video đó cũng biến mất, nên tải lại cả hai danh sách
  const remove = async (it) => {
    try {
      await api.remove(it.id);
      setItems((xs) => xs.filter((x) => x.id !== it.id));
      await loadLibrary();
    } catch (e) {
      handleErr(e);
    }
  };

  // Xác nhận quán / chọn lại chi nhánh / sửa tay / bỏ lựa chọn. Server trả quán đã cập nhật: thay thẳng vào danh sách.
  const fixPlace = async (entry, kind, arg) => {
    try {
      const upd = kind === "pick" ? await api.correctPlace(entry.id, { candidate_index: arg })
        : kind === "manual" ? await api.correctPlace(entry.id, arg)
        : kind === "confirm" ? await api.confirmPlace(entry.id)
        : await api.clearCorrection(entry.id);
      setRawPlaces((ps) => ps.map((p) => (p.id === entry.id ? upd : p)));
      setToast(kind === "clear" ? "Đã quay về kết quả của AI." : kind === "confirm" ? "Đã xác nhận quán." : "Đã cập nhật quán.");
      return true;
    } catch (e) {
      handleErr(e);
      return false;
    }
  };

  // Đổi mức hiển thị một quán rồi tải lại để thấy mức đang áp dụng
  const setVisibility = async (entry, visibility) => {
    try {
      await api.setVisibility(entry.id, visibility);
      await loadLibrary();
    } catch (e) {
      handleErr(e);
    }
  };

  const acceptInvite = async () => {
    try {
      const who = await api.acceptInvite(inviteCode);
      setToast(`Đã kết bạn với ${who.display_name || who.username}.`);
      setInviteCode(null);
      loadFriendsSummary();
      loadLibrary();
    } catch (e) {
      setInviteCode(null);
      handleErr(e);
    }
  };

  const unsave = async (entry) => {
    try {
      await api.unsavePlace(entry.id);
      setRawPlaces((ps) => withoutPlace(ps, entry.id));
      setToast("Đã bỏ lưu quán.");
    } catch (e) {
      handleErr(e);
    }
  };

  // Cập nhật sao ngay trên giao diện, lỗi thì tải lại để về đúng trạng thái trên server
  const rate = async (entry, stars, comment) => {
    setRawPlaces((ps) => withRating(ps, entry.id, stars, comment));
    try {
      if (stars) await api.ratePlace(entry.id, stars, comment);
      else await api.clearRating(entry.id);
    } catch (e) {
      handleErr(e);
      loadLibrary();
    }
  };

  const logout = async () => {
    await api.logout().catch(() => {});
    setSheet(null);
    setUser(null);
  };

  // Từ ghim trên bản đồ: làm nổi thẻ quán đó và cuộn tới. Điện thoại: đóng bản đồ; desktop: bản đồ vẫn mở bên cạnh.
  const openFromMap = useCallback((key) => {
    if (!desktop) setSheet(null);
    setConvo(null);
    setFilter(null);
    setFlash(key);
    setTimeout(() => document.getElementById(`place-${key}`)?.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "center" }), 120);
  }, [desktop]);

  const focusPlace = useCallback((key) => setFocus((f) => ({ key, n: (f?.n || 0) + 1 })), []);
  function goTop() {
    (desktop ? listRef.current : window)?.scrollTo({ top: 0, behavior: reducedMotion() ? "auto" : "smooth" });
  }
  if (user === undefined)
    return (
      <div className="grid min-h-screen place-items-center bg-canvas">
        <Loader2 className="size-7 animate-spin text-ink" />
      </div>
    );

  if (authLink?.kind === "reset")
    return (
      <ResetForm
        token={authLink.token}
        onDone={(changed) => {
          setAuthLink(null);
          setNotice(changed ? "Đã đặt mật khẩu mới. Hãy đăng nhập lại." : "");
          setUser(null);
        }}
      />
    );

  const leaveShare = () => {
    window.history.pushState(null, "", "/");
    window.location.reload(); // về trang chính, tải lại trạng thái sạch
  };

  if (joinCode && !(wantLogin && !user))
    return (
      <JoinPage
        code={joinCode}
        user={user}
        onLogin={() => setWantLogin(true)}
        onHome={leaveShare}
        onJoined={(id) => {
          window.history.pushState(null, "", "/");
          setJoinCode(null);
          setChatOpenId(id);
          setSheet("chat");
          loadChatSummary();
        }}
      />
    );

  if (sharePath && !(wantLogin && !user))
    return (
      <SharedPage
        kind={sharePath.kind}
        token={sharePath.token}
        user={user}
        onLogin={() => setWantLogin(true)}
        onHome={leaveShare}
        onSaved={loadLibrary}
        onToast={setToast}
      />
    );

  if (!user)
    return (
      <LoginForm
        onLogin={(u, opts) => {
          setNotice("");
          setWantLogin(false);
          if (opts?.invited) setInviteCode(null); // đăng ký qua link mời: server đã kết bạn rồi
          setUser(u);
        }}
        notice={notice}
        invite={inviter && inviteCode ? { ...inviter, code: inviteCode } : null}
      />
    );

  const empty = loaded && items.length === 0;
  const name = user.display_name || user.username;

  const openLists = (id = null) => { setListsOpenId(id); setSheet("lists"); };
  const cardProps = { onRemove: remove, onUnsave: unsave, onRate: rate, onVisibility: setVisibility, onFix: fixPlace, lists: myLists, onListsChanged: loadLists, onCreateList: () => openLists(), onToast: setToast, onFocus: desktop ? focusPlace : undefined };

  const askBox = items.length > 0 && <AskForm onAsk={ask} onSave={submit} busy={convo?.loading} saving={busy} inputRef={askRef} />;

  // Nội dung danh sách quán: dùng chung cho điện thoại (cả trang) và desktop (cột trái)
  const mainList = (
    <main ref={sheetTopRef} className="mt-4 space-y-3">
      {user.source === "signup" && !user.email_verified && <VerifyBanner email={user.email} onToast={setToast} />}
      {inviter && inviteCode && <InviteBanner inviter={inviter} onAccept={acceptInvite} onDismiss={() => setInviteCode(null)} />}

      {convo && (
        <Answer
          convo={convo}
          onClose={() => setConvo(null)}
          renderPlace={(r) => {
            const e = entryFor(r);
            return e && <div key={e.key}><PlaceCard entry={e} {...cardProps} reason={r.reason} relaxed={r.relaxed} /></div>;
          }}
        />
      )}

      {pending.length > 0 && (
        <div className="space-y-2.5">{pending.map((it) => <PendingCard key={it.id} item={it} onRemove={remove} onRetry={FAILED.has(it.job?.status) ? (x) => submit(x.url) : undefined} />)}</div>
      )}

      {!convo && places.length > 0 && (
        <div ref={tilesRef} className="scroll-mt-4">
          <FilterPills cats={cats} total={places.length} filter={filter} onPick={setFilter}
            lists={myLists} onOpenList={openLists} onNewList={() => openLists()} />
        </div>
      )}

      {!convo && shown.length > 0 && (
        <div className="space-y-2.5">
          {shown.map((e) => <PlaceCard key={e.key} entry={e} {...cardProps} highlight={flash === e.key} />)}
        </div>
      )}

      {empty && (
        <div className="py-14 text-center">
          <CatArt pose="eating" className="mx-auto h-32 w-auto" />
          <p className="mt-5 text-2xl font-black tracking-tight">Chưa có quán nào</p>
          <button onClick={() => (desktop ? setAdding(true) : setSheet("add"))}
            className="mt-5 inline-flex items-center gap-2 rounded-full bg-ink px-6 py-3.5 font-extrabold text-canvas hover:opacity-85">
            <Plus className="size-5" strokeWidth={3} /> Thêm quán
          </button>
        </div>
      )}
    </main>
  );

  // Nội dung các panel: dùng chung cho tờ trượt (điện thoại) và vùng làm việc (desktop, `split` = chat 2 ô)
  const panelBody = (id, split = false) => {
    switch (id) {
      case "account":
        return (
          <AccountSheet
            user={user}
            name={name}
            videos={items.length}
            friends={friendsSummary}
            onFriends={() => setSheet("friends")}
            onLogout={logout}
            onAdmin={() => setSheet("admin")}
            onError={handleErr}
            onDeleted={() => {
              setSheet(null);
              setNotice("Tài khoản của bạn đã được xoá cùng toàn bộ dữ liệu.");
              setUser(null);
            }}
          />
        );
      case "friends":
        return <FriendsPanel onToast={setToast} onSaved={loadLibrary} onChanged={() => { loadFriendsSummary(); loadLibrary(); }}
          onOpenChat={(id) => { setChatOpenId(id); setSheet("chat"); loadChatSummary(); }} />;
      case "discover":
        return <DiscoverPanel onToast={setToast} onSaved={loadLibrary} onOpenFriends={() => setSheet("friends")} />;
      case "chat":
        return (
          <ChatPanel split={split} meId={user.id} places={places} initialId={chatOpenId} onToast={setToast} onUnread={setChatUnread}
            onLibraryChanged={loadLibrary} onClose={() => { setSheet(null); loadChatSummary(); }} />
        );
      case "lists":
        return <ListsPanel places={places} initialId={listsOpenId} onToast={setToast} onChanged={loadLists} />;
      case "admin":
        return user.is_admin ? <AdminPanel meId={user.id} onToast={setToast} /> : null;
      default:
        return null;
    }
  };

  const addSheet = (
    <Sheet compact open={sheet === "add" || adding} onClose={closeAdd} title="Thêm quán">
      <div role="tablist" aria-label="Cách thêm quán" className="mb-4 grid grid-cols-2 gap-1 rounded-full bg-paper p-1 text-sm font-bold">
        {[["link", "Dán link"], ["here", "Tại chỗ"]].map(([k, label]) => (
          <button key={k} role="tab" aria-selected={addTab === k} onClick={() => setAddTab(k)}
            className={cx("rounded-full py-2.5 transition", addTab === k ? "bg-ink text-canvas" : "text-muted")}>
            {label}
          </button>
        ))}
      </div>
      {addTab === "link" ? (
        <UrlForm onSubmit={submit} busy={busy} />
      ) : (
        <AddLocal busy={busy} onSubmit={(data) => addPlace(() => api.addManualPlace(data))} />
      )}
    </Sheet>
  );

  const action = toastLink?.msg === toast ? toastLink : null;
  const toastEl = toast && (
    <div role="status" className={cx("fixed inset-x-4 bottom-24 z-[60] mx-auto w-fit max-w-md bg-ink px-5 py-3 text-sm font-bold text-canvas lg:bottom-8", action ? "rounded-3xl" : "rounded-full")}>
      {toast}
      {action && (
        <a href={action.href} target="_blank" rel="noreferrer"
          className="mt-2 flex items-center justify-center gap-1.5 rounded-full bg-brand-500 px-4 py-2 font-extrabold text-black">
          <MapPin className="size-4" />{action.label}
        </a>
      )}
    </div>
  );

  /* ---------- Desktop (>= 1024px): thanh đen | danh sách | vùng làm việc (bản đồ hoặc một panel) ---------- */
  if (desktop) {
    const pane = sheet && sheet !== "add" && PANE_TITLE[sheet] && (sheet !== "admin" || user.is_admin) ? sheet : "map";
    const leavePane = () => {
      if (pane === "chat") loadChatSummary();
      if (pane === "lists") loadLists();
    };
    const closePane = () => { leavePane(); setSheet(null); };
    const pick = (key) => {
      if (key === "map" || key === pane) return closePane();
      leavePane();
      if (key === "chat") setChatOpenId(null);
      setSheet(key);
    };
    return (
      <div className="fixed inset-0 flex bg-canvas">
        <Rail logo={<TagGlyph />} active={pane} onPick={pick} onAdd={() => setAdding(true)} initial={name.slice(0, 1)}
          chatUnread={chatUnread} friendRequests={friendsSummary.incoming} />

        <div ref={listRef} className="w-[24rem] shrink-0 overflow-y-auto overscroll-contain border-r border-line px-5 pb-10 xl:w-[28rem] 2xl:w-[30rem]">
          <div className="sticky top-0 z-10 -mx-5 bg-canvas px-5 pb-1 pt-6">
            <h1 className="text-[1.7rem] font-black leading-none tracking-[-0.05em]">MealMeal</h1>
            {askBox && <div className="mt-4">{askBox}</div>}
          </div>
          {mainList}
        </div>

        <div className="min-w-0 flex-1 bg-backdrop p-3">
          <div className="h-full overflow-hidden rounded-[2rem] bg-canvas ring-1 ring-line">
            {pane === "map" ? (
              <div className="flex h-full flex-col">
                <Suspense fallback={<div className="grid flex-1 place-items-center"><Loader2 className="size-6 animate-spin text-ink" /></div>}>
                  <MapView className="" entries={places} focus={focus} autoLocate={false} onReload={loadLibrary} onToast={setToast} onOpenEntry={openFromMap} />
                </Suspense>
              </div>
            ) : (
              <Pane title={PANE_TITLE[pane]} onClose={closePane} bare={pane === "chat"} flush={pane === "chat"}>
                {pane === "chat" && !wide ? <div className="flex min-h-0 flex-1 flex-col px-6">{panelBody(pane, false)}</div> : panelBody(pane, wide)}
              </Pane>
            )}
          </div>
        </div>

        {addSheet}
        {toastEl}
      </div>
    );
  }

  /* ---------- Điện thoại / tablet: một cột, mỗi panel là một tờ toàn màn hình ---------- */
  return (
    <div className="min-h-screen bg-canvas md:bg-backdrop md:py-5">
      <div className="mx-auto max-w-xl bg-canvas px-4 pb-36 md:min-h-[calc(100vh-2.5rem)] md:rounded-[2.25rem] md:shadow-[0_24px_60px_-32px_rgba(0,0,0,0.45)] md:ring-1 md:ring-line">
        <header className="flex items-center gap-2 pt-5">
          <Wordmark className="flex-1 text-[1.7rem]" />
          <button onClick={() => setSheet("discover")} aria-label="Khám phá" className="grid size-11 place-items-center rounded-full bg-paper">
            <Compass className="size-5" />
          </button>
          <button onClick={() => setSheet("account")} aria-label="Tài khoản"
            className="grid size-11 place-items-center rounded-full bg-ink text-base font-extrabold uppercase text-canvas">
            {name.slice(0, 1)}
          </button>
        </header>

        {askBox && <div className="mt-4">{askBox}</div>}

        {mainList}
      </div>

      <BottomNav
        chatUnread={chatUnread}
        friendRequests={friendsSummary.incoming}
        onHome={() => { setConvo(null); setFilter(null); goTop(); }}
        onMap={() => setSheet("map")}
        onAdd={() => setSheet("add")}
        onChat={() => { setChatOpenId(null); setSheet("chat"); }}
        onFriends={() => setSheet("friends")}
      />

      {addSheet}

      <Sheet flush open={sheet === "map"} onClose={() => setSheet(null)} title="Bản đồ">
        {sheet === "map" && (
          <Suspense fallback={<div className="grid flex-1 place-items-center"><Loader2 className="size-6 animate-spin text-ink" /></div>}>
            <MapView entries={places} onReload={loadLibrary} onToast={setToast} onOpenEntry={openFromMap} />
          </Suspense>
        )}
      </Sheet>

      <Sheet open={sheet === "account"} onClose={() => setSheet(null)} title="Tài khoản">
        {sheet === "account" && panelBody("account")}
      </Sheet>

      <Sheet open={sheet === "friends"} onClose={() => setSheet(null)} title="Bạn bè">
        {sheet === "friends" && panelBody("friends")}
      </Sheet>

      <Sheet open={sheet === "discover"} onClose={() => setSheet(null)} title="Khám phá">
        {sheet === "discover" && panelBody("discover")}
      </Sheet>

      <Sheet flush bare open={sheet === "chat"} onClose={() => { setSheet(null); loadChatSummary(); }} title="Trò chuyện">
        {sheet === "chat" && panelBody("chat")}
      </Sheet>

      <Sheet open={sheet === "lists"} onClose={() => { setSheet(null); loadLists(); }} title="Danh sách">
        {sheet === "lists" && panelBody("lists")}
      </Sheet>

      {user.is_admin && (
        <Sheet open={sheet === "admin"} onClose={() => setSheet(null)} title="Quản trị">
          {sheet === "admin" && panelBody("admin")}
        </Sheet>
      )}

      {toastEl}
    </div>
  );
}
