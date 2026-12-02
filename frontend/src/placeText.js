// Hiển thị thông tin quán (giá, địa chỉ, link bản đồ) dùng chung cho thẻ quán, trang list và trang chia sẻ.

// Giá viết gọn: "55k–67k", "từ 35k". Không có số thì dùng chữ nếu đủ ngắn.
export function formatPrice(p) {
  const k = (v) => (v >= 1_000_000 ? `${+(v / 1_000_000).toFixed(1)}tr` : `${Math.round(v / 1000)}k`);
  if (p.price_min && p.price_max && p.price_min !== p.price_max) return `${k(p.price_min)}–${k(p.price_max)}`;
  if (p.price_min && !p.price_max) return `từ ${k(p.price_min)}`;
  if (p.price_max && !p.price_min) return `dưới ${k(p.price_max)}`;
  if (p.price_min) return k(p.price_min);
  const t = (p.price_range || "").trim();
  return t && t.length <= 14 ? t : null;
}

export function placeAddress(p) {
  return p.resolved_address || [p.address, p.district, p.city].filter(Boolean).join(", ");
}

export function mapsUrl(p) {
  if (p.maps_url) return p.maps_url;
  // Quán thêm tại chỗ (không có place_id) mà có toạ độ: mở đúng điểm đã lưu, chính xác hơn tìm theo tên
  if (!p.place_id && Number.isFinite(p.lat) && Number.isFinite(p.lon))
    return `https://www.google.com/maps/search/?api=1&query=${p.lat},${p.lon}`;
  const q = [p.resolved_name || p.name, p.resolved_address || p.address, p.district, p.city].filter(Boolean).join(", ");
  const id = p.place_id?.startsWith("google:") ? `&query_place_id=${p.place_id.slice(7)}` : "";
  return `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(q)}${id}`;
}
