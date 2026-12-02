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
        address: e.place?.resolved_address || e.place?.address || "",
        place: e.place,
      });
    } else if (e.locatable) locatable += 1;
  }
  const approx = pins.filter((p) => p.approx).length;
  return { pins, exact: pins.length - approx, approx, missing: (entries || []).length - pins.length, locatable };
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
  if (!pins.length) return missing ? `Chưa quán nào có vị trí (${missing} quán).` : "Chưa có quán nào.";
  const bits = [`${pins.length} quán trên bản đồ`];
  if (approx) bits.push(`${approx} vị trí ước lượng`);
  if (missing) bits.push(`${missing} quán chưa có vị trí`);
  return bits.join(" · ");
}
