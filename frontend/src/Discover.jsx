import { useCallback, useEffect, useState } from "react";
import { Check, Compass, Loader2, Search, Users } from "lucide-react";
import { api } from "./api.js";
import { PlaceMini } from "./Lists.jsx";
import { CatArt } from "./art.jsx";

const input =
  "w-full rounded-xl border border-orange-100 bg-orange-50/60 px-3 py-2 text-sm outline-none transition focus:border-brand-500 focus:bg-white dark:border-stone-700 dark:bg-stone-900 dark:focus:bg-stone-950";

const who = (f) => f.display_name || f.username;

// Sao của từng bạn đã chấm (bạn chỉ lưu mà chưa chấm thì không hiện)
function FriendStars({ item }) {
  const rated = item.friends.filter((f) => f.stars);
  // Một bạn chấm mà không nhận xét thì dòng lý do phía trên đã nói đủ
  if (!rated.length || (rated.length === 1 && !rated[0].comment)) return null;
  return (
    <ul className="mt-2 space-y-0.5 border-t border-orange-100 pt-2 text-xs dark:border-stone-800">
      {rated.map((f) => (
        <li key={f.id} className="flex gap-1.5">
          <span className="font-semibold text-amber-500">{"★".repeat(f.stars)}</span>
          <span className="font-semibold">{who(f)}</span>
          {f.comment && <span className="min-w-0 truncate italic text-stone-500">“{f.comment}”</span>}
        </li>
      ))}
    </ul>
  );
}

export default function DiscoverPanel({ onToast, onSaved, onOpenFriends }) {
  const [city, setCity] = useState("");
  const [district, setDistrict] = useState("");
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(() => new Set());
  const [saving, setSaving] = useState(null);

  const load = useCallback(async (c, d) => {
    setBusy(true);
    try {
      setData(await api.discover(c.trim(), d.trim()));
    } catch (err) {
      onToast(err.message);
    } finally {
      setBusy(false);
    }
  }, [onToast]);

  useEffect(() => { load("", ""); }, [load]);

  const save = async (item) => {
    setSaving(item.shared_place_id);
    try {
      const { outcome } = await api.discoverSave(item.shared_place_id);
      setSaved((s) => new Set(s).add(item.shared_place_id));
      onToast(outcome === "saved" ? "Đã lưu quán vào thư viện của bạn." : "Bạn đã lưu quán này rồi.");
      if (outcome === "saved") onSaved?.();
    } catch (err) {
      onToast(err.message);
    } finally {
      setSaving(null);
    }
  };

  const filtered = !!(city.trim() || district.trim());
  const items = data?.items ?? [];

  return (
    <div className="space-y-4 pb-4">
      <form onSubmit={(e) => { e.preventDefault(); load(city, district); }} className="grid grid-cols-2 gap-2">
        <input className={input} placeholder="Thành phố (vd: TP.HCM)" aria-label="Thành phố" value={city} onChange={(e) => setCity(e.target.value)} />
        <input className={input} placeholder="Quận / khu vực (vd: Quận 4)" aria-label="Quận hoặc khu vực" value={district} onChange={(e) => setDistrict(e.target.value)} />
        <button disabled={busy} className="col-span-2 flex items-center justify-center gap-2 rounded-full bg-brand-500 py-2 text-sm font-bold text-white hover:bg-brand-600 disabled:opacity-50">
          <Search className="size-4" /> {filtered ? "Lọc theo khu vực" : "Làm mới"}
        </button>
      </form>

      {data === null ? (
        <div className="grid place-items-center py-8"><Loader2 className="size-5 animate-spin text-brand-500" /></div>
      ) : data.friends === 0 ? (
        <div className="space-y-3 py-8 text-center">
          <CatArt pose="explore" />
          <p className="text-sm text-stone-500">Khám phá hiện quán bạn bè của bạn đang lưu và chấm sao. Kết bạn trước để xem nhé.</p>
          {onOpenFriends && <button onClick={onOpenFriends} className="rounded-full bg-brand-500 px-4 py-2 text-sm font-bold text-white hover:bg-brand-600">Mở danh sách bạn bè</button>}
        </div>
      ) : items.length === 0 ? (
        <div className="py-8 text-center"><CatArt pose="sad" />
        <p className="mt-2 text-sm text-stone-500">
          {filtered ? "Chưa có quán nào của bạn bè ở khu vực này (hoặc bạn đã lưu hết rồi). Thử khu vực khác nhé." : "Chưa có quán mới nào từ bạn bè. Quán bạn đã lưu rồi và quán bạn để riêng tư sẽ không hiện ở đây."}
        </p></div>
      ) : (
        <ul className={`space-y-3 ${busy ? "opacity-60" : ""}`} aria-busy={busy}>
          {items.map((item) => {
            const done = saved.has(item.shared_place_id);
            return (
              <li key={item.shared_place_id}>
                <p className="mb-1 flex items-center gap-1.5 text-xs font-bold text-brand-600">
                  <Compass className="size-3.5" /> {item.reason}
                </p>
                <ul>
                  <PlaceMini card={item.card} onSave={done ? undefined : () => save(item)} saving={saving === item.shared_place_id} />
                </ul>
                {done && <p className="mt-1 flex items-center gap-1 text-xs font-semibold text-emerald-600"><Check className="size-3.5" /> Đã lưu vào thư viện của bạn</p>}
                <FriendStars item={item} />
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
