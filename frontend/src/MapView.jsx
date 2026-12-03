// Bản đồ các quán đã lưu (Leaflet + OpenStreetMap). Tải lười: chỉ nạp khi mở tờ "Bản đồ".
// Chỉ vẽ quán của chính người dùng. Ghim đặc = vị trí chính xác; ghim viền đứt = ước lượng từ địa chỉ (có thể lệch).
import { useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Loader2, LocateFixed, Navigation } from "lucide-react";
import { api } from "./api.js";
import { HCM, boundsOf, geoProblem, mapPins, mapSummary, userPosition } from "./mapPins.js";
import { placeArtUrl } from "./art.jsx";
import { mapsUrl } from "./placeText.js";

// Đổi nhà cung cấp tile qua biến môi trường khi lượng dùng tăng (chính sách tile công cộng của OSM: có ghi công, không dùng nặng)
const TILE_URL = import.meta.env.VITE_TILE_URL || "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const ATTRIBUTION = import.meta.env.VITE_TILE_ATTRIBUTION || '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';

// Ghim = ảnh vuông bo góc của quán + tên bên dưới. Viền trắng = vị trí chính xác; viền cam đứt = ước lượng từ địa chỉ.
function pinIcon(pin) {
  const root = document.createElement("div");
  root.style.cssText = "display:flex;flex-direction:column;align-items:center;width:88px;pointer-events:auto";
  const img = document.createElement("img");
  img.src = pin.thumb || placeArtUrl(pin.category, pin.name);
  img.alt = "";
  img.referrerPolicy = "no-referrer";
  img.onerror = () => { img.onerror = null; img.src = placeArtUrl(pin.category, pin.name); };
  img.style.cssText = `width:46px;height:46px;border-radius:15px;object-fit:cover;background:#fff;box-shadow:0 3px 10px rgba(0,0,0,.3);` +
    (pin.approx ? "border:3px dashed #f04e16;opacity:.92" : "border:3px solid #fff");
  const label = document.createElement("span");
  label.textContent = pin.name;
  label.style.cssText = "margin-top:3px;max-width:88px;text-align:center;font:800 11px/1.15 'Be Vietnam Pro',sans-serif;color:#000;" +
    "text-shadow:0 0 3px #fff,0 0 3px #fff,0 0 3px #fff,0 0 4px #fff;overflow:hidden;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical";
  root.append(img, label);
  return L.divIcon({ className: "", iconSize: [88, 72], iconAnchor: [44, 23], popupAnchor: [0, -26], html: root });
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
    n.textContent = "Vị trí ước lượng, có thể lệch.";
    root.append(n);
  }
  const row = document.createElement("div");
  row.style.cssText = "margin-top:8px;display:flex;gap:12px;align-items:center";
  const open = document.createElement("button");
  open.type = "button";
  open.textContent = "Xem quán";
  open.style.cssText = "font-weight:700;color:#ea580c;background:none;border:0;padding:0;cursor:pointer";
  open.onclick = () => onOpen(pin);
  const maps = document.createElement("a");
  maps.href = mapsUrl(pin.place);
  maps.target = "_blank";
  maps.rel = "noreferrer";
  maps.textContent = "Google Maps";
  maps.style.cssText = "font-size:12px;color:#78716c";
  row.append(open, maps);
  root.append(row);
  return root;
}

/** `focus` = { key, n }: bay tới ghim của quán `key` rồi mở popup (n tăng mỗi lần để bấm lại cùng quán vẫn bay).
 *  `autoLocate` = false: chưa xin quyền vị trí cho tới khi người dùng bấm nút định vị (bản desktop mount bản đồ ngay khi vào app). */
