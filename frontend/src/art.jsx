// Ảnh minh hoạ của app (frontend/public/img): avatar, ảnh mặc định của quán, mèo cho màn hình trống, icon điều hướng.
// Tên file theo NỘI DUNG; muốn đổi ảnh chỉ cần thay file cùng tên.

// ART_VERSION: tăng số này mỗi khi thay ảnh (tên file giữ nguyên) để trình duyệt tải lại thay vì dùng bản cũ trong bộ nhớ đệm
const ART_VERSION = 2;
const art = (name) => `/img/${name}.webp?v=${ART_VERSION}`;

const hashOf = (s) => [...String(s || "?")].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);

export const AVATARS = 8;

/** Avatar ổn định theo tên: cùng một tên luôn ra cùng một con vật. */
export function UserAvatar({ name, className = "size-10" }) {
  return (
    <img src={art(`avatar-${(hashOf(name) % AVATARS) + 1}`)} alt="" loading="lazy" draggable="false"
      className={`${className} shrink-0 rounded-full bg-orange-50 object-cover`} />
  );
}

// Loại quán (App.jsx CATEGORY) → ảnh mặc định. Quán chưa phân loại: chọn theo tên cho ổn định giữa các lần tải.
const PLACE_BY_CATEGORY = {
  "cafe": "place-cafe", "trà sữa": "place-trasua", "quán ăn": "place-quanan", "nhà hàng": "place-nhahang",
  "ăn vặt": "place-anvat", "lẩu nướng": "place-launuong", "bar": "place-bar", "tiệm bánh": "place-tiembanh",
};
const PLACE_ALL = Object.values(PLACE_BY_CATEGORY);

/** URL ảnh mặc định của quán (cùng quy tắc với PlaceArt), dùng ngoài React như ghim bản đồ. */
export function placeArtUrl(label, seed) {
  return art(PLACE_BY_CATEGORY[(label || "").toLowerCase()] || PLACE_ALL[hashOf(seed) % PLACE_ALL.length]);
}

export function PlaceArt({ label, seed, className = "" }) {
  return <img src={placeArtUrl(label, seed)} alt="" loading="lazy" draggable="false" className={`object-cover ${className}`} />;
}

/** Mèo cho màn hình trống: wait | happy | sad | eating | chat | friends | explore */
export function CatArt({ pose = "eating", className = "mx-auto h-28 w-auto" }) {
  return <img src={art(`cat-${pose}`)} alt="" loading="lazy" draggable="false" className={className} />;
}

/** Icon điều hướng: nét xám khi chưa chọn, đặc màu cam khi đang chọn. name: home | chat | friends | discover | account */
export function NavIcon({ name, active = false, className = "size-7" }) {
  return <img src={`/img/nav-${name}${active ? "-on" : ""}.png`} alt="" draggable="false" className={`${className} ${name === "friends" ? "scale-[1.35]" : ""}`} />;
}
