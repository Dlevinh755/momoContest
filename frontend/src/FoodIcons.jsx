// Bộ icon món ăn tối giản (vẽ lại từ "Minimalist Vietnamese Placeholder Set"): ô cam bo tròn, nét xám đậm + kem.
// Dùng làm ảnh mặc định khi quán chưa có ảnh, ô danh mục và nhãn loại quán.

const ORANGE = "#ea580c";
const DARK = "#4a4a4a";
const CREAM = "#f6f0df";

const GLYPHS = {
  // Bát có đũa: quán ăn, phở, bún
  bowl: (
    <>
      <path d="M26.5 13v9.5a5.5 5.5 0 0 0 11 0V13" fill="none" stroke={DARK} strokeWidth="3.6" strokeLinecap="round" />
      <path d="M14 30h36c0 10.5-7.6 18-18 18S14 40.5 14 30Z" fill={DARK} />
    </>
  ),
  // Bánh mì
  banhmi: (
    <>
      <path d="M13 29c0-6 5-9 19-9s19 3 19 9v2H13Z" fill={DARK} />
      <path d="M23 24.5l2.4 4M31 23.5l2.4 5M39 24.5l2.4 4" stroke={ORANGE} strokeWidth="2.2" strokeLinecap="round" />
      <rect x="12" y="34" width="40" height="3.6" rx="1.8" fill={DARK} />
      <path d="M14 41h36v1.5C50 47 46 50 32 50s-18-3-18-7.5Z" fill={DARK} />
    </>
  ),
  // Nhà hàng: nắp đậy món + đĩa, kèm miếng bánh
  dome: (
    <>
      <path d="M12.5 17.5h24L24.5 41Z" fill={CREAM} stroke={DARK} strokeWidth="3" strokeLinejoin="round" />
      <path d="M34 44a10 10 0 0 1 20 0Z" fill={DARK} />
      <rect x="10" y="47" width="44" height="2.6" rx="1.3" fill={DARK} />
    </>
  ),
  // Ăn vặt: gỏi cuốn
  roll: (
    <>
      <g transform="rotate(-38 31 36)">
        <rect x="11" y="27" width="40" height="18" rx="9" fill={CREAM} />
        <path d="M27 27.5v17M36 27.5v17" stroke={ORANGE} strokeWidth="2.4" />
      </g>
      <path d="M41 21l5-9M44.5 24.5l8-6M38 18.5l1.5-7" stroke={CREAM} strokeWidth="3" strokeLinecap="round" />
      <circle cx="13.5" cy="20.5" r="4.5" fill={CREAM} />
      <path d="M44 47v2a4 4 0 0 0 8 0v-2" fill="none" stroke={CREAM} strokeWidth="3" strokeLinecap="round" />
    </>
  ),
  // Đồ uống đá: trà sữa, cafe, bar
  drink: (
    <>
      <path d="M17 15h22l-2.6 36H19.6Z" fill="none" stroke={CREAM} strokeWidth="3" strokeLinejoin="round" />
      <path d="M18.4 33h19.2l-1.5 18H19.9Z" fill={CREAM} opacity=".4" />
      <rect x="23" y="22" width="8" height="8" rx="2" fill={CREAM} transform="rotate(-12 27 26)" />
      <rect x="29" y="35" width="7" height="7" rx="2" fill={CREAM} transform="rotate(14 32 38)" />
      <ellipse cx="50" cy="33" rx="3.6" ry="5.4" fill={CREAM} transform="rotate(28 50 33)" />
      <path d="M48.5 38.5 42.5 52" stroke={CREAM} strokeWidth="3" strokeLinecap="round" />
    </>
  ),
};

export const FOOD_KINDS = Object.keys(GLYPHS);

/** Icon món ăn trong ô cam bo tròn. `kind`: bowl | banhmi | dome | roll | drink. Kích thước do className quyết định. */
export function FoodIcon({ kind = "bowl", className = "size-8", title }) {
  return (
    <svg viewBox="0 0 64 64" className={className} role={title ? "img" : undefined} aria-label={title} aria-hidden={title ? undefined : true}>
      <rect width="64" height="64" rx="19" fill={ORANGE} />
      {GLYPHS[kind] || GLYPHS.bowl}
    </svg>
  );
}
