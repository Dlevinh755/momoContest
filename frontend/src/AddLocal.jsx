// Thêm quán tại chỗ, không cần link: lưu vị trí hiện tại (GPS) và/hoặc gõ địa chỉ. Tên và ghi chú để trống được.
import { useState } from "react";
import { Loader2, LocateFixed, MapPin } from "lucide-react";

const cx = (...c) => c.filter(Boolean).join(" ");

const GEO_ERROR = {
  1: "Bạn chưa cho phép dùng vị trí. Hãy nhập địa chỉ bên dưới, hoặc cho phép vị trí trong cài đặt trình duyệt.",
  2: "Chưa xác định được vị trí lúc này. Bạn thử lại hoặc nhập địa chỉ bên dưới.",
  3: "Lấy vị trí quá lâu. Bạn thử lại hoặc nhập địa chỉ bên dưới.",
};

export default function AddLocal({ onSubmit, busy }) {
  const [pos, setPos] = useState(null); // {lat, lon, accuracy}
  const [locating, setLocating] = useState(false);
  const [geoError, setGeoError] = useState("");
  const [name, setName] = useState("");
  const [address, setAddress] = useState("");
  const [note, setNote] = useState("");

  const locate = () => {
    if (!navigator.geolocation) {
      setGeoError("Thiết bị này không cho lấy vị trí. Hãy nhập địa chỉ bên dưới.");
      return;
    }
    setLocating(true);
    setGeoError("");
    navigator.geolocation.getCurrentPosition(
      (p) => {
        setPos({ lat: +p.coords.latitude.toFixed(6), lon: +p.coords.longitude.toFixed(6), accuracy: Math.round(p.coords.accuracy) });
        setLocating(false);
      },
      (e) => {
        setGeoError(GEO_ERROR[e.code] || GEO_ERROR[2]);
        setLocating(false);
      },
      { enableHighAccuracy: true, timeout: 12000, maximumAge: 30000 },
    );
  };

  const canSave = !!pos || !!address.trim();
  const field = "w-full rounded-xl border border-orange-100 bg-orange-50/60 px-3 py-2.5 outline-none focus:border-brand-500 focus:bg-white dark:border-stone-700 dark:bg-stone-900 dark:focus:bg-stone-950";

  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        if (!canSave || busy) return;
        onSubmit({ ...(pos ? { lat: pos.lat, lon: pos.lon } : {}), name: name.trim() || null, address: address.trim() || null, note: note.trim() || null })
          .then((ok) => {
            if (ok) {
              setPos(null);
              setName("");
              setAddress("");
              setNote("");
            }
          });
      }}
    >
      <button type="button" onClick={locate} disabled={locating}
        className={cx("flex w-full items-center justify-center gap-2 rounded-2xl border-2 py-3 font-bold transition disabled:opacity-60",
          pos ? "border-emerald-500 bg-emerald-50 text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-400" : "border-brand-500 text-brand-600 hover:bg-brand-50 dark:hover:bg-brand-500/10")}>
        {locating ? <Loader2 className="size-5 animate-spin" /> : pos ? <MapPin className="size-5" /> : <LocateFixed className="size-5" />}
        {locating ? "Đang lấy vị trí…" : pos ? `Đã lấy vị trí (sai số khoảng ${pos.accuracy} m). Bấm để lấy lại` : "Lưu vị trí hiện tại của tôi"}
      </button>
      {geoError && <p role="alert" className="text-sm font-medium text-rose-600">{geoError}</p>}

      <label className="block text-sm font-semibold">Địa chỉ <span className="font-normal text-stone-400">(nếu không lưu vị trí)</span>
        <input className={cx(field, "mt-1 font-normal")} value={address} maxLength={250} onChange={(e) => setAddress(e.target.value)}
          placeholder="VD: 534 Vĩnh Khánh, Quận 4" autoComplete="street-address" />
      </label>
      <label className="block text-sm font-semibold">Tên quán <span className="font-normal text-stone-400">(để trống cũng được)</span>
        <input className={cx(field, "mt-1 font-normal")} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} placeholder="Quán chưa đặt tên" />
      </label>
      <label className="block text-sm font-semibold">Ghi chú riêng <span className="font-normal text-stone-400">(chỉ mình bạn thấy)</span>
        <input className={cx(field, "mt-1 font-normal")} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} placeholder="VD: bán buổi tối, gần hẻm 12" />
      </label>
      {pos && !address.trim() && (
        <p className="text-xs text-stone-400">MealMeal sẽ thử tra địa chỉ từ vị trí này bằng OpenStreetMap. Chưa có địa chỉ thì quán chỉ mình bạn thấy, chưa gửi cho bạn bè được.</p>
      )}
      <button disabled={!canSave || busy}
        className="flex w-full items-center justify-center gap-2 rounded-full bg-brand-500 py-3.5 font-bold text-white shadow-lg shadow-brand-500/30 transition hover:bg-brand-600 disabled:opacity-40 disabled:shadow-none">
        {busy && <Loader2 className="size-5 animate-spin" />} Lưu quán này
      </button>
    </form>
  );
}
