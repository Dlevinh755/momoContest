// Chiếc tô nhìn từ trên xuống, vẽ nét như hoạ tiết sứ. Mỗi seed ra một kiểu hoạ tiết ổn định,
// dùng làm ảnh mặc định khi video không có thumbnail và làm hình trang trí lớn ở đầu trang.
const TAU = Math.PI * 2;

export function hash(s) {
  let h = 0;
  for (const c of s || "") h = (h * 31 + c.charCodeAt(0)) | 0;
  return Math.abs(h);
}

const at = (r, a) => [50 + r * Math.cos(a), 50 + r * Math.sin(a)];

function ring(n, r, render) {
  return Array.from({ length: n }, (_, i) => render(i, (i * TAU) / n));
}

const petal = (r, rx, ry, fill) => (i, a) => {
  const [x, y] = at(r, a);
  return (
    <ellipse key={i} cx={x} cy={y} rx={rx} ry={ry} transform={`rotate(${(a * 180) / Math.PI} ${x} ${y})`}
      fill={fill ? "var(--color-cham)" : "none"} stroke="var(--color-cham)" strokeWidth={fill ? 0 : 0.9} />
  );
};

const spoke = (r1, r2, color = "var(--color-cham)", w = 1) => (i, a) => {
  const [x1, y1] = at(r1, a);
  const [x2, y2] = at(r2, a);
  return <line key={i} x1={x1} y1={y1} x2={x2} y2={y2} stroke={color} strokeWidth={w} strokeLinecap="round" />;
};

const dot = (r, size, color) => (i, a) => {
  const [x, y] = at(r, a);
  return <circle key={i} cx={x} cy={y} r={size} fill={color} />;
};

export default function Bowl({ seed = "", variant, className = "", spin = false, bare = false }) {
  const v = variant ?? hash(seed) % 4;
  return (
    <svg viewBox="0 0 100 100" className={`${className} ${spin ? "bowl-spin" : ""}`} aria-hidden="true" role="presentation">
      {!bare && <circle cx="50" cy="50" r="48" fill="var(--color-su2)" />}
      <circle cx="50" cy="50" r="47" fill="none" stroke="var(--color-cham)" strokeWidth="2.4" />
      <circle cx="50" cy="50" r="41" fill="none" stroke="var(--color-cham)" strokeWidth="0.9" />

      {v === 0 && (
        <>
          {ring(16, 33, petal(33, 4.2, 1.7, true))}
          <circle cx="50" cy="50" r="24" fill="none" stroke="var(--color-cham)" strokeWidth="0.9" />
          {ring(8, 11, petal(11, 8, 3.4, false))}
          <circle cx="50" cy="50" r="2.6" fill="var(--color-ot)" />
        </>
      )}
      {v === 1 && (
        <>
          {ring(28, 33, dot(33, 1.5, "var(--color-ot)"))}
          <circle cx="50" cy="50" r="25" fill="none" stroke="var(--color-cham)" strokeWidth="0.9" strokeDasharray="1.5 3.2" />
          {ring(4, 0, spoke(4, 17, "var(--color-cham)", 1.2))}
          {ring(4, 0, (i, a) => spoke(4, 12, "var(--color-cham)", 1.2)(i, a + Math.PI / 4))}
        </>
      )}
      {v === 2 && (
        <>
          {ring(36, 0, spoke(28, 37, "var(--color-cham)", 1.3))}
          <circle cx="50" cy="50" r="21" fill="none" stroke="var(--color-cham)" strokeWidth="0.9" />
          <circle cx="50" cy="50" r="12" fill="none" stroke="var(--color-cham)" strokeWidth="0.9" />
          <circle cx="50" cy="50" r="3.2" fill="var(--color-ot)" />
        </>
      )}
      {v === 3 && (
        <>
          {ring(12, 33, (i, a) => (i % 2 ? dot(33, 2.1, "var(--color-ot)")(i, a) : petal(33, 4.6, 1.8, true)(i, a)))}
          <circle cx="50" cy="50" r="24" fill="none" stroke="var(--color-cham)" strokeWidth="0.9" />
          {ring(6, 0, spoke(3, 16, "var(--color-cham)", 1.2))}
          {ring(6, 0, (i, a) => spoke(11, 16, "var(--color-ot)", 1.8)(i, a + Math.PI / 6))}
        </>
      )}
    </svg>
  );
}
