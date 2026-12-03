import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowUpRight, ChevronDown, ChevronLeft, Clipboard, Link2, Loader2, LogOut, MapPin, Plus, Search, Sparkles, Compass,
  Download, Lock, MessageCircle, ShieldCheck, Star, Trash2, Users, UtensilsCrossed, X, House, UserRound, RotateCw, Pencil, Map as MapIcon,
} from "lucide-react";
import { api, ApiError } from "./api.js";
import { FOOD_KINDS, FoodIcon } from "./FoodIcons.jsx";
import { CatBusy, Icon, Mark } from "./Logo.jsx";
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

/* ---------- Hình khối và minh hoạ cho phần đầu màu cam ---------- */
function HeaderArt({ bowlAt = "bottom", dots = true }) {
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
      <svg viewBox="0 0 400 260" preserveAspectRatio="xMaxYMin slice" className="absolute inset-0 size-full">
        <defs>
          <pattern id="dots" width="14" height="14" patternUnits="userSpaceOnUse">
            <circle cx="3" cy="3" r="2" fill="#fff" opacity=".55" />
          </pattern>
        </defs>
        <path d="M250 0 C 270 50, 330 40, 360 80 C 385 112, 400 100, 400 100 L400 0Z" fill="#FFD36B" opacity=".45" />
        <path d="M0 150 C 40 120, 90 150, 120 190 C 140 220, 60 270, 0 240Z" fill="#FFE0A3" opacity=".3" />
        <circle cx="318" cy="150" r="64" fill="#FFA95E" opacity=".45" />
        {dots && <rect x="168" y="14" width="56" height="28" fill="url(#dots)" />}
      </svg>
      {/* Bát phở bốc khói */}
      <svg viewBox="0 0 160 130" className={bowlAt === "top" ? "absolute right-3 top-14 w-28 sm:w-32" : "absolute -bottom-1 right-3 w-36 sm:w-44"}>
        <g fill="none" stroke="#fff" strokeLinecap="round" strokeWidth="4" opacity=".8">
          <path d="M55 30 C 45 20, 65 14, 55 4" />
          <path d="M80 34 C 70 22, 92 16, 82 4" />
          <path d="M105 30 C 95 20, 115 14, 105 4" />
        </g>
        <line x1="104" y1="38" x2="146" y2="6" stroke="#8a4b12" strokeWidth="4" strokeLinecap="round" />
        <line x1="116" y1="44" x2="156" y2="16" stroke="#a8601a" strokeWidth="4" strokeLinecap="round" />
        <path d="M18 62 H142 A62 56 0 0 1 18 62Z" fill="#fff" />
        <path d="M30 100 H130 L124 118 H36Z" fill="#FFE3B3" />
        <ellipse cx="80" cy="62" rx="62" ry="11" fill="#FFE3B3" />
        <g fill="none" stroke="#FFC93C" strokeWidth="4.5" strokeLinecap="round">
          <path d="M34 58 q8 -9 16 0 t16 0 t16 0 t16 0 t16 0" />
          <path d="M40 66 q8 -8 16 0 t16 0 t16 0 t16 0" />
        </g>
        <circle cx="58" cy="54" r="8" fill="#fff" />
        <circle cx="58" cy="54" r="4" fill="#FF9F1C" />
        <circle cx="96" cy="52" r="3.4" fill="#5BB450" />
        <circle cx="108" cy="58" r="3" fill="#5BB450" />
        <circle cx="86" cy="60" r="3" fill="#E5472B" />
      </svg>
    </div>
  );
}

const field =
  "w-full rounded-2xl border border-orange-100 bg-orange-50/60 px-4 py-3.5 outline-none transition focus:border-brand-500 focus:bg-white focus:ring-4 focus:ring-brand-500/15 dark:border-stone-700 dark:bg-stone-900 dark:focus:bg-stone-950";

/* ---------- Khung chung của các màn hình đăng nhập ---------- */
function AuthShell({ children, footer }) {
  return (
    <div className="relative min-h-screen overflow-hidden bg-gradient-to-br from-[#ff9440] via-[#ff8a3d] to-[#ffb066]">
      <HeaderArt />
      <div className="relative mx-auto flex min-h-screen max-w-sm flex-col justify-center px-5 py-10">
        <div className="mb-8 flex flex-col items-center text-center text-white">
          {/* Logo lớn, có vòng sáng mờ phía sau để nổi trên nền cam */}
          <div className="logo-pop relative grid size-44 place-items-center">
            <span aria-hidden="true" className="absolute inset-0 rounded-full bg-white/10" />
            <span aria-hidden="true" className="absolute inset-5 rounded-full bg-white/15" />
            <div className="relative grid size-28 place-items-center rounded-[2rem] bg-white shadow-2xl shadow-orange-950/30">
              <Mark className="size-[4.75rem]" />
            </div>
          </div>
          <h1 className="mt-2 text-5xl font-extrabold leading-none tracking-tight drop-shadow-sm">MealMeal</h1>
          <p className="mt-2 text-lg font-semibold text-white/90">Hôm nay ăn gì?</p>
        </div>
        {children}
        {footer && <p className="mt-4 text-center text-sm text-white/85">{footer}</p>}
      </div>
    </div>
  );
}

const authBtn =
  "flex w-full items-center justify-center gap-2 rounded-full bg-brand-500 py-3.5 text-base font-bold text-white shadow-lg shadow-brand-500/30 transition hover:bg-brand-600 disabled:opacity-40 disabled:shadow-none";
