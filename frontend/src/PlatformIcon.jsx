// Logo nhỏ của nền tảng nguồn video (thay cho chữ "Từ TikTok"). Vẽ tay đơn giản, không phụ thuộc thư viện logo.
export const PLATFORM_LABEL = { tiktok: "TikTok", youtube: "YouTube", facebook: "Facebook", instagram: "Instagram" };

const BG = { tiktok: "#111111", youtube: "#ff0033", facebook: "#1877f2", instagram: "#d6249f" };

const GLYPH = {
  tiktok: (
    <>
      <path d="M13.2 5.2v8.6a2.6 2.6 0 1 1-2.6-2.6" fill="none" stroke="#25f4ee" strokeWidth="1.9" strokeLinecap="round" transform="translate(-.6 .5)" />
      <path d="M13.2 5.2v8.6a2.6 2.6 0 1 1-2.6-2.6" fill="none" stroke="#fe2c55" strokeWidth="1.9" strokeLinecap="round" transform="translate(.6 -.5)" />
      <path d="M13.2 5.2v8.6a2.6 2.6 0 1 1-2.6-2.6" fill="none" stroke="#fff" strokeWidth="1.9" strokeLinecap="round" />
      <path d="M13.2 5.2c.3 1.9 1.6 3.2 3.6 3.4" fill="none" stroke="#fff" strokeWidth="1.9" strokeLinecap="round" />
    </>
  ),
  youtube: <path d="M9.6 8.2v7.6l6.4-3.8z" fill="#fff" />,
  facebook: <path d="M13.4 20v-6.6h2.2l.4-2.6h-2.6V9.2c0-.8.3-1.3 1.4-1.3H16V5.6c-.3 0-1.1-.1-2-.1-2.1 0-3.4 1.2-3.4 3.5v1.8H8.4v2.6h2.2V20z" fill="#fff" />,
  instagram: (
    <>
      <rect x="6.2" y="6.2" width="11.6" height="11.6" rx="3.4" fill="none" stroke="#fff" strokeWidth="1.7" />
      <circle cx="12" cy="12" r="2.7" fill="none" stroke="#fff" strokeWidth="1.7" />
      <circle cx="15.7" cy="8.3" r=".9" fill="#fff" />
    </>
  ),
};

export default function PlatformIcon({ platform, className = "size-5" }) {
  const key = String(platform || "").toLowerCase();
  if (!GLYPH[key]) return null;
  const label = PLATFORM_LABEL[key];
  return (
    <svg viewBox="0 0 24 24" role="img" aria-label={`Nguồn: ${label}`} className={`inline-block shrink-0 rounded-md ${className}`}>
      <title>{`Nguồn: ${label}`}</title>
      <rect width="24" height="24" fill={BG[key]} />
      {GLYPH[key]}
    </svg>
  );
}
