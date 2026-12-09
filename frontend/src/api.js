// Xác thực bằng cookie httpOnly (server đặt khi đăng nhập) — JS không đọc/lưu token.

export class ApiError extends Error {
  constructor(status, message, extra = null) {
    super(message);
    this.status = status;
    this.extra = extra; // phần dữ liệu thêm của server (detail dạng đối tượng), vd. { place_name }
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
    if (detail && typeof detail === "object" && typeof detail.message === "string") throw new ApiError(res.status, detail.message, detail);
    throw new ApiError(res.status, typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.status === 204 ? null : res.json();
}

const body = (data) => JSON.stringify(data);

export const api = {
  login: (username, password) => request("/auth/login", { method: "POST", body: body({ username, password }) }),
  logout: () => request("/auth/logout", { method: "POST" }),
  me: () => request("/auth/me"),
  signupStatus: () => request("/auth/signup-status"),
  signup: (data) => request("/auth/signup", { method: "POST", body: body(data) }),
  verify: (token) => request("/auth/verify", { method: "POST", body: body({ token }) }),
  resendVerification: () => request("/auth/resend-verification", { method: "POST" }),
  forgotPassword: (email) => request("/auth/forgot-password", { method: "POST", body: body({ email }) }),
  resetPassword: (token, password) => request("/auth/reset-password", { method: "POST", body: body({ token, password }) }),
  deleteAccount: (password, deleteMessages = false) =>
    request("/me/account", { method: "DELETE", body: body({ password, delete_messages: deleteMessages }) }),
  friends: () => request("/me/friends"),
  friendsSummary: () => request("/me/friends/summary"),
  findUser: (username) => request(`/me/friends/search?username=${encodeURIComponent(username)}`),
  sendRequest: (username) => request("/me/friends/requests", { method: "POST", body: body({ username }) }),
  acceptRequest: (id) => request(`/me/friends/requests/${id}/accept`, { method: "POST" }),
  declineRequest: (id) => request(`/me/friends/requests/${id}/decline`, { method: "POST" }),
  cancelRequest: (id) => request(`/me/friends/requests/${id}`, { method: "DELETE" }),
  removeFriend: (id) => request(`/me/friends/${id}`, { method: "DELETE" }),
  invite: () => request("/me/invite"),
  regenerateInvite: () => request("/me/invite/regenerate", { method: "POST" }),
  inviteInfo: (code) => request(`/invite/${encodeURIComponent(code)}`),
  acceptInvite: (code) => request("/me/invite/accept", { method: "POST", body: body({ code }) }),
  blocks: () => request("/me/blocks"),
  block: (id) => request(`/me/blocks/${id}`, { method: "PUT" }),
  unblock: (id) => request(`/me/blocks/${id}`, { method: "DELETE" }),
  report: (userId, reason, detail) =>
    request("/me/reports", { method: "POST", body: body({ user_id: userId, reason, detail: detail || null }) }),
  lists: () => request("/me/lists"),
  list: (id) => request(`/me/lists/${id}`),
  createList: (name, description) => request("/me/lists", { method: "POST", body: body({ name, description: description || null }) }),
  updateList: (id, data) => request(`/me/lists/${id}`, { method: "PATCH", body: body(data) }),
  deleteList: (id) => request(`/me/lists/${id}`, { method: "DELETE" }),
  addToList: (id, placeIds) => request(`/me/lists/${id}/places`, { method: "POST", body: body({ place_ids: placeIds }) }),
  removeFromList: (id, placeId) => request(`/me/lists/${id}/places/${placeId}`, { method: "DELETE" }),
  regenListLink: (id) => request(`/me/lists/${id}/share-link/regenerate`, { method: "POST" }),
  regenPlaceLink: (placeId) => request(`/me/places/${placeId}/share-link/regenerate`, { method: "POST" }),
  friendLists: (friendId) => request(`/me/friends/${friendId}/lists`),
  saveShared: (data) => request("/me/save", { method: "POST", body: body(data) }),
  shareList: (token) => request(`/share/list/${encodeURIComponent(token)}`),
  sharePlace: (token) => request(`/share/place/${encodeURIComponent(token)}`),
  chats: () => request("/me/chats"),
  chatSummary: () => request("/me/chats/summary"),
  openDirect: (friendId) => request("/me/chats/direct", { method: "POST", body: body({ friend_id: friendId }) }),
  createGroup: (name, memberIds) => request("/me/chats/groups", { method: "POST", body: body({ name, member_ids: memberIds }) }),
  joinChat: (code) => request("/me/chats/join", { method: "POST", body: body({ code }) }),
  joinInfo: (code) => request(`/join/${encodeURIComponent(code)}`),
  chat: (id) => request(`/me/chats/${id}`),
  renameChat: (id, name) => request(`/me/chats/${id}`, { method: "PATCH", body: body({ name }) }),
  addChatMembers: (id, userIds) => request(`/me/chats/${id}/members`, { method: "POST", body: body({ user_ids: userIds }) }),
  removeChatMember: (id, userId) => request(`/me/chats/${id}/members/${userId}`, { method: "DELETE" }),
  leaveChat: (id) => request(`/me/chats/${id}/leave`, { method: "POST" }),
  chatJoinLink: (id, data) => request(`/me/chats/${id}/join-link`, { method: "POST", body: body(data) }),
  chatMessages: (id, params = {}) => {
    const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v != null)).toString();
    return request(`/me/chats/${id}/messages${q ? `?${q}` : ""}`);
  },
  chatPlaces: (id) => request(`/me/chats/${id}/places`),
  removeChatPlace: (id, ref) => request(`/me/chats/${id}/places/${ref}`, { method: "DELETE" }),
  polls: (id) => request(`/me/chats/${id}/polls`),
  createPoll: (id, data) => request(`/me/chats/${id}/polls`, { method: "POST", body: body(data) }),
  votePoll: (id, pollId, option_index) => request(`/me/chats/${id}/polls/${pollId}/vote`, { method: "PUT", body: body({ option_index }) }),
  closePoll: (id, pollId) => request(`/me/chats/${id}/polls/${pollId}/close`, { method: "POST" }),
  revotePoll: (id, pollId) => request(`/me/chats/${id}/polls/${pollId}/revote`, { method: "POST" }),
  discover: (city, district) => {
    const q = new URLSearchParams(Object.entries({ city, district }).filter(([, v]) => v)).toString();
    return request(`/me/discover${q ? `?${q}` : ""}`);
  },
  discoverSave: (shared_place_id) => request("/me/discover/save", { method: "POST", body: body({ shared_place_id }) }),
  sendText: (id, text) => request(`/me/chats/${id}/messages`, { method: "POST", body: body({ text }) }),
  sendPlace: (id, placeId, withRating) =>
    request(`/me/chats/${id}/messages`, { method: "POST", body: body({ place_id: placeId, with_rating: withRating }) }),
  deleteMessage: (id, mid) => request(`/me/chats/${id}/messages/${mid}`, { method: "DELETE" }),
  saveCard: (id, mid) => request(`/me/chats/${id}/messages/${mid}/save`, { method: "POST" }),
  reportMessage: (id, mid, reason, detail) =>
    request(`/me/chats/${id}/messages/${mid}/report`, { method: "POST", body: body({ reason, detail: detail || null }) }),
  markRead: (id, messageId) => request(`/me/chats/${id}/read`, { method: "POST", body: body({ message_id: messageId }) }),
  chatReports: (id) => request(`/me/chats/${id}/reports`),
  resolveChatReport: (id, rid) => request(`/me/chats/${id}/reports/${rid}/resolve`, { method: "POST" }),
  privacy: () => request("/me/privacy"),
  setPrivacy: (default_visibility) => request("/me/privacy", { method: "PUT", body: body({ default_visibility }) }),
  setVisibility: (placeId, visibility) =>
    request(`/me/places/${placeId}/visibility`, { method: "PUT", body: body({ visibility }) }),
  admin: {
    overview: () => request("/admin/overview"),
    reports: () => request("/admin/reports"),
    resolveReport: (id) => request(`/admin/reports/${id}/resolve`, { method: "POST" }),
    messageReports: () => request("/admin/message-reports"),
    resolveMessageReport: (id) => request(`/admin/message-reports/${id}/resolve`, { method: "POST" }),
    setSignupMode: (mode) => request("/admin/signup", { method: "PUT", body: body({ mode }) }),
    users: () => request("/admin/users"),
    createUser: (data) => request("/admin/users", { method: "POST", body: body(data) }),
    updateUser: (id, data) => request(`/admin/users/${id}`, { method: "PATCH", body: body(data) }),
    reextractPreview: (only, limit = 100) => request(`/admin/reextract?only=${only}&limit=${limit}`),
    startReextract: (job_ids, max_cost_usd = 0.5) => request("/admin/reextract", { method: "POST", body: body({ job_ids, max_cost_usd }) }),
    reextractBatch: (id) => request(`/admin/reextract/${id}`),
    imagesPreview: (only = "missing", limit = 100) => request(`/admin/place-images?only=${only}&limit=${limit}`),
    startImages: (job_ids) => request("/admin/place-images", { method: "POST", body: body({ job_ids }) }),
  },
  extract: (url) => request("/extract", { method: "POST", body: body({ url }) }),
  job: (id) => request(`/jobs/${id}`),
  library: (limit = 100) => request(`/me/videos?limit=${limit}`),
  progress: () => request("/me/progress"),
  places: () => request("/me/places"),
  ratePlace: (id, stars, comment) =>
    request(`/me/places/${id}/rating`, { method: "PUT", body: body({ stars, comment: comment || null }) }),
  clearRating: (id) => request(`/me/places/${id}/rating`, { method: "DELETE" }),
  // Quán không có video: thêm tại chỗ ({lat, lon, name?, address?, note?}) hoặc từ link Google Maps của một quán
  addManualPlace: (data) => request("/me/places/manual", { method: "POST", body: body(data) }),
  addPlaceFromMapsLink: (url) => request("/me/places/from-maps-link", { method: "POST", body: body({ url }) }),
  // Tra vị trí ước lượng (OSM) cho một nhóm quán có địa chỉ mà chưa có toạ độ → {located, missed, remaining}
  locatePlaces: () => request("/me/places/locate", { method: "POST" }),
  // Xác nhận quán / chọn lại chi nhánh (data: {candidate_index} hoặc {name, address}); trả về quán đã cập nhật
  correctPlace: (id, data) => request(`/me/places/${id}`, { method: "PATCH", body: body(data) }),
  confirmPlace: (id) => request(`/me/places/${id}/confirm`, { method: "POST" }),
  clearCorrection: (id) => request(`/me/places/${id}/correction`, { method: "DELETE" }),
  unsavePlace: (id) => request(`/me/places/${id}`, { method: "DELETE" }),
  search: (q) => request("/me/search", { method: "POST", body: body({ q }) }),
  remove: (itemId) => request(`/me/videos/${itemId}`, { method: "DELETE" }),
  // Ghi hành vi cho gợi ý cá nhân hoá; lỗi ở đây không được ảnh hưởng trải nghiệm
  track: (type, jobId, data) =>
    request("/me/events", { method: "POST", body: body({ type, job_id: jobId, data }) }).catch(() => {}),
};
