import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { api } from "./api.js";
import { ListView, PlaceMini } from "./Lists.jsx";
import { Mark } from "./Logo.jsx";
import { savedMessage } from "./shareLinks.js";

/* Trang xem công khai một danh sách (/l/<mã>) hoặc một quán (/p/<mã>) được chia sẻ bằng link.
   Ai cũng xem được; muốn lưu về thư viện thì phải đăng nhập. */
export default function SharedPage({ kind, token, user, onLogin, onHome, onSaved, onToast }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState("");

  useEffect(() => {
    setData(null);
    setError("");
    (kind === "list" ? api.shareList(token) : api.sharePlace(token))
      .then(setData)
      .catch((e) => setError(e.status === 404 ? "Link này không còn dùng được. Hãy nhờ người chia sẻ gửi lại link mới." : e.message));
  }, [kind, token]);

  const save = async (ids) => {
    if (!user) return onLogin();
    setSaving(true);
    try {
      const body = kind === "list" ? { list_token: token, place_ids: ids } : { place_token: token };
      const r = await api.saveShared(body);
      const msg = savedMessage(r);
      setDone(msg);
      onToast(msg);
      if (r.saved) onSaved?.();
    } catch (e) {
      onToast(e.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mx-auto min-h-screen max-w-xl bg-white px-5 pb-16 pt-5 dark:bg-stone-950">
      <header className="mb-5 flex items-center justify-between">
        <button onClick={onHome} className="flex items-center gap-2" aria-label="Về MealMeal">
          <span className="grid size-9 place-items-center rounded-xl bg-orange-50 shadow-sm dark:bg-stone-900"><Mark className="size-6" /></span>
          <span className="text-lg font-extrabold tracking-tight">MealMeal</span>
        </button>
        {user ? (
          <button onClick={onHome} className="text-sm font-semibold text-brand-600">Về thư viện của tôi</button>
        ) : (
          <button onClick={onLogin} className="rounded-full bg-brand-500 px-4 py-1.5 text-sm font-bold text-white hover:bg-brand-600">Đăng nhập</button>
        )}
      </header>

      {error ? (
        <div className="py-16 text-center">
          <p className="text-lg font-extrabold">Không mở được link</p>
          <p className="mx-auto mt-1 max-w-xs text-sm text-stone-500">{error}</p>
        </div>
      ) : !data ? (
        <div className="grid place-items-center py-16"><Loader2 className="size-6 animate-spin text-brand-500" /></div>
      ) : kind === "list" ? (
        <ListView data={data} onSave={save} saving={saving} />
      ) : (
        <div className="space-y-3">
          <p className="text-sm text-stone-500">
            Quán được {data.owner.display_name || data.owner.username} chia sẻ với bạn
          </p>
          <ul><PlaceMini card={data.card} onSave={save} saving={saving} /></ul>
        </div>
      )}

      {data && !user && (
        <p className="mt-6 rounded-2xl bg-orange-50 p-3 text-center text-sm text-stone-600 dark:bg-stone-900 dark:text-stone-300">
          Đăng nhập để lưu quán này vào thư viện của bạn.
        </p>
      )}
      {done && <p role="status" className="mt-4 text-center text-sm font-semibold text-emerald-700 dark:text-emerald-400">{done}</p>}
    </div>
  );
}
