import { useEffect, useState } from "react";
import { Compass, Loader2, Search } from "lucide-react";
import { api } from "./api.js";

export default function DiscoverPanel({ onToast }) {
  const [city, setCity] = useState("");
  const [district, setDistrict] = useState("");
  const [items, setItems] = useState(null);
  const [busy, setBusy] = useState(false);
  const load = async (e) => {
    e?.preventDefault(); setBusy(true);
    try { setItems(await api.discover(city.trim(), district.trim())); }
    catch (err) { onToast(err.message); }
    finally { setBusy(false); }
  };
  useEffect(() => { load(); }, []);
  return <div className="space-y-4 pb-4">
    <form onSubmit={load} className="grid grid-cols-2 gap-2">
      <input className="rounded-xl border border-orange-100 bg-orange-50/60 px-3 py-2 text-sm dark:border-stone-700 dark:bg-stone-900" placeholder="Thành phố" value={city} onChange={(e) => setCity(e.target.value)} />
      <input className="rounded-xl border border-orange-100 bg-orange-50/60 px-3 py-2 text-sm dark:border-stone-700 dark:bg-stone-900" placeholder="Quận / khu vực" value={district} onChange={(e) => setDistrict(e.target.value)} />
      <button className="col-span-2 flex items-center justify-center gap-2 rounded-full bg-brand-500 py-2 text-sm font-bold text-white"><Search className="size-4" />Lọc khu vực</button>
    </form>
    {busy || items === null ? <div className="grid place-items-center py-8"><Loader2 className="size-5 animate-spin text-brand-500" /></div> : items.length ? <ul className="space-y-3">{items.map((x) => <li key={x.shared_place_id} className="rounded-2xl border border-orange-100 p-4 dark:border-stone-800"><div className="flex items-start gap-3"><Compass className="mt-1 size-5 shrink-0 text-brand-500" /><div className="min-w-0"><h3 className="font-bold">{x.place.name}</h3><p className="text-sm text-stone-500">{x.place.address || x.place.district}{x.place.city ? ` · ${x.place.city}` : ""}</p><p className="mt-2 text-xs font-semibold text-brand-600">{x.reason}</p><p className="mt-1 text-xs text-stone-400">@{x.friend.username}</p>{x.place.dishes?.length > 0 && <p className="mt-2 text-sm">{x.place.dishes.join(" · ")}</p>}</div></div></li>)}</ul> : <p className="py-10 text-center text-sm text-stone-500">Chưa có quán bạn bè đang chia sẻ phù hợp. Kết bạn thêm hoặc thử khu vực khác.</p>}
  </div>;
}
