// Logic thuần cho bản đồ quán đã lưu: chọn quán nào có ghim, ghim chính xác hay ước lượng, nói gì với người dùng.
// Tách riêng để test bằng `node --test` (phần vẽ Leaflet nằm ở MapView.jsx).

export const HCM = [10.776, 106.7]; // tâm mặc định khi chưa có ghim nào (TP.HCM, thị trường đầu tiên)

const valid = (g) => g && Number.isFinite(g.lat) && Number.isFinite(g.lon) && Math.abs(g.lat) <= 90 && Math.abs(g.lon) <= 180;

/** entries (từ toEntries) → { pins, exact, approx, missing, locatable }.
 *  Ghim chỉ có khi server trả `geo` hợp lệ: "exact" (resolver / GPS / link Maps / chi nhánh đã chọn) hoặc
 *  "approx" (OSM tra từ địa chỉ). Quán chưa có vị trí KHÔNG bị vẽ như ghim chính xác: chỉ được đếm. */
export function mapPins(entries) {
  const pins = [];
  let locatable = 0;
  for (const e of entries || []) {
    if (valid(e.geo)) {
      pins.push({
        id: e.id,
        key: e.key,
        lat: e.geo.lat,
        lon: e.geo.lon,
        approx: e.geo.precision === "approx",
        name: e.place?.name || "Chưa rõ tên quán",
        category: e.place?.category || null,
        thumb: e.job?.result?.thumbnail || null,
        address: e.place?.resolved_address || e.place?.address || "",
        place: e.place,
      });
    } else if (e.locatable) locatable += 1;
  }
  const approx = pins.filter((p) => p.approx).length;
  return { pins, exact: pins.length - approx, approx, missing: (entries || []).length - pins.length, locatable };
}

/** Kết quả của navigator.geolocation → { lat, lon, acc } (acc = sai số, mét), hoặc null nếu không hợp lệ.
 *  Vị trí người dùng chỉ sống trong trình duyệt để vẽ chấm "Bạn ở đây", không gửi lên server. */
export function userPosition(pos) {
  const c = pos?.coords;
  if (!c || !valid({ lat: c.latitude, lon: c.longitude })) return null;
  return { lat: c.latitude, lon: c.longitude, acc: Number.isFinite(c.accuracy) && c.accuracy > 0 ? c.accuracy : 0 };
}

/** Lý do (tiếng Việt) khi không lấy được vị trí; code theo GeolocationPositionError (1 = từ chối). */
export function geoProblem(err) {
  if (err?.code === 1) return "Bạn đã chặn quyền vị trí. Bật lại trong cài đặt trình duyệt để thấy mình trên bản đồ.";
  if (err?.code === 3) return "Lấy vị trí quá lâu, thử lại sau.";
  return "Không xác định được vị trí của bạn lúc này.";
}

/** [[minLat, minLon], [maxLat, maxLon]] ôm hết các ghim, hoặc null nếu không có ghim. */
export function boundsOf(pins) {
  if (!pins.length) return null;
  const lats = pins.map((p) => p.lat);
  const lons = pins.map((p) => p.lon);
  return [[Math.min(...lats), Math.min(...lons)], [Math.max(...lats), Math.max(...lons)]];
}

/** Câu trạng thái dưới tiêu đề bản đồ. */
export function mapSummary({ pins, approx, missing }) {
  if (!pins.length) return missing ? `${missing} quán chưa có vị trí` : "Chưa có quán";
  const bits = [`${pins.length} quán`];
  if (approx) bits.push(`${approx} ước lượng`);
  if (missing) bits.push(`${missing} chưa có vị trí`);
  return bits.join(", ");
}