export default function MapView({ entries, onOpenEntry, onReload, onToast, focus = null, autoLocate = true, className = "pb-3" }) {
  const box = useRef(null);
  const map = useRef(null);
  const layer = useRef(null);
  const markers = useRef(new Map());
  const [watching, setWatching] = useState(autoLocate);
  const fitted = useRef(-1);
  const meDot = useRef(null);
  const meAcc = useRef(null);
  const centeredOnMe = useRef(false);
  const [locating, setLocating] = useState(false);
  const [me, setMe] = useState(null);         // vị trí hiện tại của người dùng (chỉ ở trình duyệt, không gửi server)
  const [geoErr, setGeoErr] = useState("");
  const info = useMemo(() => mapPins(entries), [entries]);

  // Khởi tạo bản đồ một lần
  useEffect(() => {
    const m = L.map(box.current, { zoomControl: false, attributionControl: true }).setView(HCM, 12);
    L.control.zoom({ position: "topright" }).addTo(m);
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
    markers.current.clear();
    for (const pin of info.pins) {
      const mk = L.marker([pin.lat, pin.lon], { icon: pinIcon(pin), title: pin.name, riseOnHover: true })
        .bindPopup(() => popupNode(pin, (p) => onOpenEntry(p.key)))
        .addTo(layer.current);
      markers.current.set(pin.key, mk);
    }
    if (fitted.current !== info.pins.length) {
      fitted.current = info.pins.length;
      const b = boundsOf(info.pins);
      if (!b) map.current.setView(HCM, 12);
      else if (info.pins.length === 1) map.current.setView(b[0], 16);
      else map.current.fitBounds(b, { padding: [40, 40], maxZoom: 16 });
    }
  }, [info.pins, onOpenEntry]);

  // Bấm một thẻ quán ở cột danh sách: bay tới ghim và mở popup (quán chưa có vị trí thì không làm gì)
  useEffect(() => {
    const mk = focus && markers.current.get(focus.key);
    const m = map.current;
    if (!mk || !m) return;
    const to = mk.getLatLng();
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    m.once("moveend", () => mk.openPopup());
    if (reduce) m.setView(to, Math.max(m.getZoom(), 16), { animate: false });
    else m.flyTo(to, Math.max(m.getZoom(), 16), { duration: 0.8 });
  }, [focus]);

  // Theo dõi vị trí hiện tại của người dùng. Từ chối quyền hoặc không có GPS thì bản đồ vẫn dùng bình thường.
  useEffect(() => {
    if (!watching) return undefined;
    if (!navigator.geolocation) {
      setGeoErr("Trình duyệt này không hỗ trợ định vị.");
      return undefined;
    }
    const id = navigator.geolocation.watchPosition(
      (pos) => {
        const p = userPosition(pos);
        if (p) { setMe(p); setGeoErr(""); }
      },
      (err) => setGeoErr(geoProblem(err)),
      { enableHighAccuracy: false, maximumAge: 30000, timeout: 20000 },
    );
    return () => navigator.geolocation.clearWatch(id);
  }, [watching]);

  // Vẽ chấm xanh "Bạn ở đây" + vòng sai số; di chuyển chấm có sẵn thay vì vẽ lại. Chưa có quán nào thì đưa bản đồ về chỗ người dùng.
  useEffect(() => {
    const m = map.current;
    if (!m || !me) return;
    const at = [me.lat, me.lon];
    if (!meDot.current) {
      meAcc.current = L.circle(at, { radius: me.acc || 1, color: "#2563eb", weight: 1, fillColor: "#3b82f6", fillOpacity: 0.12, interactive: false }).addTo(m);
      meDot.current = L.circleMarker(at, { radius: 8, color: "#fff", weight: 3, fillColor: "#2563eb", fillOpacity: 1, pane: "markerPane" })
        .bindTooltip("Bạn đang ở đây", { direction: "top", offset: [0, -8] }).addTo(m);
    } else {
      meAcc.current.setLatLng(at).setRadius(me.acc || 1);
      meDot.current.setLatLng(at);
    }
    if (!centeredOnMe.current && !info.pins.length) m.setView(at, 15);
    centeredOnMe.current = true;
  }, [me, info.pins.length]);

  const goToMe = () => {
    if (me) {
      map.current?.setView([me.lat, me.lon], Math.max(map.current.getZoom(), 15));
      return;
    }
    if (!watching) setWatching(true); // lần bấm đầu mới xin quyền vị trí
    else onToast(geoErr || "Đang lấy vị trí của bạn…");
  };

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
    <div className={`relative isolate flex min-h-0 flex-1 ${className}`}>
      <div ref={box} role="application" aria-label="Bản đồ các quán đã lưu"
        className="min-h-[18rem] flex-1 overflow-hidden rounded-[2rem] bg-paper" />
      <p aria-live="polite" className="absolute left-3 top-3 z-[800] max-w-[62%] rounded-full bg-paper px-4 py-2 text-sm font-bold shadow-lg">{mapSummary(info)}</p>
      {info.approx > 0 && (
        <p className="absolute left-3 top-[3.75rem] z-[800] flex items-center gap-1.5 rounded-full bg-paper px-3.5 py-1.5 text-xs font-bold shadow-lg">
          <i className="inline-block size-3 rounded-[0.3rem] border-2 border-dashed border-brand-500 bg-paper" />Ước lượng từ địa chỉ
        </p>
      )}
      {info.locatable > 0 && (
        <button onClick={locate} disabled={locating}
          className="absolute bottom-8 left-1/2 z-[800] flex -translate-x-1/2 items-center gap-2 whitespace-nowrap rounded-full bg-black px-5 py-3 text-sm font-extrabold text-white shadow-xl disabled:opacity-70">
          {locating ? <Loader2 className="size-4 animate-spin" /> : <LocateFixed className="size-4" />}
          {locating ? "Đang tìm" : `Tìm vị trí ${info.locatable} quán`}
        </button>
      )}
      <button type="button" onClick={goToMe} aria-label="Về vị trí của tôi"
        className={`absolute bottom-8 right-3 z-[800] grid size-12 place-items-center rounded-full bg-paper shadow-xl ${me ? "text-blue-600" : "text-muted"}`}>
        <Navigation className="size-5" />
      </button>
    </div>
  );
}