const linkBtn = "font-semibold text-brand-600 hover:underline dark:text-brand-400";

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
        setInfo("Nếu email này có tài khoản, chúng tôi vừa gửi link đặt lại mật khẩu (hiệu lực 1 giờ).");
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
            <>Chưa có tài khoản? <button onClick={() => go("signup")} className="font-bold underline">Đăng ký</button></>
          ) : signupMode === "invite" ? "Hiện chỉ đăng ký được khi có link mời từ bạn bè." : "Chưa có tài khoản? Nhờ quản trị viên cấp cho bạn."
        ) : (
          <button onClick={() => go("login")} className="font-bold underline">← Quay lại đăng nhập</button>
        )
      }
    >
      <form onSubmit={submit} className="space-y-3 rounded-[2rem] bg-white p-6 shadow-2xl shadow-orange-900/20 dark:bg-stone-950">
        {invite && (
          <p className="rounded-xl bg-orange-50 p-2 text-center text-xs font-semibold text-brand-700 dark:bg-stone-900 dark:text-brand-400">
            {invite.display_name || invite.username} mời bạn tham gia MealMeal
          </p>
        )}
        {mode === "signup" && <p className="text-center text-sm font-bold">Tạo tài khoản</p>}
        {mode === "forgot" && <p className="text-center text-sm font-bold">Quên mật khẩu</p>}
        {(mode === "signup" || mode === "forgot") && (
          <input className={field} placeholder="Email" type="email" autoComplete="email" autoFocus
            value={f.email} onChange={set("email")} />
        )}
        {mode !== "forgot" && (
          <input className={field} placeholder={mode === "login" ? "Tên đăng nhập hoặc email" : "Username (để bạn bè tìm thấy bạn)"}
            autoFocus={mode === "login"} autoComplete="username" value={f.username} onChange={set("username")} />
        )}
        {mode !== "forgot" && (
          <input className={field} placeholder={mode === "signup" ? "Mật khẩu (tối thiểu 8 ký tự)" : "Mật khẩu"} type="password"
            autoComplete={mode === "signup" ? "new-password" : "current-password"} value={f.password} onChange={set("password")} />
        )}
        {mode === "signup" && (
          <label className="flex items-start gap-2 text-xs text-stone-600 dark:text-stone-300">
            <input type="checkbox" className="mt-0.5" checked={f.accept} onChange={set("accept")} />
            <span>
              Tôi đồng ý với <a href="/terms.html" target="_blank" rel="noreferrer" className={linkBtn}>Điều khoản sử dụng</a> và{" "}
              <a href="/privacy.html" target="_blank" rel="noreferrer" className={linkBtn}>Chính sách quyền riêng tư</a>.
            </span>
          </label>
        )}
        {info && <p role="status" className="text-sm font-medium text-emerald-700 dark:text-emerald-400">{info}</p>}
        {error && <p role="alert" className="text-sm font-medium text-rose-600">{error}</p>}
        <button disabled={!ready || busy} className={authBtn}>
          {busy && <Loader2 className="size-4 animate-spin" />}
          {mode === "login" ? "Đăng nhập" : mode === "signup" ? "Đăng ký" : "Gửi link đặt lại mật khẩu"}
        </button>
        {mode === "login" && (
          <p className="text-center text-xs"><button type="button" onClick={() => go("forgot")} className={linkBtn}>Quên mật khẩu?</button></p>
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
    <AuthShell footer={<button onClick={() => onDone(false)} className="font-bold underline">Về trang đăng nhập</button>}>
      <form onSubmit={submit} className="space-y-3 rounded-[2rem] bg-white p-6 shadow-2xl shadow-orange-900/20 dark:bg-stone-950">
        <p className="text-center text-sm font-bold">Đặt mật khẩu mới</p>
        <input className={field} placeholder="Mật khẩu mới (tối thiểu 8 ký tự)" type="password" autoComplete="new-password" autoFocus
          value={password} onChange={(e) => setPassword(e.target.value)} />
        {error && <p role="alert" className="text-sm font-medium text-rose-600">{error}</p>}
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
      <div className="flex items-center gap-1 rounded-2xl border border-orange-100 bg-orange-50/60 pl-4 pr-1.5 transition focus-within:border-brand-500 focus-within:bg-white focus-within:ring-4 focus-within:ring-brand-500/15 dark:border-stone-700 dark:bg-stone-900">
        <input
          autoFocus
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="Dán link TikTok, YouTube, Facebook, Google Maps…"
          aria-label="Link video"
          className="min-w-0 flex-1 bg-transparent py-3.5 outline-none placeholder:text-stone-400"
        />
        <button type="button" onClick={url ? () => setUrl("") : paste} title={url ? "Xoá" : "Dán"}
          className="rounded-xl p-2.5 text-stone-400 hover:text-brand-600">
          {url ? <X className="size-5" /> : <Clipboard className="size-5" />}
        </button>
      </div>
      <p aria-live="polite" className={cx("min-h-5 px-1 text-sm", link.kind === "other" ? "font-medium text-rose-600" : "text-stone-500")}>
        {(link.kind === "video" || link.kind === "maps") && `Link ${link.platform}${link.count > 1 ? `, có ${link.count} link, MealMeal lưu link đầu tiên` : ""}.`}
        {link.kind === "other" && "MealMeal chỉ lưu được link TikTok, YouTube, Facebook hoặc Google Maps (một quán). Bạn có thể dán link khác."}
        {link.kind === "ask" && url.trim() && "Chưa thấy link video trong đoạn này."}
      </p>
      <button
        disabled={!valid || busy}
        className="flex w-full items-center justify-center gap-2 rounded-full bg-brand-500 py-3.5 font-bold text-white shadow-lg shadow-brand-500/30 transition hover:bg-brand-600 disabled:opacity-40 disabled:shadow-none"
      >
        {busy ? <Loader2 className="size-5 animate-spin" /> : <Plus className="size-5" strokeWidth={3} />} Lưu quán
      </button>
    </form>
  );
}

/* ---------- Hỏi MealMeal: nằm trong phần đầu màu cam ----------
   Dán link video vào đây thì ô tự chuyển sang chế độ lưu (không gửi như câu hỏi). */
const EXAMPLES = ["cafe sân vườn giá rẻ", "quán ăn quận 1 dưới 50k", "món Nhật có máy lạnh"];

