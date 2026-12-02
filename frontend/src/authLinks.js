// Link trong email có dạng /?verify=TOKEN hoặc /?reset=TOKEN. Logic thuần để test được bằng `node --test`.

const KINDS = ["verify", "reset", "invite"];

export function readAuthLink(search) {
  const params = new URLSearchParams(search || "");
  for (const kind of KINDS) {
    const token = params.get(kind);
    if (token && /^[\w-]{10,200}$/.test(token)) return { kind, token };
  }
  return null;
}

// Địa chỉ sau khi bỏ token (không để token nằm lại trên thanh địa chỉ và lịch sử trình duyệt)
export function withoutAuthParams(pathname, search) {
  const params = new URLSearchParams(search || "");
  KINDS.forEach((k) => params.delete(k));
  const rest = params.toString();
  return pathname + (rest ? `?${rest}` : "");
}

// Link mời kết bạn để chia sẻ: <gốc trang>/?invite=<mã>
export const inviteUrl = (origin, code) => `${origin.replace(/\/$/, "")}/?invite=${code}`;

// Gợi ý lỗi ngay khi gõ, trước khi gửi lên server
export function signupProblem({ email, username, password, accept }) {
  if (!/^[^@\s]+@[^@\s]+\.[^@\s]{2,}$/.test(email.trim())) return "Email chưa đúng định dạng.";
  const u = username.trim();
  if (u.length < 3 || u.length > 32 || !/^[A-Za-z0-9_.]+$/.test(u)) return "Username 3–32 ký tự, chỉ gồm chữ, số, '_' hoặc '.'.";
  if (password.length < 8) return "Mật khẩu tối thiểu 8 ký tự.";
  if (!accept) return "Bạn cần đồng ý Điều khoản và Chính sách quyền riêng tư.";
  return "";
}
