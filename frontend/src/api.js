// Xác thực bằng cookie httpOnly (server đặt khi đăng nhập) — JS không đọc/lưu token.

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function request(path, options = {}) {
  const res = await fetch(path, {
    credentials: "same-origin",
    ...options,
    headers: {
      "Content-Type": "application/json",
      "ngrok-skip-browser-warning": "1",
      ...(options.headers || {}),
    },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail || detail;
    } catch {
      /* body không phải JSON */
    }
    throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.status === 204 ? null : res.json();
}

const body = (data) => JSON.stringify(data);

export const api = {
  login: (username, password) => request("/auth/login", { method: "POST", body: body({ username, password }) }),
  logout: () => request("/auth/logout", { method: "POST" }),
  me: () => request("/auth/me"),
  extract: (url) => request("/extract", { method: "POST", body: body({ url }) }),
  job: (id) => request(`/jobs/${id}`),
  library: (limit = 100) => request(`/me/videos?limit=${limit}`),
  progress: () => request("/me/progress"),
  places: () => request("/me/places"),
  ratePlace: (id, stars, comment) =>
    request(`/me/places/${id}/rating`, { method: "PUT", body: body({ stars, comment: comment || null }) }),
  clearRating: (id) => request(`/me/places/${id}/rating`, { method: "DELETE" }),
  unsavePlace: (id) => request(`/me/places/${id}`, { method: "DELETE" }),
  search: (q) => request("/me/search", { method: "POST", body: body({ q }) }),
  remove: (itemId) => request(`/me/videos/${itemId}`, { method: "DELETE" }),
  // Ghi hành vi cho gợi ý cá nhân hoá; lỗi ở đây không được ảnh hưởng trải nghiệm
  track: (type, jobId, data) =>
    request("/me/events", { method: "POST", body: body({ type, job_id: jobId, data }) }).catch(() => {}),
};
