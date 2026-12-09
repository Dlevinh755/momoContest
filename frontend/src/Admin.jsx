import { useCallback, useEffect, useState } from "react";
import { Check, Loader2, ShieldCheck } from "lucide-react";
import { api } from "./api.js";

const field =
  "w-full rounded-2xl border border-line bg-paper px-4 py-2.5 text-sm outline-none transition placeholder:text-muted/70 focus:border-ink";

const usd = (v) => `$${(+v || 0).toFixed(v >= 1 ? 2 : 4)}`;

function Card({ title, children }) {
  return (
    <section className="rounded-2xl border border-orange-100 p-4 dark:border-stone-800">
      <h3 className="mb-2 text-sm font-extrabold">{title}</h3>
      {children}
    </section>
  );
}

function Spend({ spend }) {
  const cap = spend.daily_cap;
  const pct = cap > 0 ? Math.min(100, (spend.today / cap) * 100) : 0;
  return (
    <Card title="Chi phí API">
      <div className="flex items-baseline justify-between">
        <span className="text-2xl font-extrabold tabular-nums">{usd(spend.today)}</span>
        <span className="text-xs text-stone-500">hôm nay{cap > 0 ? ` / trần ${usd(cap)}` : " (không đặt trần)"}</span>
      </div>
      {cap > 0 && (
        <div className="mt-2 h-2 overflow-hidden rounded-full bg-stone-100 dark:bg-stone-800" role="progressbar"
          aria-valuenow={Math.round(pct)} aria-valuemin={0} aria-valuemax={100}>
          <div className={pct >= 90 ? "h-full bg-rose-500" : "h-full bg-brand-500"} style={{ width: `${pct}%` }} />
        </div>
      )}
      <p className="mt-2 text-xs text-stone-500">Tổng từ trước tới nay: <b className="tabular-nums">{usd(spend.total)}</b></p>
      {spend.daily.length > 0 && (
        <table className="mt-3 w-full text-sm">
          <thead className="text-left text-xs text-stone-400">
            <tr><th className="font-semibold">Ngày</th><th className="text-right font-semibold">Lượt gọi</th><th className="text-right font-semibold">Chi phí</th></tr>
          </thead>
          <tbody>
            {spend.daily.map((d) => (
              <tr key={d.day} className="border-t border-orange-50 dark:border-stone-800">
                <td className="py-1">{d.day}</td>
                <td className="py-1 text-right tabular-nums">{d.calls}</td>
                <td className="py-1 text-right font-semibold tabular-nums">{usd(d.cost)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {spend.by_kind.length > 0 && (
        <p className="mt-2 flex flex-wrap gap-x-3 text-xs text-stone-500">
          {spend.by_kind.map((k) => <span key={k.kind}>{k.kind}: <b className="tabular-nums">{usd(k.cost)}</b></span>)}
        </p>
      )}
    </Card>
  );
}

const PLATFORM = { tiktok: "TikTok", youtube: "YouTube", facebook: "Facebook", khac: "Khác", khong_gan_video: "Tìm kiếm / không gắn video" };
const pct = (v) => (v == null ? "—" : `${(v * 100).toFixed(v > 0 && v < 0.1 ? 1 : 0)}%`);
const ms = (v) => (v == null ? "—" : v >= 1000 ? `${(v / 1000).toFixed(1)}s` : `${v}ms`);

function Th({ children, right }) {
  return <th className={`font-semibold ${right ? "text-right" : ""}`}>{children}</th>;
}

function Quality({ spend }) {
  const j = spend.jobs;
  return (
    <Card title={`Chất lượng & chi phí chi tiết (${spend.days} ngày)`}>
      <p className="text-xs text-stone-500">Video xử lý xong: <b className="tabular-nums">{j.total}</b>
        {j.total > 0 && (
          <> · thành công {pct(j.done_rate)} · <span>done {j.done}</span> · <span>partial {j.partial}</span> · <span>tải lỗi {j.failed}</span> · <span>lỗi {j.error}</span></>
        )}
      </p>
      <p className="mt-1 text-xs text-stone-500">Cuộc gọi AI: <b className="tabular-nums">{spend.calls}</b> · lỗi {spend.errors} ({pct(spend.error_rate)})</p>

      {spend.by_platform?.length > 0 && (
        <table className="mt-3 w-full text-sm">
          <thead className="text-left text-xs text-stone-400"><tr><Th>Nền tảng</Th><Th right>Video</Th><Th right>Chi phí</Th><Th right>/video</Th></tr></thead>
          <tbody>
            {spend.by_platform.map((p) => (
              <tr key={p.platform} className="border-t border-orange-50 dark:border-stone-800">
                <td className="py-1">{PLATFORM[p.platform] || p.platform}</td>
                <td className="py-1 text-right tabular-nums">{p.jobs || "—"}</td>
                <td className="py-1 text-right font-semibold tabular-nums">{usd(p.cost)}</td>
                <td className="py-1 text-right tabular-nums text-stone-500">{p.jobs ? usd(p.cost / p.jobs) : "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      {spend.by_tier.length > 0 && (
        <p className="mt-2 flex flex-wrap gap-x-3 text-xs text-stone-500">
          {spend.by_tier.map((t) => (
            <span key={t.tier}>{t.tier ? `Tầng ${t.tier}` : "Khác"}: <b className="tabular-nums">{usd(t.cost)}</b> ({t.calls})</span>
          ))}
        </p>
      )}

      {spend.by_kind.length > 0 && (
        <table className="mt-3 w-full text-sm">
          <thead className="text-left text-xs text-stone-400"><tr><Th>Loại</Th><Th right>Lỗi</Th><Th right>TB</Th><Th right>p95</Th></tr></thead>
          <tbody>
            {spend.by_kind.map((k) => (
              <tr key={k.kind} className="border-t border-orange-50 dark:border-stone-800">
                <td className="py-1">{k.kind}</td>
                <td className="py-1 text-right tabular-nums">{pct(k.error_rate)}</td>
                <td className="py-1 text-right tabular-nums">{ms(k.avg_ms)}</td>
                <td className="py-1 text-right tabular-nums">{ms(k.p95_ms)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Card>
  );
}

function BudgetBanner({ spend }) {
  if (!spend.warn && !spend.over) return null;
  const p = spend.daily_cap > 0 ? Math.round((spend.today / spend.daily_cap) * 100) : 0;
  return (
    <div role="alert" className={`rounded-2xl border p-3 text-sm font-semibold ${spend.over
      ? "border-rose-300 bg-rose-50 text-rose-800 dark:border-rose-900 dark:bg-rose-950 dark:text-rose-200"
      : "border-amber-300 bg-amber-50 text-amber-800 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-200"}`}>
      {spend.over
        ? `Đã chạm trần chi phí hôm nay (${usd(spend.today)} / ${usd(spend.daily_cap)}): video mới và tìm kiếm đang bị chặn.`
        : `Chi phí hôm nay đã ${p}% trần (${usd(spend.today)} / ${usd(spend.daily_cap)}), vượt ngưỡng cảnh báo ${Math.round(spend.warn_ratio * 100)}%.`}
    </div>
  );
}

function CreateUser({ onCreated, onError }) {
  const [f, setF] = useState({ username: "", password: "", email: "", is_admin: false });
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    try {
      await api.admin.createUser({ ...f, email: f.email.trim() || null });
      setF({ username: "", password: "", email: "", is_admin: false });
      onCreated();
    } catch (err) {
      onError(err.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={submit} className="space-y-2">
      <input className={field} placeholder="Username" value={f.username} onChange={set("username")} autoComplete="off" />
      <input className={field} placeholder="Mật khẩu (tối thiểu 8 ký tự)" type="password" value={f.password} onChange={set("password")} autoComplete="new-password" />
      <input className={field} placeholder="Email (tuỳ chọn)" type="email" value={f.email} onChange={set("email")} autoComplete="off" />
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={f.is_admin} onChange={set("is_admin")} /> Cấp quyền admin
      </label>
      <button disabled={busy || f.username.trim().length < 3 || f.password.length < 8}
        className="flex w-full items-center justify-center gap-2 rounded-full bg-ink py-2.5 text-sm font-bold text-canvas disabled:opacity-40">
        {busy && <Loader2 className="size-4 animate-spin" />} Tạo tài khoản
      </button>
    </form>
  );
}

function Reextract({ onError }) {
  const [only, setOnly] = useState("review");
  const [preview, setPreview] = useState(null);
  const [selected, setSelected] = useState([]);
  const [batch, setBatch] = useState(null);
  const [busy, setBusy] = useState(false);
  const refresh = async () => {
    try {
      const p = await api.admin.reextractPreview(only);
      setPreview(p);
      setSelected(p.jobs.slice(0, 20).map((j) => j.id));
    } catch (e) { onError(e.message); }
  };
  useEffect(() => { if (batch?.status === "running") {
    const timer = setInterval(async () => { try { const state = await api.admin.reextractBatch(batch.batch_id); setBatch((prev) => ({ ...prev, ...state })); } catch (e) { onError(e.message); } }, 3000);
    return () => clearInterval(timer);
  } }, [batch?.batch_id, batch?.status, onError]);
  const run = async () => {
    const estimate = preview?.count ? selected.length * preview.estimated_cost_usd / preview.count : 0;
    if (!window.confirm(`Ước tính ${usd(estimate)}. Chạy lại sẽ tốn tiền thật. Tiếp tục?`)) return;
    setBusy(true);
    try { const r = await api.admin.startReextract(selected); setBatch({ ...r, status: "running", done: 0, failed: 0, spent_usd: 0, items: [] }); }
    catch (e) { onError(e.message); }
    finally { setBusy(false); }
  };
  return <Card title="Chạy lại video cũ">
    <div className="flex gap-2">
      <select className={field} value={only} onChange={(e) => setOnly(e.target.value)}>
        <option value="review">Cần xem lại</option><option value="noaddr">Thiếu địa chỉ</option><option value="all">Tất cả</option>
      </select>
      <button className="rounded-full bg-ink px-4 text-sm font-bold text-canvas" onClick={refresh}>Xem trước</button>
    </div>
    {preview && <>
      <p className="mt-2 text-sm">{preview.count} video · ~{usd(preview.estimated_cost_usd)}</p>
      <ul className="mt-2 max-h-40 space-y-1 overflow-auto text-xs">
        {preview.jobs.map((j) => <li key={j.id}><label className="flex gap-2"><input type="checkbox" checked={selected.includes(j.id)} disabled={!selected.includes(j.id) && selected.length >= 20}
          onChange={(e) => setSelected(e.target.checked ? [...selected, j.id] : selected.filter((id) => id !== j.id))} />
          <span className="truncate">{j.reason === "review" ? "Cần xem lại" : "Thiếu địa chỉ"} · {j.url}</span></label></li>)}
      </ul>
      <button disabled={!selected.length || busy} onClick={run} className="mt-3 rounded-full bg-ink px-4 py-2 text-sm font-bold text-canvas disabled:opacity-40">Chạy {selected.length} video</button>
    </>}
    {batch && <div className="mt-3 space-y-2 text-sm"><p>{batch.status === "running" ? "Đang chạy" : "Đã xong"} · {batch.done} xong · {batch.failed} lỗi · {usd(batch.spent_usd)}</p>
      {!!batch.items?.length && <div className="overflow-x-auto"><table className="w-full text-xs"><thead><tr className="text-left text-muted"><th className="p-1">Video</th><th className="p-1">Trước</th><th className="p-1">Sau</th></tr></thead>
        <tbody>{batch.items.map((it) => <tr key={it.job_id} className="border-t border-line align-top"><td className="p-1">{it.job_id}<br />{it.ok ? "✓" : it.note}</td>
          <td className="p-1">{it.before.map((p) => `${p.name || "?"}${p.address ? ` · ${p.address}` : ""}`).join(" / ") || "—"}</td>
          <td className="p-1">{it.after.map((p) => `${p.name || "?"}${p.address ? ` · ${p.address}` : ""}`).join(" / ") || "—"}</td></tr>)}</tbody></table></div>}
    </div>}
  </Card>;
}

/* Ảnh của video cũ: (1) ảnh bìa còn là URL có hạn của CDN (hết hạn thì 403, thẻ rơi về ảnh mặc định) → tải về lưu trên
   server; (2) video nhiều quán dùng chung một ảnh bìa → chụp khung riêng cho từng quán. Không tốn tiền model, chỉ tải lại
   video. Tiến độ lấy qua cùng endpoint với "Chạy lại video cũ". */
function PlaceImages({ onError }) {
  const [only, setOnly] = useState("missing");
  const [preview, setPreview] = useState(null);
  const [selected, setSelected] = useState([]);
  const [batch, setBatch] = useState(null);
  const [busy, setBusy] = useState(false);
  const refresh = async () => {
    try {
      const p = await api.admin.imagesPreview(only);
      setPreview(p);
      setSelected(p.jobs.slice(0, 20).map((j) => j.id));
    } catch (e) { onError(e.message); }
  };
  useEffect(() => { if (batch?.status === "running") {
    const timer = setInterval(async () => { try { const state = await api.admin.reextractBatch(batch.batch_id); setBatch((prev) => ({ ...prev, ...state })); } catch (e) { onError(e.message); } }, 3000);
    return () => clearInterval(timer);
  } }, [batch?.batch_id, batch?.status, onError]);
  const run = async () => {
    setBusy(true);
    try { const r = await api.admin.startImages(selected); setBatch({ ...r, status: "running", done: 0, failed: 0, items: [] }); }
    catch (e) { onError(e.message); }
    finally { setBusy(false); }
  };
  return <Card title="Ảnh bìa và ảnh riêng từng quán">
    <p className="mb-2 text-xs text-muted">Lưu lại ảnh bìa đã hết hạn (đang hiện ảnh mặc định) và chụp khung riêng cho từng quán của video nhiều quán. Không tốn phí model; mỗi video phải lấy lại từ nền tảng (tối đa 20 video mỗi lần).</p>
    <div className="flex gap-2">
      <select className={field} value={only} onChange={(e) => setOnly(e.target.value)}>
        <option value="missing">Thiếu ảnh (bìa hết hạn / chung ảnh)</option><option value="all">Thêm cả video nhiều quán đã có ảnh (chụp lại)</option>
      </select>
      <button className="rounded-full bg-ink px-4 text-sm font-bold text-canvas" onClick={refresh}>Xem trước</button>
    </div>
    {preview && <>
      <p className="mt-2 text-sm">{preview.count} video</p>
      <ul className="mt-2 max-h-40 space-y-1 overflow-auto text-xs">
        {preview.jobs.map((j) => <li key={j.id}><label className="flex gap-2"><input type="checkbox" checked={selected.includes(j.id)} disabled={!selected.includes(j.id) && selected.length >= 20}
          onChange={(e) => setSelected(e.target.checked ? [...selected, j.id] : selected.filter((id) => id !== j.id))} />
          <span className="truncate">{j.places} quán{j.cover ? " · bìa hết hạn" : ""}{j.missing ? ` · ${j.missing} chưa có ảnh riêng` : ""} · {j.title || j.url}</span></label></li>)}
      </ul>
      <button disabled={!selected.length || busy} onClick={run} className="mt-3 rounded-full bg-ink px-4 py-2 text-sm font-bold text-canvas disabled:opacity-40">Chụp ảnh cho {selected.length} video</button>
    </>}
    {batch && <div className="mt-3 space-y-2 text-sm"><p>{batch.status === "running" ? "Đang chạy" : "Đã xong"} · {batch.done} xong · {batch.failed} lỗi</p>
      {!!batch.items?.length && <ul className="space-y-2 text-xs">{batch.items.map((it) => <li key={it.job_id} className="border-t border-line pt-1">
        <p className="text-muted">{it.job_id} · {it.ok ? `✓${it.note ? ` (${it.note})` : ""}` : it.note}</p>
        {it.ok && <div className="mt-1 flex gap-1 overflow-x-auto">
          {it.cover && <figure className="w-16 shrink-0"><img src={it.cover} alt="" className="size-16 rounded-lg object-cover" /><figcaption className="truncate text-muted">Ảnh bìa</figcaption></figure>}
          {it.after.filter((p) => p.image).map((p, i) => <figure key={i} className="w-16 shrink-0">
            <img src={p.image} alt="" className="size-16 rounded-lg object-cover" /><figcaption className="truncate">{p.name}</figcaption></figure>)}</div>}
      </li>)}</ul>}
    </div>}
  </Card>;
}

const MODES = [
  ["closed", "Đóng", "Chỉ admin tạo tài khoản"],
  ["invite", "Chỉ có link mời", "Người dùng mời được bạn bè; người lạ không đăng ký được"],
  ["open", "Mở", "Ai cũng đăng ký được"],
];

const REASON = { spam: "Spam", quay_roi: "Quấy rối", gia_mao: "Giả mạo", khac: "Khác" };

function Reports({ reports, onResolve }) {
  if (!reports.length) return <p className="text-sm text-stone-500">Không có báo cáo nào đang chờ.</p>;
  return (
    <ul className="divide-y divide-orange-50 dark:divide-stone-800">
      {reports.map((r) => (
        <li key={r.id} className="py-2 text-sm">
          <p>
            <b>@{r.reporter?.username ?? "?"}</b> báo cáo <b>@{r.reported?.username ?? "?"}</b>
            <span className="ml-1 rounded bg-rose-100 px-1 text-[0.65rem] font-bold text-rose-700">{REASON[r.reason] || r.reason}</span>
          </p>
          {r.detail && <p className="mt-0.5 text-xs italic text-stone-600 dark:text-stone-300">“{r.detail}”</p>}
          <p className="mt-0.5 flex items-center justify-between text-xs text-stone-500">
            <span>{r.created_at.slice(0, 10)} · {r.open_reports_against} báo cáo chưa xử lý với người này</span>
            <button onClick={() => onResolve(r.id)} className="flex items-center gap-1 font-bold text-emerald-600">
              <Check className="size-3.5" /> Đã xử lý
            </button>
          </p>
        </li>
      ))}
    </ul>
  );
}

export default function AdminPanel({ meId, onToast }) {
  const [ov, setOv] = useState(null);
  const [users, setUsers] = useState([]);
  const [reports, setReports] = useState([]);
  const [msgReports, setMsgReports] = useState([]);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [o, u, r, mr] = await Promise.all([api.admin.overview(), api.admin.users(), api.admin.reports(), api.admin.messageReports()]);
      setOv(o);
      setUsers(u);
      setReports(r);
      setMsgReports(mr);
    } catch (e) {
      onToast(e.message);
    }
  }, [onToast]);

  useEffect(() => {
    load();
  }, [load]);

  const resolveReport = async (id) => {
    try {
      await api.admin.resolveReport(id);
      await load();
    } catch (e) {
      onToast(e.message);
    }
  };

  const setMode = async (mode) => {
    if (mode === ov.signup_mode) return;
    setBusy(true);
    try {
      await api.admin.setSignupMode(mode);
      setOv({ ...ov, signup_mode: mode, signup_open: mode === "open" });
      onToast(`Đăng ký: ${MODES.find((m) => m[0] === mode)[1]}.`);
    } catch (e) {
      onToast(e.message);
    } finally {
      setBusy(false);
    }
  };

  const patch = async (u, data) => {
    try {
      await api.admin.updateUser(u.id, data);
      await load();
    } catch (e) {
      onToast(e.message);
    }
  };

  if (!ov) return <div className="grid place-items-center py-10"><Loader2 className="size-6 animate-spin text-brand-500" /></div>;

  return (
    <div className="space-y-4 pb-4">
      <BudgetBanner spend={ov.spend} />
      <Spend spend={ov.spend} />
      <Quality spend={ov.spend} />
      <Reextract onError={onToast} />
      <PlaceImages onError={onToast} />

      <Card title="Đăng ký tài khoản mới">
        <div role="radiogroup" aria-label="Chế độ đăng ký" className="grid grid-cols-3 gap-1 rounded-xl bg-stone-100 p-1 dark:bg-stone-800">
          {MODES.map(([key, name]) => (
            <button key={key} role="radio" aria-checked={ov.signup_mode === key} disabled={busy} onClick={() => setMode(key)}
              className={`rounded-lg px-2 py-2 text-xs font-bold transition ${ov.signup_mode === key
                ? (key === "open" ? "bg-emerald-500 text-white" : key === "invite" ? "bg-ink text-canvas" : "bg-white text-stone-800 shadow dark:bg-stone-700 dark:text-stone-100")
                : "text-stone-500"}`}>
              {name}
            </button>
          ))}
        </div>
        <p className="mt-2 text-sm font-semibold">{MODES.find((m) => m[0] === ov.signup_mode)?.[2]}</p>
        <p className="mt-0.5 text-xs text-stone-500">
          Tài khoản mới phải xác minh email; trong {ov.user_limits.new_account_days} ngày đầu chỉ được {ov.user_limits.new_videos} video mới
          và {ov.user_limits.new_searches} lượt tìm mỗi ngày.
        </p>
      </Card>

      <Card title={`Báo cáo người dùng (${reports.length})`}>
        <Reports reports={reports} onResolve={resolveReport} />
      </Card>

      <Card title={`Báo cáo tin nhắn (${msgReports.length})`}>
        {msgReports.length === 0 ? (
          <p className="text-sm text-stone-500">Không có báo cáo tin nhắn nào đang chờ.</p>
        ) : (
          <ul className="divide-y divide-orange-50 dark:divide-stone-800">
            {msgReports.map((r) => (
              <li key={r.id} className="py-2 text-sm">
                <p>
                  <b>@{r.reporter?.username ?? "?"}</b> báo cáo <b>@{r.reported?.username ?? "đã xoá"}</b>
                  <span className="ml-1 rounded bg-rose-100 px-1 text-[0.65rem] font-bold text-rose-700">{REASON[r.reason] || r.reason}</span>
                </p>
                <p className="text-xs text-stone-500">trong {r.conversation || "cuộc trò chuyện"} · {r.created_at.slice(0, 10)}</p>
                {r.detail && <p className="mt-0.5 text-xs italic text-stone-600 dark:text-stone-300">“{r.detail}”</p>}
                <ul className="mt-1 space-y-0.5 rounded-lg bg-stone-50 p-2 text-xs dark:bg-stone-900">
                  {r.context.map((c) => (
                    <li key={c.id} className={c.id === r.message_id ? "font-bold text-rose-700" : "text-stone-600 dark:text-stone-300"}>
                      {c.sender ? `@${c.sender}: ` : ""}{c.text || (c.card ? `📍 ${c.card}` : "")}
                    </li>
                  ))}
                </ul>
                <button onClick={async () => { try { await api.admin.resolveMessageReport(r.id); await load(); } catch (e) { onToast(e.message); } }}
                  className="mt-1 flex items-center gap-1 text-xs font-bold text-emerald-600"><Check className="size-3.5" /> Đã xử lý</button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <Card title={`Tài khoản (${users.length})`}>
        <ul className="divide-y divide-orange-50 dark:divide-stone-800">
          {users.map((u) => (
            <li key={u.id} className="flex items-center gap-2 py-2 text-sm">
              <div className="min-w-0 flex-1">
                <p className="flex items-center gap-1 truncate font-semibold">
                  {u.username}
                  {u.is_admin && <ShieldCheck className="size-3.5 shrink-0 text-brand-500" aria-label="admin" />}
                  {u.disabled ? <span className="rounded bg-rose-100 px-1 text-[0.65rem] font-bold text-rose-700">đã khoá</span> : null}
                </p>
                <p className="truncate text-xs text-stone-500">
                  {u.email ? `${u.email}${u.email_verified ? " ✓" : " (chưa xác minh)"}` : "không có email"} · {u.videos} video
                </p>
              </div>
              {u.id !== meId && (
                <div className="flex shrink-0 gap-2 text-xs font-semibold">
                  <button onClick={() => patch(u, { is_admin: !u.is_admin })} className="text-stone-500 hover:text-brand-600">
                    {u.is_admin ? "Bỏ admin" : "Cấp admin"}
                  </button>
                  <button onClick={() => patch(u, { disabled: !u.disabled })} className={u.disabled ? "text-emerald-600" : "text-rose-600"}>
                    {u.disabled ? "Mở khoá" : "Khoá"}
                  </button>
                </div>
              )}
            </li>
          ))}
        </ul>
      </Card>

      <Card title="Thêm tài khoản (kể cả admin)">
        <CreateUser onCreated={() => { onToast("Đã tạo tài khoản."); load(); }} onError={onToast} />
      </Card>
    </div>
  );
}
