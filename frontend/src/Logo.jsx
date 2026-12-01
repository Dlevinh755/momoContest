// Logo MealMeal: chú mèo trong tô, trên miệng tô có đôi đũa. Vẽ lại dạng SVG từ bản thiết kế gốc
// (docs/brand/logo-original.webp) để sắc nét ở mọi cỡ và đổi được màu theo nền.
//   <Mark>  chỉ hình mèo-tô (mặc định màu cam trên nền sáng)
//   <Icon>  biểu tượng ứng dụng: nền cam bo góc, hình màu kem

function Shapes({ body, face }) {
  return (
    <>
      <g stroke={body} strokeWidth="4.2" strokeLinecap="round">
        <line x1="22" y1="20" x2="66" y2="5" />
        <line x1="25" y1="28" x2="69" y2="13" />
        <line x1="47" y1="23" x2="47" y2="42" />
        <line x1="55" y1="20" x2="55" y2="42" />
      </g>
      <g transform="translate(0 12)">
        <path
          fill={body}
          d="M28 52V26q0-2 2-1l14 11q6-2 12 0l14-11q2-1 2 1v26h16q4 0 3 4Q88 82 64 88l-2 6H38l-2-6Q12 82 9 56q-1-4 3-4z"
        />
        <circle cx="40" cy="63" r="3" fill={face} />
        <circle cx="60" cy="63" r="3" fill={face} />
        <path d="M42 71q4 5 8 0q4 5 8 0" fill="none" stroke={face} strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
      </g>
    </>
  );
}

export function Mark({ className = "", body = "#ff6a1f", face = "#fff6e8" }) {
  return (
    <svg viewBox="0 0 100 110" className={className} aria-hidden="true" role="presentation">
      <Shapes body={body} face={face} />
    </svg>
  );
}

export function Icon({ className = "" }) {
  return (
    <svg viewBox="0 0 100 100" className={className} aria-hidden="true" role="presentation">
      <rect width="100" height="100" rx="26" fill="#ff6a1f" />
      <g transform="translate(16 15) scale(.68)">
        <Shapes body="#fff6e8" face="#ff6a1f" />
      </g>
    </svg>
  );
}
