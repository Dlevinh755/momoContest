import { useCallback, useEffect, useState } from "react";
import { Loader2, ShieldCheck } from "lucide-react";
import { api } from "./api.js";

const field =
  "w-full rounded-xl border border-orange-100 bg-orange-50/60 px-3 py-2.5 text-sm outline-none transition focus:border-brand-500 focus:bg-white dark:border-stone-700 dark:bg-stone-900";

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
        className="flex w-full items-center justify-center gap-2 rounded-full bg-brand-500 py-2.5 text-sm font-bold text-white disabled:opacity-40">
        {busy && <Loader2 className="size-4 animate-spin" />} Tạo tài khoản
      </button>
    </form>
  );
}

export default function AdminPanel({ meId, onToast }) {
  const [ov, setOv] = useState(null);
  const [users, setUsers] = useState([]);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const [o, u] = await Promise.all([api.admin.overview(), api.admin.users()]);
      setOv(o);
      setUsers(u);
    } catch (e) {
      onToast(e.message);
    }
  }, [onToast]);

  useEffect(() => {
    load();
  }, [load]);

  const toggleSignup = async () => {
    setBusy(true);
    try {
      const { open } = await api.admin.setSignup(!ov.signup_open);
      setOv({ ...ov, signup_open: open });
      onToast(open ? "Đã MỞ đăng ký." : "Đã ĐÓNG đăng ký.");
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
      <Spend spend={ov.spend} />

      <Card title="Đăng ký tài khoản mới">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-sm font-semibold">{ov.signup_open ? "Đang MỞ: ai cũng đăng ký được" : "Đang ĐÓNG: chỉ admin tạo tài khoản"}</p>
            <p className="mt-0.5 text-xs text-stone-500">
              Tài khoản mới phải xác minh email; trong {ov.user_limits.new_account_days} ngày đầu chỉ được {ov.user_limits.new_videos} video mới
              và {ov.user_limits.new_searches} lượt tìm mỗi ngày.
            </p>
          </div>
          <button onClick={toggleSignup} disabled={busy} role="switch" aria-checked={ov.signup_open} aria-label="Cho phép đăng ký"
            className={`relative h-7 w-12 shrink-0 rounded-full transition ${ov.signup_open ? "bg-emerald-500" : "bg-stone-300 dark:bg-stone-700"}`}>
            <span className={`absolute top-0.5 size-6 rounded-full bg-white shadow transition-all ${ov.signup_open ? "left-[1.375rem]" : "left-0.5"}`} />
          </button>
        </div>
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
