// Logo MealMeal (bản 2): đầu mèo vuông bo tròn, trên đầu có đôi đũa. Vẽ lại dạng SVG từ bản thiết kế gốc
// (docs/brand/logo-original.webp) để sắc nét ở mọi cỡ và đổi được màu theo nền.
//   <Mark>  chỉ hình mèo + đũa (mặc định màu cam trên nền sáng)
//   <Icon>  biểu tượng ứng dụng: nền cam bo góc, hình màu kem

function Shapes({ body, face }) {
  return (
    <>
      <g stroke={body} strokeWidth="4.2" strokeLinecap="round">
        <line x1="33" y1="15" x2="68" y2="5" />
        <line x1="29" y1="22" x2="71" y2="10" />
      </g>
      <path
        fill={body}
        d="M8 44l2-14q1-3 4-2l18 10q18-5 36 0l18-10q3-1 4 2l2 14v32q0 12-12 12H20Q8 88 8 76z"
      />
      <circle cx="32" cy="60" r="4.2" fill={face} />
      <circle cx="68" cy="60" r="4.2" fill={face} />
      <path d="M42 71q4 5 8 0q4 5 8 0" fill="none" stroke={face} strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round" />
    </>
  );
}

export function Mark({ className = "", body = "#ff6a1f", face = "#fff6e8" }) {
  return (
    <svg viewBox="0 0 100 100" className={className} aria-hidden="true" role="presentation">
      <Shapes body={body} face={face} />
    </svg>
  );
}

// Mèo "đang làm việc": cùng hình với Mark nhưng tách từng phần để cử động (lắc lư, đũa gõ nhịp, chớp mắt).
// Chuyển động nằm trong index.css (.cat-*), tự tắt khi người dùng chọn giảm chuyển động.
export function CatBusy({ className = "", body = "#ff6a1f", face = "#fff6e8" }) {
  return (
    <svg viewBox="0 0 100 100" className={className} aria-hidden="true" role="presentation">
      <ellipse className="cat-shadow" cx="50" cy="95" rx="30" ry="3.2" fill="#000" opacity=".12" />
      <g className="cat-bob">
        <g className="cat-sticks" stroke={body} strokeWidth="4.2" strokeLinecap="round">
          <line x1="33" y1="15" x2="68" y2="5" />
          <line x1="29" y1="22" x2="71" y2="10" />
        </g>
        <path fill={body} d="M8 44l2-14q1-3 4-2l18 10q18-5 36 0l18-10q3-1 4 2l2 14v32q0 12-12 12H20Q8 88 8 76z" />
        <circle className="cat-eye" cx="32" cy="60" r="4.2" fill={face} />
        <circle className="cat-eye" cx="68" cy="60" r="4.2" fill={face} />
        <path d="M42 71q4 5 8 0q4 5 8 0" fill="none" stroke={face} strokeWidth="2.8" strokeLinecap="round" strokeLinejoin="round" />
      </g>
    </svg>
  );
}

export function Icon({ className = "" }) {
  return (
    <svg viewBox="0 0 100 100" className={className} aria-hidden="true" role="presentation">
      <rect width="100" height="100" rx="28" fill="#ff6a1f" />
      <g transform="translate(17 19) scale(.66)">
        <Shapes body="#fff6e8" face="#ff6a1f" />
      </g>
    </svg>
  );
}
