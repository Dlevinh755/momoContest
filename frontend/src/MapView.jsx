// Bản đồ các quán đã lưu (Leaflet + OpenStreetMap). Tải lười: chỉ nạp khi mở tờ "Bản đồ".
// Chỉ vẽ quán của chính người dùng. Ghim đặc = vị trí chính xác; ghim viền đứt = ước lượng từ địa chỉ (có thể lệch).
import { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Loader2, LocateFixed } from "lucide-react";
import { api } from "./api.js";
import { HCM, boundsOf, mapPins, mapSummary } from "./mapPins.js";
import { mapsUrl } from "./placeText.js";

// Đổi nhà cung cấp tile qua biến môi trường khi lượng dùng tăng (chính sách tile công cộng của OSM: có ghi công, không dùng nặng)
const TILE_URL = import.meta.env.VITE_TILE_URL || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const ATTRIBUTION = import.meta.env.VITE_TILE_ATTRIBUTION || '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';

function pinIcon(approx) {
  const fill = approx ? "#fff" : "#ff6a1f";
  const stroke = "#ff6a1f";
  const dash = approx ? 'stroke-dasharray="3 2.5"' : "";
  return L.divIcon({
    className: "",
    iconSize: [30, 38],
    iconAnchor: [15, 36],
    popupAnchor: [0, -32],
    html: `<svg width="30" height="38" viewBox="0 0 30 38" aria-hidden="true">
      <path d="M15 36C15 36 3 22.5 3 14.5a12 12 0 0 1 24 0C27 22.5 15 36 15 36z" fill="${fill}" stroke="${stroke}" stroke-width="2.4" ${dash}/>
      <circle cx="15" cy="14.5" r="4.5" fill="${approx ? stroke : "#fff"}"/></svg>`,
  });
}

function popupNode(pin, onOpen) {
  const root = document.createElement("div");
  root.style.minWidth = "11rem";
  const name = document.createElement("strong");
  name.textContent = pin.name;
  root.append(name);
  if (pin.address) {
    const a = document.createElement("div");
    a.style.cssText = "margin-top:2px;font-size:12px;color:#57534e";
    a.textContent = pin.address;
    root.append(a);
  }
  if (pin.approx) {
    const n = document.createElement("div");
    n.style.cssText = "margin-top:4px;font-size:11px;color:#b45309";
    n.textContent = "Vị trí ước lượng từ địa chỉ, có thể lệch.";
    root.append(n);
  }
  const row = document.createElement("div");
  row.style.cssText = "margin-top:8px;display:flex;gap:12px;align-items:center";
  const open = document.createElement("button");
  open.type = "button";
  open.textContent = "Xem thẻ quán";
  open.style.cssText = "font-weight:700;color:#ea580c;background:none;border:0;padding:0;cursor:pointer";
  open.onclick = () => onOpen(pin);
  const maps = document.createElement("a");
  maps.href = mapsUrl(pin.place);
  maps.target = "_blank";
  maps.rel = "noreferrer";
  maps.textContent = "Mở Google Maps";
  maps.style.cssText = "font-size:12px;color:#78716c";
  row.append(open, maps);
  root.append(row);
  return root;
}

export default function MapView({ entries, onOpenEntry, onReload, onToast }) {
  const box = useRef(null);
  const map = useRef(null);
  const layer = useRef(null);
  const fitted = useRef(-1);
  const [locating, setLocating] = useState(false);
  const info = useMemo(() => mapPins(entries), [entries]);

  // Khởi tạo bản đồ một lần
  useEffect(() => {
    const m = L.map(box.current, { zoomControl: true, attributionControl: true }).setView(HCM, 12);
    L.tileLayer(TILE_URL, { maxZoom: 19, attribution: ATTRIBUTION }).addTo(m);
    layer.current = L.layerGroup().addTo(m);
    map.current = m;
    const fix = () => m.invalidateSize();
    const t = setTimeout(fix, 350); // tờ trượt vào xong mới biết kích thước thật
    const ro = new ResizeObserver(fix);
    ro.observe(box.current);
    return () => {
      clearTimeout(t);
      ro.disconnect();
      m.remove();
      map.current = null;
    };
  }, []);

  // Vẽ lại ghim khi danh sách quán đổi; chỉ co giãn khung nhìn khi số ghim đổi (không giật bản đồ khi người dùng đang xem)
  useEffect(() => {
    if (!map.current) return;
    layer.current.clearLayers();
    for (const pin of info.pins) {
      L.marker([pin.lat, pin.lon], { icon: pinIcon(pin.approx), title: pin.name, riseOnHover: true })
        .bindPopup(() => popupNode(pin, (p) => onOpenEntry(p.key)))
        .addTo(layer.current);
    }
    if (fitted.current !== info.pins.length) {
      fitted.current = info.pins.length;
      const b = boundsOf(info.pins);
      if (!b) map.current.setView(HCM, 12);
      else if (info.pins.length === 1) map.current.setView(b[0], 16);
      else map.current.fitBounds(b, { padding: [40, 40], maxZoom: 16 });
    }
  }, [info.pins, onOpenEntry]);

  // Tra vị trí ước lượng (OSM) cho các quán có địa chỉ mà chưa có toạ độ, từng nhóm nhỏ cho đến hết
  const locate = async () => {
    setLocating(true);
    let located = 0;
    try {
      for (let i = 0; i < 60; i++) {
        const r = await api.locatePlaces();
        located += r.located;
        await onReload();
        if (!r.remaining || (!r.located && !r.missed)) break;
      }
      onToast(located ? `Đã tìm được vị trí cho ${located} quán.` : "Không tìm được vị trí nào từ địa chỉ.");
    } catch (e) {
      onToast(e.message || "Không tra được vị trí lúc này.");
    } finally {
      setLocating(false);
    }
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col gap-2 pb-3">
      <div className="flex items-center justify-between gap-3 px-1 pt-1">
        <p className="text-sm text-stone-600 dark:text-stone-300" aria-live="polite">{mapSummary(info)}</p>
        {info.locatable > 0 && (
          <button onClick={locate} disabled={locating}
            className="flex shrink-0 items-center gap-1.5 rounded-full bg-brand-500 px-3 py-1.5 text-xs font-bold text-white hover:bg-brand-600 disabled:opacity-60">
            {locating ? <Loader2 className="size-3.5 animate-spin" /> : <LocateFixed className="size-3.5" />}
            {locating ? "Đang tìm…" : `Tìm vị trí cho ${info.locatable} quán`}
          </button>
        )}
      </div>
      <div ref={box} role="application" aria-label="Bản đồ các quán đã lưu"
        className="relative z-0 min-h-[18rem] flex-1 overflow-hidden rounded-2xl border border-orange-100 dark:border-stone-700" />
      <p className="flex flex-wrap items-center gap-x-4 gap-y-1 px-1 text-xs text-stone-500">
        <span className="flex items-center gap-1.5"><i className="inline-block size-3 rounded-full bg-brand-500" /> Vị trí chính xác</span>
        <span className="flex items-center gap-1.5"><i className="inline-block size-3 rounded-full border-2 border-dashed border-brand-500 bg-white" /> Ước lượng từ địa chỉ (OpenStreetMap), có thể lệch</span>
      </p>
    </div>
  );
}
