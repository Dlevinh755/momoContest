// Xác nhận quán / chọn lại chi nhánh. Nội dung của tờ trượt "Kiểm tra quán" và nhãn trạng thái trên thẻ quán.
import { useState } from "react";
import { Check, Loader2, MapPin, ShieldCheck } from "lucide-react";
import { originLabel } from "./places.js";

const cx = (...c) => c.filter(Boolean).join(" ");

/** Nhãn nhỏ trên thẻ: chưa xác nhận (bấm để kiểm tra) / bạn đã xác nhận / bạn bè đã chọn chi nhánh. 'auto' không hiện gì. */
export function ConfirmBadge({ entry, onOpen }) {
  const state = entry.confirmation;
  if (state === "unconfirmed")
    return (
      <button type="button" onClick={onOpen} title="MealMeal chưa chắc đây đúng quán/chi nhánh. Bấm để kiểm tra."
        className="mt-1 inline-flex items-center gap-1 rounded-full bg-amber-100 px-2 py-0.5 text-xs font-bold text-amber-800 hover:bg-amber-200 dark:bg-amber-500/15 dark:text-amber-400">
        Chưa xác nhận · Kiểm tra
      </button>
    );
  if (state === "user" || state === "friend")
    return (
      <span className="mt-1 inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-xs font-semibold text-emerald-700 dark:bg-emerald-500/10 dark:text-emerald-400">
        <ShieldCheck className="size-3.5" />
        {state === "user" ? "Bạn đã xác nhận" : "Bạn bè đã chọn chi nhánh"}
      </span>
    );
  return null;
}

/** Nhãn nguồn của quán không có video: "Bạn tự thêm" / "Từ Google Maps" / "Bạn bè chia sẻ". */
export function OriginBadge({ entry }) {
  const label = originLabel(entry.origin);
  if (!label) return null;
  return (
    <span className="mt-1 inline-flex items-center gap-1 rounded-full bg-sky-50 px-2 py-0.5 text-xs font-semibold text-sky-700 dark:bg-sky-500/10 dark:text-sky-400">
      <MapPin className="size-3.5" /> {label}
    </span>
  );
}

/** Nội dung tờ trượt. Mỗi hành động gọi onAction(loại, tham số) và trả true khi thành công. */
export function PlaceFixBody({ entry, onAction, onClose }) {
  const p = entry.place;
  const own = !!entry.origin; // quán thêm tại chỗ / từ link Maps: không có gợi ý chi nhánh, chỉ sửa thông tin của chính mình
  const cands = own ? [] : p.candidates || [];
  const [busy, setBusy] = useState(false);
  const [manual, setManual] = useState(own);
  const [name, setName] = useState(own && p.name === "Quán chưa đặt tên" ? "" : p.name || "");
  const [address, setAddress] = useState(p.resolved_address || p.address || "");
  const [note, setNote] = useState(entry.note || "");

  const run = async (kind, arg) => {
    setBusy(true);
    try {
      if (await onAction(kind, arg)) onClose();
    } finally {
      setBusy(false);
    }
  };
  const field = "w-full rounded-xl border border-orange-100 bg-orange-50/60 px-3 py-2.5 outline-none focus:border-brand-500 focus:bg-white dark:border-stone-700 dark:bg-stone-900 dark:focus:bg-stone-950";
  const confirmed = entry.confirmation === "user";

  return (
    <div className="space-y-4">
      <p className="text-sm leading-relaxed text-stone-600 dark:text-stone-300">
        {own
          ? "Bổ sung tên, địa chỉ hoặc ghi chú cho quán này. Vị trí đã lưu được giữ nguyên."
          : entry.confirmation === "unconfirmed"
          ? "MealMeal chưa chắc đây đúng quán hoặc đúng chi nhánh. Chọn đúng chỗ bên dưới, hoặc sửa tay nếu không có trong gợi ý."
          : "Chọn chi nhánh khác nếu kết quả hiện tại chưa đúng. Lựa chọn này chỉ áp dụng cho thư viện của bạn."}
      </p>

      {cands.length > 0 && (
        <div className="space-y-2">
          <p className="text-xs font-bold uppercase tracking-wide text-stone-400">Gợi ý gần nhất</p>
          {cands.map((c, i) => {
            const current = c.place_id && c.place_id === p.place_id;
            return (
              <button key={c.place_id || i} type="button" disabled={busy} onClick={() => run("pick", i)}
                className={cx("flex w-full items-start gap-2 rounded-2xl border p-3 text-left transition hover:border-brand-500 disabled:opacity-60",
                  current ? "border-brand-500 bg-brand-50/60 dark:bg-brand-500/10" : "border-orange-100 dark:border-stone-700")}>
                <MapPin className="mt-0.5 size-4 shrink-0 text-brand-500" />
                <span className="min-w-0 flex-1">
                  <span className="block font-bold leading-snug">{c.name || p.name}</span>
                  {c.address && <span className="block text-sm text-stone-500 dark:text-stone-400">{c.address}</span>}
                </span>
                {current && <span className="shrink-0 rounded-full bg-brand-500 px-2 py-0.5 text-xs font-bold text-white">Đang dùng</span>}
              </button>
            );
          })}
        </div>
      )}

      {!confirmed && !own && (
        <button type="button" disabled={busy} onClick={() => run("confirm")}
          className="flex w-full items-center justify-center gap-2 rounded-full border border-brand-500 py-2.5 text-sm font-bold text-brand-600 hover:bg-brand-50 disabled:opacity-50 dark:hover:bg-brand-500/10">
          <Check className="size-4" /> Giữ nguyên kết quả này, tôi đã kiểm tra
        </button>
      )}

      {manual ? (
        <form
          className="space-y-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (own) run("manual", { name: name.trim() || null, address: address.trim() || null, note: note.trim() });
            else if (name.trim() || address.trim()) run("manual", { name: name.trim(), address: address.trim() });
          }}
        >
          <label className="block text-sm font-semibold">Tên quán
            <input className={cx(field, "mt-1 font-normal")} value={name} maxLength={120} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="block text-sm font-semibold">Địa chỉ
            <input className={cx(field, "mt-1 font-normal")} value={address} maxLength={250} onChange={(e) => setAddress(e.target.value)} />
          </label>
          {own && (
            <label className="block text-sm font-semibold">Ghi chú riêng
              <input className={cx(field, "mt-1 font-normal")} value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
            </label>
          )}
          {!own && <p className="text-xs text-stone-400">Sửa địa chỉ thì vị trí cũ trên bản đồ được bỏ; nút Maps sẽ tìm theo tên và địa chỉ mới.</p>}
          <button disabled={busy || !(name.trim() || address.trim() || (own && note !== (entry.note || "")))}
            className="flex w-full items-center justify-center gap-2 rounded-full bg-brand-500 py-3 font-bold text-white hover:bg-brand-600 disabled:opacity-40">
            {busy && <Loader2 className="size-4 animate-spin" />} Lưu chỉnh sửa
          </button>
        </form>
      ) : (
        <button type="button" onClick={() => setManual(true)} className="text-sm font-semibold text-stone-500 underline hover:text-brand-600">
          Không có trong gợi ý? Sửa tay tên và địa chỉ
        </button>
      )}

      {entry.correction && !own && (
        <button type="button" disabled={busy} onClick={() => run("clear")}
          className="block text-sm font-semibold text-stone-400 hover:text-rose-600 disabled:opacity-50">
          Bỏ lựa chọn của tôi, quay về kết quả của AI
        </button>
      )}
    </div>
  );
}