function AskForm({ onAsk, onSave, busy, saving, chips, inputRef }) {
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
        className="flex items-center gap-2 rounded-full bg-white py-1.5 pl-4 pr-1.5 shadow-lg shadow-orange-900/15 dark:bg-stone-950"
      >
        {isVideo ? <Link2 className="size-4 shrink-0 text-brand-500" /> : <Sparkles className="size-4 shrink-0 text-brand-500" />}
        <input
          ref={inputRef}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Hỏi quán hoặc dán link video…"
          aria-label="Hỏi MealMeal hoặc dán link video"
          className="min-w-0 flex-1 bg-transparent py-2 text-[0.95rem] text-stone-900 outline-none placeholder:text-stone-400 dark:text-stone-100"
        />
        {link.kind !== "ask" ? (
          <button type="button" onClick={() => setQ("")} title="Xoá link" aria-label="Xoá link"
            className="shrink-0 rounded-full p-1.5 text-stone-400 hover:text-brand-600">
            <X className="size-4" />
          </button>
        ) : !q && (
          <button type="button" onClick={pasteLink} title="Dán link từ clipboard" aria-label="Dán link từ clipboard"
            className="shrink-0 rounded-full p-1.5 text-stone-400 hover:text-brand-600">
            <Clipboard className="size-4" />
          </button>
        )}
        <button disabled={q.trim().length < 2 || working || link.kind === "other"} title={isVideo ? "Lưu quán" : "Tìm"}
          className={cx("flex h-10 shrink-0 items-center justify-center gap-1 rounded-full bg-brand-500 text-sm font-bold text-white transition hover:bg-brand-600 disabled:opacity-40",
            isVideo ? "px-4" : "w-10")}>
          {working ? <Loader2 className="size-4 animate-spin" /> : isVideo ? <Plus className="size-4" strokeWidth={3} /> : <Search className="size-4" />}
          {isVideo && "Lưu"}
        </button>
      </form>
      <p aria-live="polite" className={cx("px-4 text-sm font-semibold text-white [text-shadow:0_1px_6px_rgba(160,60,0,0.55)]", link.kind !== "ask" && "mt-2.5")}>
        {isVideo && `Đây là link ${link.platform}, bấm Lưu để thêm quán.`}
        {isVideo && link.count > 1 && ` Có ${link.count} link, MealMeal lưu link đầu tiên.`}
        {link.kind === "other" && "MealMeal chỉ lưu được link TikTok, YouTube, Facebook hoặc Google Maps (một quán)."}
      </p>
      {chips && link.kind === "ask" && (
        <div className="mt-3 flex flex-wrap gap-1.5">
          {EXAMPLES.map((e) => (
            <button key={e} type="button" onClick={() => send(e)} disabled={busy}
              className="rounded-full bg-white/75 px-3 py-1 text-xs font-semibold text-brand-700 transition hover:bg-white/95">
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
        <div className="max-w-[85%] rounded-2xl rounded-br-md bg-brand-500 px-4 py-2 text-sm font-medium text-white shadow-md shadow-brand-500/20">{convo.q}</div>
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
                    ? `Không có quán khớp hết, đây là ${convo.results.length} quán gần giống nhất (đã nới: ${convo.relaxed.join(", ")}):`
                    : `Mình tìm được ${convo.results.length} quán:`}
            </p>
            <button onClick={onClose} title="Đóng kết quả" className="shrink-0 rounded-full bg-stone-100 p-1.5 text-stone-500 hover:text-stone-900 dark:bg-stone-800 dark:hover:text-white">
              <X className="size-4" />
            </button>
          </div>
          {convo.results.length === 0 && !convo.error && (
            <div className="flex flex-wrap gap-1.5 px-1">
              {EXAMPLES.map((e) => (
                <button key={e} onClick={() => onExample(e)}
                  className="rounded-full bg-brand-50 px-3 py-1 text-xs font-medium text-brand-700 hover:bg-brand-100 dark:bg-brand-500/10 dark:text-brand-400">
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

/* ---------- Ảnh ---------- */
function Thumb({ src, seed, cat, className }) {
  const [broken, setBroken] = useState(false);
  const kind = cat ? cat.icon : FOOD_KINDS[hash(seed) % FOOD_KINDS.length];
  if (src && !broken)
    return (
      <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setBroken(true)}
        className={cx("object-cover", className)} />
    );
  return <div className={cx("grid place-items-center bg-[#f3ecd9] dark:bg-stone-800", className)}><FoodIcon kind={kind} className="size-14 drop-shadow-sm" /></div>;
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
      <div className="card relative overflow-hidden p-3.5 text-sm" role="status" aria-live="polite">
        <div className="absolute inset-x-0 top-0 h-0.5 shimmer" />
        <div className="flex items-end gap-2.5">
          <CatBusy className="size-20 shrink-0" />
          <div className="relative mb-2 min-w-0 flex-1 rounded-2xl rounded-bl-md bg-brand-50 px-3.5 py-2.5 dark:bg-stone-800">
            <span aria-hidden="true" className="absolute -left-1 bottom-2.5 size-3 rotate-45 bg-brand-50 dark:bg-stone-800" />
            <p className="font-bold leading-snug text-brand-700 dark:text-brand-400">
              Chờ xíu nha! MealMeal đang đi lấy thông tin review cho bạn
              <span aria-hidden="true" className="ml-0.5"><span className="wait-dot">.</span><span className="wait-dot">.</span><span className="wait-dot">.</span></span>
            </p>
            <p className="mt-1 text-xs text-stone-500">{STAGE_LABEL[j?.stage] || "Đang xử lý"} · {since(j.created_at).toFixed(0)}s</p>
          </div>
        </div>
        <a href={item.url} target="_blank" rel="noreferrer" className="mt-2 block truncate text-xs text-stone-400 hover:text-brand-600">
          {item.url}
        </a>
      </div>
    );

  return (
    <div className="card relative flex items-center gap-3 overflow-hidden p-3 text-sm">
      <div className="grid size-10 shrink-0 place-items-center rounded-xl bg-brand-50 dark:bg-stone-800">
        <X className="size-4 text-stone-400" />
      </div>
      <div className="min-w-0 flex-1">
        <p className="font-medium text-stone-500">
          {failed ? "Không xử lý được video này" : "Không tìm thấy quán trong video"}
        </p>
        {!active && j?.error_message && (
          <p className="mt-0.5 text-xs leading-snug text-stone-500">{j.error_message}</p>
        )}
        <a href={item.url} target="_blank" rel="noreferrer" className="block truncate text-xs text-stone-400 hover:text-brand-600">
          {item.url}
        </a>
      </div>
      {!active && (
        <div className="flex shrink-0 items-center gap-1">
          {onRetry && (
            <button
              disabled={retrying}
              onClick={async () => { setRetrying(true); try { await onRetry(item); } finally { setRetrying(false); } }}
              title="Thử lại với link này"
              className="flex items-center gap-1 rounded-full bg-brand-50 px-3 py-1.5 text-xs font-bold text-brand-700 hover:bg-brand-100 disabled:opacity-50 dark:bg-brand-500/10 dark:text-brand-400"
            >
              {retrying ? <Loader2 className="size-3.5 animate-spin" /> : <RotateCw className="size-3.5" />} Thử lại
            </button>
          )}
          <button onClick={() => onRemove(item)} title="Xoá" className="rounded-lg p-1.5 text-stone-400 hover:text-rose-600">
            <Trash2 className="size-4" />
          </button>
        </div>
      )}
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
    <div className="mt-2.5">
      <div className="flex items-center gap-1">
        <div role="group" aria-label="Chấm sao" className="flex">
          {[1, 2, 3, 4, 5].map((n) => (
            <button key={n} onClick={() => pick(n)} aria-label={`${n} sao`} aria-pressed={n <= (stars || 0)}
              className="-m-0.5 p-1 text-stone-300 transition active:scale-90 aria-pressed:text-amber-400 dark:text-stone-600 dark:aria-pressed:text-amber-400">
              <Star className="size-5" fill={n <= (stars || 0) ? "currentColor" : "none"} />
            </button>
          ))}
        </div>
        {stars ? (
          <>
            <span className="ml-1 text-xs font-semibold text-amber-600 dark:text-amber-400">{ratingLabel(stars)}</span>
            {!editing && (
              <button onClick={() => { setText(comment || ""); setEditing(true); }}
                className="ml-auto text-xs font-semibold text-brand-600 hover:underline dark:text-brand-400">
                {comment ? "Sửa nhận xét" : "Thêm nhận xét"}
              </button>
            )}
          </>
        ) : (
          <span className="ml-1 text-xs text-stone-400">Chấm sao quán này</span>
        )}
      </div>
      {stars && comment && !editing && <p className="mt-1 text-sm italic text-stone-600 dark:text-stone-300">“{comment}”</p>}
      {stars && editing && (
        <div className="mt-2 space-y-2">
          <textarea value={text} onChange={(e) => setText(e.target.value)} maxLength={300} rows={2} autoFocus
            placeholder="Nhận xét ngắn của bạn (tuỳ chọn)"
            className="w-full resize-none rounded-xl border border-orange-200 bg-white p-2.5 text-sm text-stone-800 outline-none focus:border-brand-500 dark:border-stone-700 dark:bg-stone-900 dark:text-stone-100" />
          <div className="flex justify-end gap-2">
            <button onClick={() => setEditing(false)} className="rounded-full px-3 py-1 text-xs font-semibold text-stone-500">Huỷ</button>
            <button onClick={saveComment} className="rounded-full bg-brand-500 px-3 py-1 text-xs font-bold text-white hover:bg-brand-600">Lưu</button>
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
    <div className="mt-2 rounded-xl bg-orange-50/70 p-2 text-xs dark:bg-stone-900">
      <p className="flex items-center gap-1 font-semibold text-stone-600 dark:text-stone-300">
        <Users className="size-3.5" />
        {friendsAvg != null
          ? `Bạn bè chấm ${friendsAvg.toFixed(1)}★ (${friendsRated} người)`
          : `${friends.length} bạn cũng đã lưu quán này`}
      </p>
      <ul className="mt-1 space-y-0.5">
        {friends.slice(0, 5).map((f) => (
          <li key={f.id} className="flex flex-wrap items-baseline gap-x-1.5 text-stone-600 dark:text-stone-300">
            <b>{f.display_name || f.username}</b>
            {f.stars ? <span className="font-semibold text-amber-600 dark:text-amber-400">{"★".repeat(f.stars)}</span> : <span className="text-stone-400">đã lưu</span>}
            {f.comment && <span className="italic">“{f.comment}”</span>}
          </li>
        ))}
      </ul>
      {friends.length > 5 && <p className="mt-1 text-stone-400">và {friends.length - 5} bạn khác</p>}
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
        <span>Ai thấy quán này:</span>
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
          <button onClick={copy} className="rounded-full bg-brand-500 px-2.5 py-1 text-xs font-bold text-white" aria-label="Sao chép link">Chép</button>
          <button onClick={regen} className="text-xs font-semibold text-stone-400 hover:text-brand-600">Đổi link</button>
        </div>
      )}
    </div>
  );
}

/* ---------- Thẻ quán ---------- */
function PlaceCard({ entry, onRemove, onUnsave, onRate, onVisibility, onFix, lists, onListsChanged, onCreateList, onToast, reason, relaxed, highlight }) {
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
    }
    setOpen((v) => !v);
  };

  return (
    <article id={`place-${entry.key}`}
      className={cx("card relative overflow-hidden transition", highlight && "ring-4 ring-brand-500/40")}>
      {cat && <span aria-hidden="true" className={cx("absolute inset-y-0 left-0 w-1", cat.bar)} />}
      <div className="flex gap-3 p-3 pl-4">
        {own ? (
          <div className="shrink-0 self-start overflow-hidden rounded-2xl">
            <Thumb seed={p.name || "quan"} cat={cat} className="size-20 sm:size-24" />
          </div>
        ) : (
          <a href={item.url} target="_blank" rel="noreferrer" title="Xem video" onClick={() => track("source_opened")}
            className="shrink-0 self-start overflow-hidden rounded-2xl">
            <Thumb src={r.thumbnail} seed={p.name || item.url} cat={cat} className="size-20 sm:size-24" />
          </a>
        )}
        <div className="min-w-0 flex-1">
          <div className="flex items-start gap-2">
            <h3 className="min-w-0 flex-1 font-bold leading-snug">{p.name || "Chưa rõ tên quán"}</h3>
            <a href={mapsUrl(p)} target="_blank" rel="noreferrer" title="Mở Google Maps" onClick={() => track("maps_opened")}
              className="-mr-1 -mt-1 rounded-full bg-brand-50 p-2 text-brand-500 hover:bg-brand-100 dark:bg-brand-500/10">
              <MapPin className="size-4" />
            </a>
          </div>
          {onFix && entry.id != null && <ConfirmBadge entry={entry} onOpen={() => setFixing(true)} />}
          {own && <OriginBadge entry={entry} />}
          {reason && (
            <p className="mt-0.5 text-xs font-medium text-emerald-700 dark:text-emerald-400">
              {relaxed?.length > 0 && (
                <span className="mr-1 rounded bg-amber-100 px-1 text-amber-700 dark:bg-amber-500/15 dark:text-amber-400">
                  gần giống · đã nới: {relaxed.join(", ")}
                </span>
              )}
              {reason}
            </p>
          )}
          {where && <p className="mt-0.5 line-clamp-2 text-sm text-stone-500 dark:text-stone-400">{where}</p>}
          {(cat || price || platform) && (
            <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
              {platform && <PlatformIcon platform={sources[0].platform} className="size-5" />}
              {cat && (
                <span className={cx("rounded-full px-2 py-0.5 text-xs font-semibold", cat.chip)}>
                  <FoodIcon kind={cat.icon} className="mr-1 inline size-4 align-[-3px]" />{cat.label}
                </span>
              )}
              {price && (
                <span className="rounded-full bg-brand-500 px-2.5 py-0.5 text-xs font-bold tabular-nums text-white">{price}</span>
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
          {onRate && entry.id != null && <Rating entry={entry} onRate={onRate} />}
          {entry.id != null && <FriendsRow entry={entry} />}
        </div>
      </div>

      {hasDetails && (
        <>
          <button onClick={toggle}
            className="flex w-full items-center justify-center gap-1 border-t border-orange-100 py-2 text-xs font-semibold text-brand-600 hover:bg-brand-50/60 dark:border-stone-800 dark:text-brand-400">
            {open ? "Ẩn mô tả" : "Xem mô tả"}
            <ChevronDown className={cx("size-3.5 transition", open && "rotate-180")} />
          </button>
          {open && (
            <div className="space-y-2 border-t border-orange-100 bg-orange-50/40 p-4 text-sm dark:border-stone-800 dark:bg-stone-900/40">
              {p.review && (
                <div>
                  <p className="text-xs font-semibold text-stone-400">Nội dung trong video</p>
                  <p className="leading-relaxed text-stone-700 dark:text-stone-300">{p.review}</p>
                </div>
              )}
              {p.opening_hours && <p className="text-stone-500"><span className="font-medium">Giờ mở cửa:</span> {p.opening_hours}</p>}
              {entry.note && <p className="text-stone-600 dark:text-stone-300"><span className="font-medium">Ghi chú của bạn:</span> {entry.note}</p>}
              {partial && (
                <p className="rounded-lg bg-amber-50 px-2 py-1 text-xs text-amber-700 dark:bg-amber-500/10 dark:text-amber-400">
                  Video này chỉ xử lý được một phần, có thể còn thiếu quán hoặc thông tin.
                </p>
              )}
              <div className="space-y-1.5 pt-1">
                {entry.savedFrom && (
                  <p className="text-xs text-stone-500">Lưu từ danh sách của {entry.savedFrom.display_name || entry.savedFrom.username}</p>
                )}
                {entry.sourceUrl && (
                  <a href={entry.sourceUrl} target="_blank" rel="noreferrer" onClick={() => track("source_opened")}
                    className="flex min-w-0 items-center gap-1 text-stone-500 hover:text-brand-600">
                    <span className="truncate">Mở link Google Maps đã dùng</span>
                    <ArrowUpRight className="size-4 shrink-0" />
                  </a>
                )}
                {(own ? [] : sources.length ? sources : [{ item_id: item.id, url: item.url, title: r.title }]).map((s) => (
                  <div key={s.item_id ?? s.job_id} className="flex items-center justify-between gap-3">
                    <a href={s.url} target="_blank" rel="noreferrer" onClick={() => track("source_opened")}
                      className="flex min-w-0 items-center gap-1 text-stone-500 hover:text-brand-600">
                      {s.platform && <PlatformIcon platform={s.platform} className="size-4" />}
                      <span className="truncate">{s.title || `Xem video gốc${s.platform && PLATFORM_LABEL[s.platform] ? ` trên ${PLATFORM_LABEL[s.platform]}` : ""}`}</span>
                      <ArrowUpRight className="size-4 shrink-0" />
                    </a>
                    {s.item_id != null && (
                      <button onClick={() => onRemove({ id: s.item_id })}
                        title="Xoá video này (và các quán chỉ có trong video này) khỏi danh sách"
                        className="flex shrink-0 items-center gap-1 text-xs text-stone-400 hover:text-rose-600">
                        <Trash2 className="size-3.5" /> Xoá video
                      </button>
                    )}
                  </div>
                ))}
                <p className="text-xs leading-relaxed text-stone-400">
                  {own
                    ? "Tên, địa chỉ và ghi chú của quán này do bạn (hoặc người chia sẻ) cung cấp, không phải do AI trích xuất. Địa chỉ tự điền từ vị trí lấy từ OpenStreetMap và có thể lệch vài số nhà. MealMeal không xác minh chất lượng quán."
                    : "Tên, địa chỉ, món và mô tả do AI trích xuất từ video, có thể chưa chính xác. Sao và nhận xét là của riêng bạn. MealMeal chỉ sắp xếp thông tin từ video bạn lưu, không xác minh chất lượng quán hay độ thật của review."}
                </p>
                {onFix && entry.id != null && (
                  <button onClick={() => setFixing(true)} className="flex items-center gap-1 text-xs font-semibold text-stone-500 hover:text-brand-600">
                    <Pencil className="size-3.5" /> {own ? "Sửa thông tin quán" : "Chọn chi nhánh khác / sửa thông tin quán"}
                  </button>
                )}
                {lists && entry.id != null && (
                  <ListMembership entry={entry} lists={lists} onChanged={onListsChanged} onToast={onToast} onCreate={onCreateList} />
                )}
                {onVisibility && entry.id != null && <VisibilityPicker entry={entry} onVisibility={onVisibility} onToast={onToast} />}
                {onUnsave && entry.id != null && (
                  <button onClick={() => onUnsave(entry)} title="Bỏ quán này khỏi danh sách (ẩn cả sao đã chấm)"
                    className="flex items-center gap-1 pt-1 text-xs font-semibold text-stone-400 hover:text-rose-600">
                    <Trash2 className="size-3.5" /> Bỏ lưu quán
                  </button>
                )}
              </div>
            </div>
          )}
        </>
      )}
      {onFix && entry.id != null && (
        <Sheet compact open={fixing} onClose={() => setFixing(false)} title="Kiểm tra quán">
          <PlaceFixBody entry={entry} onAction={(kind, arg) => onFix(entry, kind, arg)} onClose={() => setFixing(false)} />
        </Sheet>
      )}
    </article>
  );
}

/* ---------- Ô danh mục màu pastel ---------- */
function CategoryTiles({ cats, total, filter, onPick }) {
  const tiles = [{ key: null, icon: "bowl", label: "Tất cả", n: total, pastel: "bg-brand-100 dark:bg-brand-500/15" }, ...cats.map((c) => ({ key: c.label, ...c }))];
  return (
    <div className="grid grid-cols-4 gap-2.5">
      {tiles.map((t) => (
        <button key={t.label} onClick={() => onPick(t.key)} aria-pressed={filter === t.key}
          className={cx(
            "relative flex aspect-square flex-col items-center justify-center rounded-2xl p-1 transition active:scale-95",
            t.pastel,
            filter === t.key ? "ring-2 ring-brand-500 ring-offset-2 ring-offset-white dark:ring-offset-stone-950" : "hover:brightness-95",
          )}>
          <FoodIcon kind={t.icon} className="size-9" />
          <span className="mt-1 text-[0.7rem] font-semibold leading-tight text-stone-700 dark:text-stone-200">{t.label}</span>
          <span className="absolute right-1.5 top-1 text-[0.65rem] font-bold tabular-nums text-stone-500 dark:text-stone-400">{t.n}</span>
        </button>
      ))}
    </div>
  );
}

/* ---------- Dải thẻ cuộn ngang: quán mới lưu ---------- */
function Recent({ entries, onPick }) {
  return (
    <div className="-mx-5 flex snap-x scroll-px-5 gap-3 overflow-x-auto px-5 pb-2 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
      {entries.map((e) => {
        const p = e.place;
        const cat = catOf(p);
        const price = formatPrice(p);
        return (
          <button key={e.key} onClick={() => onPick(e)}
            className="w-40 shrink-0 snap-start overflow-hidden rounded-3xl bg-orange-50/70 text-left shadow-sm transition active:scale-95 dark:bg-stone-900">
            <div className="relative">
              <Thumb src={e.job.result?.thumbnail} seed={p.name} cat={cat} className="aspect-[4/3] w-full" />
              {price && (
                <span className="absolute left-2 top-2 rounded-full bg-brand-500 px-2 py-0.5 text-[0.7rem] font-bold tabular-nums text-white shadow">{price}</span>
              )}
            </div>
            <div className="p-3">
              <p className="truncate text-sm font-bold">{p.name}</p>
              <p className="mt-0.5 truncate text-xs text-stone-500 dark:text-stone-400">{cat ? cat.label : p.district || "Quán ăn"}</p>
            </div>
          </button>
        );
      })}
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
      <div className="fixed inset-0 z-50 flex items-end bg-stone-900/45 backdrop-blur-[2px]" onClick={onClose}>
        <div role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}
          className="sheet-in mx-auto max-h-[90vh] w-full max-w-xl overflow-y-auto overscroll-contain rounded-t-[2rem] bg-white p-5 pb-8 shadow-2xl dark:bg-stone-950">
          <div className="mx-auto mb-4 h-1.5 w-10 rounded-full bg-stone-200 dark:bg-stone-700" />
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-lg font-extrabold">{title}</h2>
            <button onClick={onClose} aria-label="Đóng" className="rounded-full bg-stone-100 p-1.5 text-stone-500 dark:bg-stone-800"><X className="size-4" /></button>
          </div>
          {children}
        </div>
      </div>
    );
  return (
    <div role="dialog" aria-modal="true" aria-label={title} className="sheet-in fixed inset-0 z-50 bg-white md:bg-[#fff1dc] dark:bg-stone-950 dark:md:bg-stone-950">
      {/* Điện thoại: tràn màn hình. Máy tính: thẻ trắng rộng ở giữa trên nền kem, không để hai dải trắng trống hai bên */}
      <div className="mx-auto flex h-full w-full max-w-xl flex-col md:my-6 md:h-[calc(100%-3rem)] md:max-w-3xl md:overflow-hidden md:rounded-[2rem] md:bg-white md:shadow-2xl md:shadow-orange-900/20 lg:max-w-4xl dark:md:bg-stone-900">
        {!bare && (
          <header className="flex shrink-0 items-center gap-1 border-b border-orange-100 px-2 py-2.5 dark:border-stone-800">
            <button onClick={onClose} aria-label="Quay lại" className="grid size-10 place-items-center rounded-full text-stone-700 hover:bg-orange-50 dark:text-stone-200 dark:hover:bg-stone-900">
              <ChevronLeft className="size-6" />
            </button>
            <h2 className="text-lg font-extrabold">{title}</h2>
          </header>
        )}
        <div className={flush ? "flex min-h-0 flex-1 flex-col px-4 pt-1" : "min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 pb-12 pt-4"}>
          {children}
        </div>
      </div>
    </div>
  );
}

/* ---------- Thanh điều hướng dưới cùng: Trang chủ, Khám phá, nút + nổi, Trò chuyện, Bạn bè (có huy hiệu) ---------- */
function NavBadge({ n }) {
  if (!n) return null;
  return <span aria-hidden="true" className="absolute -right-2 -top-1 grid min-w-[1.1rem] place-items-center rounded-full bg-rose-500 px-1 text-[0.65rem] font-bold leading-[1.1rem] text-white ring-2 ring-white dark:ring-stone-900">{n > 99 ? "99+" : n}</span>;
}

function BottomNav({ onHome, onDiscover, onAdd, onChat, onFriends, chatUnread = 0, friendRequests = 0 }) {
  const item = "flex flex-col items-center gap-1 py-2 text-[0.72rem] font-bold text-stone-600 transition hover:text-brand-600 active:scale-95 dark:text-stone-300";
  const icon = "relative grid place-items-center";
  return (
    <nav aria-label="Điều hướng" className="pointer-events-none fixed inset-x-0 bottom-0 z-40 px-3 pb-3">
      <div className="pointer-events-auto relative mx-auto grid max-w-xl grid-cols-5 items-center rounded-[1.75rem] bg-white px-1 pb-1 pt-0.5 shadow-[0_10px_40px_-8px_rgba(120,53,15,0.4)] ring-1 ring-orange-100 dark:bg-stone-900 dark:ring-stone-800">
        <button onClick={onHome} className={cx(item, "!text-brand-600")}><House className="size-6" strokeWidth={2.4} />Trang chủ</button>
        <button onClick={onDiscover} className={item}><Compass className="size-6" strokeWidth={2.2} />Khám phá</button>
        <div className="relative h-9">
          <button onClick={onAdd} aria-label="Lưu quán mới"
            className="absolute -top-8 left-1/2 grid size-14 -translate-x-1/2 place-items-center rounded-full bg-brand-500 text-white shadow-lg shadow-brand-500/45 ring-4 ring-white transition hover:bg-brand-600 active:scale-95 dark:ring-stone-900">
            <Plus className="size-7" strokeWidth={3} />
          </button>
        </div>
        <button onClick={onChat} aria-label={`Trò chuyện${chatUnread ? `, ${chatUnread} tin chưa đọc` : ""}`} className={item}>
          <span className={icon}><MessageCircle className="size-6" strokeWidth={2.2} /><NavBadge n={chatUnread} /></span>Trò chuyện
        </button>
        <button onClick={onFriends} aria-label={`Bạn bè${friendRequests ? `, ${friendRequests} lời mời` : ""}`} className={item}>
          <span className={icon}><Users className="size-6" strokeWidth={2.2} /><NavBadge n={friendRequests} /></span>Bạn bè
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
    <div role="status" className="rounded-2xl bg-amber-50 p-4 text-sm text-amber-900 dark:bg-amber-500/10 dark:text-amber-200">
      <p className="font-bold">Hãy xác minh email để bắt đầu lưu quán</p>
      <p className="mt-0.5">Chúng tôi đã gửi link tới <b>{email}</b>. Bạn xem thư viện được, nhưng chưa lưu video hay tìm quán được.</p>
      <button onClick={resend} disabled={busy} className="mt-2 font-bold text-amber-800 underline disabled:opacity-50 dark:text-amber-300">
        {busy ? "Đang gửi…" : "Gửi lại email"}
      </button>
    </div>
  );
}

/* ---------- Lời mời kết bạn từ link mời ---------- */
function InviteBanner({ inviter, onAccept, onDismiss, busy }) {
  return (
    <div role="status" className="rounded-2xl bg-brand-50 p-4 text-sm dark:bg-brand-500/10">
      <p className="font-bold">{inviter.display_name || inviter.username} mời bạn kết bạn</p>
      <p className="mt-0.5 text-stone-600 dark:text-stone-300">Kết bạn để thấy sao của nhau trên những quán cùng lưu.</p>
      <div className="mt-2 flex gap-2">
        <button onClick={onAccept} disabled={busy} className="rounded-full bg-brand-500 px-4 py-1.5 text-xs font-bold text-white hover:bg-brand-600 disabled:opacity-50">Đồng ý</button>
        <button onClick={onDismiss} className="rounded-full px-3 py-1.5 text-xs font-semibold text-stone-500">Bỏ qua</button>
      </div>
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

  return (
    <>
      <div className="flex items-center gap-3">
        <div className="grid size-12 place-items-center rounded-full bg-gradient-to-br from-brand-400 to-rose-500 text-lg font-bold uppercase text-white">{name.slice(0, 1)}</div>
        <div className="min-w-0">
          <p className="truncate font-bold">{name}</p>
          <p className="truncate text-sm text-stone-500">
            @{user.username}{user.email ? ` · ${user.email}${user.email_verified ? " ✓" : ""}` : ""}
          </p>
          <p className="text-sm text-stone-500">{videos} video đã lưu</p>
        </div>
      </div>

      <button onClick={onFriends}
        className="mt-5 flex w-full items-center justify-center gap-2 rounded-full bg-brand-500 py-3 font-bold text-white hover:bg-brand-600">
        <Users className="size-4" /> Bạn bè
        {friends?.incoming > 0 && <span className="rounded-full bg-white px-2 text-xs text-brand-600">{friends.incoming} lời mời</span>}
      </button>
      <div className="mt-3 rounded-2xl border border-orange-100 p-3 dark:border-stone-800">
        <label className="flex items-center justify-between gap-3 text-sm">
          <span className="font-semibold"><Lock className="mr-1 inline size-4" />Ai thấy sao và nhận xét của tôi</span>
          <select value={visibility || "friends"} disabled={!visibility} onChange={(e) => changeVisibility(e.target.value)}
            className="rounded-lg border border-orange-100 bg-white px-2 py-1 text-sm font-semibold dark:border-stone-700 dark:bg-stone-900">
            <option value="friends">Bạn bè</option>
            <option value="private">Chỉ mình tôi</option>
          </select>
        </label>
        <p className="mt-1 text-xs text-stone-500">Áp dụng cho mọi quán; chỉnh riêng từng quán trong mục "Xem mô tả" của thẻ. Ghi chú riêng luôn chỉ mình bạn thấy.</p>
      </div>

      {user.is_admin && (
        <button onClick={onAdmin}
          className="mt-3 flex w-full items-center justify-center gap-2 rounded-full bg-stone-800 py-3 font-bold text-white hover:bg-stone-700 dark:bg-stone-200 dark:text-stone-900">
          <ShieldCheck className="size-4" /> Quản trị
        </button>
      )}
      <a href="/me/export" download
        className="mt-3 flex w-full items-center justify-center gap-2 rounded-full bg-stone-100 py-3 font-bold text-stone-700 hover:bg-orange-50 dark:bg-stone-800 dark:text-stone-200">
        <Download className="size-4" /> Tải dữ liệu của tôi
      </a>
      <button onClick={onLogout}
        className="mt-3 flex w-full items-center justify-center gap-2 rounded-full bg-stone-100 py-3 font-bold text-stone-700 hover:bg-rose-50 hover:text-rose-600 dark:bg-stone-800 dark:text-stone-200">
        <LogOut className="size-4" /> Đăng xuất
      </button>

      <div className="mt-6 border-t border-orange-100 pt-4 dark:border-stone-800">
        {!confirming ? (
          <button onClick={() => setConfirming(true)} className="text-sm font-semibold text-stone-400 hover:text-rose-600">
            Xoá tài khoản…
          </button>
        ) : (
          <form onSubmit={remove} className="space-y-2">
            <p className="text-sm text-stone-600 dark:text-stone-300">
              Việc này xoá vĩnh viễn tài khoản, video, quán đã lưu, sao và nhận xét của bạn. Không thể hoàn tác. Nhập mật khẩu để xác nhận.
            </p>
            <label className="flex items-start gap-2 text-xs text-stone-600 dark:text-stone-300">
              <input type="checkbox" className="mt-0.5" checked={eraseMessages} onChange={(e) => setEraseMessages(e.target.checked)} />
              Xoá luôn nội dung các tin nhắn tôi đã gửi (nếu không, tin vẫn còn trong nhóm với tên "Người dùng đã xoá tài khoản").
            </label>
            <input className={field} type="password" placeholder="Mật khẩu" autoComplete="current-password" autoFocus
              value={password} onChange={(e) => setPassword(e.target.value)} />
            <div className="flex gap-2">
              <button type="button" onClick={() => { setConfirming(false); setPassword(""); }}
                className="flex-1 rounded-full bg-stone-100 py-2.5 text-sm font-bold text-stone-600 dark:bg-stone-800">Huỷ</button>
              <button disabled={!password || busy}
                className="flex flex-1 items-center justify-center gap-2 rounded-full bg-rose-600 py-2.5 text-sm font-bold text-white disabled:opacity-40">
                {busy && <Loader2 className="size-4 animate-spin" />} Xoá vĩnh viễn
              </button>
            </div>
          </form>
        )}
        <p className="mt-4 text-xs text-stone-400">
          <a href="/terms.html" target="_blank" rel="noreferrer" className="hover:underline">Điều khoản</a> ·{" "}
          <a href="/privacy.html" target="_blank" rel="noreferrer" className="hover:underline">Chính sách quyền riêng tư</a>
        </p>
      </div>
    </>
  );
}

/* ---------- App ---------- */
export default function App() {
  const [user, setUser] = useState(undefined); // undefined = đang kiểm tra phiên, null = chưa đăng nhập
  const [items, setItems] = useState([]); // video đã lưu (kể cả đang xử lý)
  const [rawPlaces, setRawPlaces] = useState([]); // quán đã lưu, đã gộp qua các video (GET /me/places)
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");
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
              return j && (j.stage !== it.job.stage || j.status !== it.job.status) ? { ...it, job: { ...it.job, ...j } } : it;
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
    const t = setTimeout(() => setToast(""), 4000);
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
      setSheet(null);
      setConvo(null);
      setFilter(null);
      await loadLibrary();
      setToast(`Đã lưu quán: ${entry.place.name}`);
      setFlash(`p${entry.id}`);
      setTimeout(() => document.getElementById(`place-p${entry.id}`)?.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "center" }), 150);
      return true;
    } catch (e) {
      handleErr(e);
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
      setSheet(null);
      setConvo(null); // đóng kết quả tìm kiếm để thấy video đang xử lý
      window.scrollTo({ top: 0, behavior: reducedMotion() ? "auto" : "smooth" });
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
    if (top > window.innerHeight * 0.6) {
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

  // Từ ghim trên bản đồ: đóng bản đồ, làm nổi thẻ quán đó và cuộn tới
  const openFromMap = useCallback((key) => {
    setSheet(null);
    setConvo(null);
    setFilter(null);
    setFlash(key);
    setTimeout(() => document.getElementById(`place-${key}`)?.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "center" }), 120);
  }, []);

  const goTop = () => window.scrollTo({ top: 0, behavior: reducedMotion() ? "auto" : "smooth" });
  const pickRecent = (e) => {
    setConvo(null);
    setFilter(null);
    setFlash(e.key);
    setTimeout(() => document.getElementById(`place-${e.key}`)?.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "center" }), 60);
  };

  if (user === undefined)
    return (
      <div className="grid min-h-screen place-items-center bg-gradient-to-br from-[#ff9440] via-[#ff8a3d] to-[#ffb066]">
        <Loader2 className="size-7 animate-spin text-white" />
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

  return (
    <div className="mx-auto min-h-screen max-w-xl bg-white md:my-6 md:min-h-[calc(100vh-3rem)] md:overflow-hidden md:rounded-[2.5rem] md:shadow-2xl md:shadow-orange-900/20 dark:bg-stone-950">
      {/* Phần đầu màu cam */}
      <header className="relative overflow-hidden bg-gradient-to-br from-[#ff9440] via-[#ff8a3d] to-[#ffb066] px-5 pb-16 pt-5 text-white">
        <HeaderArt bowlAt="top" dots={false} />
        <div className="relative flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div className="grid size-10 place-items-center rounded-xl bg-white/95 shadow"><Mark className="size-7" /></div>
            <span className="text-[1.4rem] font-extrabold tracking-tight" >MealMeal</span>
          </div>
          <div className="flex items-center gap-2">
            <button onClick={() => setSheet("account")} aria-label="Tài khoản"
              className="grid size-11 place-items-center rounded-full bg-white text-base font-extrabold uppercase text-brand-600 shadow-md">
              {name.slice(0, 1)}
            </button>
          </div>
        </div>
        <div className="relative mt-6">
          <p className="text-sm font-medium text-white/90">Chào {name},</p>
          <h1 className="mt-1 text-4xl font-extrabold leading-[1.05] tracking-tight [text-shadow:0_2px_14px_rgba(190,80,0,0.3)] sm:text-5xl">
            Hôm nay
            <br />
            ăn gì?
          </h1>
          {items.length > 0 && (
            <div className="mt-5">
              <AskForm onAsk={ask} onSave={submit} busy={convo?.loading} saving={busy} chips={!convo} inputRef={askRef} />
            </div>
          )}
        </div>
      </header>

      {/* Tờ trắng bo góc đè lên phần đầu */}
      <main ref={sheetTopRef} className="relative -mt-8 min-h-[60vh] rounded-t-[2rem] bg-white px-5 pb-36 pt-6 dark:bg-stone-950">
        <div className="space-y-6">
          {user.source === "signup" && !user.email_verified && <VerifyBanner email={user.email} onToast={setToast} />}
          {inviter && inviteCode && <InviteBanner inviter={inviter} onAccept={acceptInvite} onDismiss={() => setInviteCode(null)} />}

          {convo && (
            <Answer
              convo={convo}
              onClose={() => setConvo(null)}
              onExample={ask}
              renderPlace={(r) => {
                const e = entryFor(r);
                return e && <div key={e.key} className="mb-3"><PlaceCard entry={e} onRemove={remove} onUnsave={unsave} onRate={rate} onVisibility={setVisibility} onFix={fixPlace} lists={myLists} onListsChanged={loadLists} onCreateList={() => { setListsOpenId(null); setSheet("lists"); }} onToast={setToast} reason={r.reason} relaxed={r.relaxed} /></div>;
              }}
            />
          )}

          {pending.length > 0 && (
            <div className="space-y-3">{pending.map((it) => <PendingCard key={it.id} item={it} onRemove={remove} onRetry={FAILED.has(it.job?.status) ? (x) => submit(x.url) : undefined} />)}</div>
          )}

          {!convo && places.length > 0 && cats.length > 0 && (
            <section ref={tilesRef} className="scroll-mt-4">
              <h2 className="mb-3 text-base font-extrabold">Loại quán</h2>
              <CategoryTiles cats={cats} total={places.length} filter={filter} onPick={setFilter} />
            </section>
          )}

          {!convo && places.length > 0 && (
            <section>
              <h2 className="mb-3 flex items-baseline justify-between text-base font-extrabold">
                Danh sách
                <button onClick={() => { setListsOpenId(null); setSheet("lists"); }} className="text-sm font-semibold text-brand-600">Quản lý</button>
              </h2>
              <div className="-mx-5 flex gap-2 overflow-x-auto px-5 pb-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
                {myLists.map((l) => (
                  <button key={l.id} onClick={() => { setListsOpenId(l.id); setSheet("lists"); }}
                    className="shrink-0 rounded-full bg-orange-50 px-3.5 py-1.5 text-sm font-semibold text-stone-700 hover:bg-orange-100 dark:bg-stone-900 dark:text-stone-200">
                    {l.name} <span className="text-stone-400">{l.count}</span>
                  </button>
                ))}
                <button onClick={() => { setListsOpenId(null); setSheet("lists"); }}
                  className="shrink-0 rounded-full border border-dashed border-brand-500/60 px-3.5 py-1.5 text-sm font-semibold text-brand-600">
                  + Tạo danh sách
                </button>
              </div>
            </section>
          )}

          {!convo && !filter && places.length >= 3 && (
            <section>
              <h2 className="mb-3 text-base font-extrabold">Mới lưu</h2>
              <Recent entries={places.slice(0, 8)} onPick={pickRecent} />
            </section>
          )}

          {!convo && shown.length > 0 && (
            <section>
              <h2 className="mb-3 flex items-center gap-2 text-base font-extrabold">
                {filter || "Tất cả quán"}
                <span className="text-sm font-semibold text-stone-400">{shown.length}</span>
                <button onClick={() => setSheet("map")} title="Xem các quán đã lưu trên bản đồ"
                  className="ml-auto flex items-center gap-1.5 rounded-full bg-brand-50 px-3 py-1 text-xs font-bold text-brand-700 hover:bg-brand-100 dark:bg-brand-500/10 dark:text-brand-400">
                  <MapIcon className="size-3.5" /> Bản đồ
                </button>
              </h2>
              <div className="space-y-3">
                {shown.map((e) => <PlaceCard key={e.key} entry={e} onRemove={remove} onUnsave={unsave} onRate={rate} onVisibility={setVisibility} onFix={fixPlace} lists={myLists} onListsChanged={loadLists} onCreateList={() => { setListsOpenId(null); setSheet("lists"); }} onToast={setToast} highlight={flash === e.key} />)}
              </div>
            </section>
          )}

          {empty && (
            <div className="py-10 text-center">
              <Icon className="mx-auto size-24 drop-shadow-[0_12px_20px_rgba(255,106,31,0.35)]" />
              <p className="mt-5 text-lg font-extrabold">Chưa có quán nào</p>
              <p className="mx-auto mt-1 max-w-xs text-sm text-stone-500 dark:text-stone-400">Bấm nút + ở giữa, dán link video review đồ ăn và MealMeal sẽ ghi lại quán cho bạn.</p>
              <button onClick={() => setSheet("add")}
                className="mt-5 inline-flex items-center gap-2 rounded-full bg-brand-500 px-6 py-3 font-bold text-white shadow-lg shadow-brand-500/30 hover:bg-brand-600">
                <Plus className="size-5" strokeWidth={3} /> Lưu quán đầu tiên
              </button>
            </div>
          )}
        </div>
      </main>

      <BottomNav
        chatUnread={chatUnread}
        friendRequests={friendsSummary.incoming}
        onHome={() => { setConvo(null); setFilter(null); goTop(); }}
        onDiscover={() => setSheet("discover")}
        onAdd={() => setSheet("add")}
        onChat={() => { setChatOpenId(null); setSheet("chat"); }}
        onFriends={() => setSheet("friends")}
      />

      <Sheet compact open={sheet === "add"} onClose={() => setSheet(null)} title="Lưu quán mới">
        <div role="tablist" aria-label="Cách lưu quán" className="mb-4 grid grid-cols-2 gap-1 rounded-full bg-stone-100 p-1 text-sm font-bold dark:bg-stone-800">
          {[["link", "Dán link"], ["here", "Tại chỗ"]].map(([k, label]) => (
            <button key={k} role="tab" aria-selected={addTab === k} onClick={() => setAddTab(k)}
              className={cx("rounded-full py-2 transition", addTab === k ? "bg-white text-brand-600 shadow dark:bg-stone-950" : "text-stone-500")}>
              {label}
            </button>
          ))}
        </div>
        {addTab === "link" ? (
          <>
            <p className="-mt-1 mb-4 text-sm text-stone-500 dark:text-stone-400">
              Dán link video review quán từ TikTok, YouTube, Facebook, hoặc link một quán trên Google Maps.
            </p>
            <UrlForm onSubmit={submit} busy={busy} />
          </>
        ) : (
          <>
            <p className="-mt-1 mb-4 text-sm text-stone-500 dark:text-stone-400">
              Thấy quán ngon ngoài đời, không có link? Lưu vị trí ngay, bổ sung tên và ghi chú sau.
            </p>
            <AddLocal busy={busy} onSubmit={(data) => addPlace(() => api.addManualPlace(data))} />
          </>
        )}
      </Sheet>

      <Sheet flush open={sheet === "map"} onClose={() => setSheet(null)} title="Bản đồ quán đã lưu">
        {sheet === "map" && (
          <Suspense fallback={<div className="grid flex-1 place-items-center"><Loader2 className="size-6 animate-spin text-brand-500" /></div>}>
            <MapView entries={places} onReload={loadLibrary} onToast={setToast} onOpenEntry={openFromMap} />
          </Suspense>
        )}
      </Sheet>

      <Sheet open={sheet === "account"} onClose={() => setSheet(null)} title="Tài khoản">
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
      </Sheet>

      <Sheet open={sheet === "friends"} onClose={() => setSheet(null)} title="Bạn bè">
        {sheet === "friends" && <FriendsPanel onToast={setToast} onSaved={loadLibrary} onChanged={() => { loadFriendsSummary(); loadLibrary(); }} />}
      </Sheet>

      <Sheet open={sheet === "discover"} onClose={() => setSheet(null)} title="Khám phá quán bạn bè">
        {sheet === "discover" && <DiscoverPanel onToast={setToast} onSaved={loadLibrary} onOpenFriends={() => setSheet("friends")} />}
      </Sheet>

      <Sheet flush bare open={sheet === "chat"} onClose={() => { setSheet(null); loadChatSummary(); }} title="Trò chuyện">
        {sheet === "chat" && (
          <ChatPanel meId={user.id} places={places} initialId={chatOpenId} onToast={setToast} onUnread={setChatUnread}
            onLibraryChanged={loadLibrary} onClose={() => { setSheet(null); loadChatSummary(); }} />
        )}
      </Sheet>

      <Sheet open={sheet === "lists"} onClose={() => { setSheet(null); loadLists(); }} title="Danh sách của tôi">
        {sheet === "lists" && <ListsPanel places={places} initialId={listsOpenId} onToast={setToast} onChanged={loadLists} />}
      </Sheet>

      {user.is_admin && (
        <Sheet open={sheet === "admin"} onClose={() => setSheet(null)} title="Quản trị">
          {sheet === "admin" && <AdminPanel meId={user.id} onToast={setToast} />}
        </Sheet>
      )}

      {toast && (
        <div role="status" className="fixed inset-x-4 bottom-28 z-[60] mx-auto w-fit max-w-md rounded-2xl bg-stone-900 px-4 py-2.5 text-sm font-medium text-white shadow-xl dark:bg-white dark:text-stone-900">
          {toast}
        </div>
      )}
    </div>
  );
}
