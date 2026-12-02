// Logic thuần cho danh sách quán đã lưu (GET /me/places) — tách riêng để test được bằng `node --test`.

// Quán từ API → "entry" mà thẻ quán dùng. `item`/`job` lấy từ video mới nhất để thẻ cũ (link, ảnh) chạy như trước.
export function toEntries(places) {
  return (places || []).map((p) => {
    const src = p.sources?.[0];
    return {
      key: `p${p.id}`,
      id: p.id,
      place: p.place,
      stars: p.stars ?? null,
      comment: p.comment ?? null,
      sources: p.sources || [],
      shareToken: p.share_token ?? null, // link xem công khai của riêng quán này (khi visibility = "link")
      savedFrom: p.saved_from ?? null, // lưu từ danh sách/link của ai
      visibility: p.visibility ?? null, // ghi đè riêng quán này; null = theo cài đặt chung
      effectiveVisibility: p.effective_visibility || "friends",
      friends: p.friends || [],
      friendsAvg: p.friends_avg ?? null,
      friendsRated: p.friends_rated || 0,
      item: { id: src?.item_id, url: src?.url },
      job: { id: src?.job_id, result: { thumbnail: src?.thumbnail, title: src?.title } },
    };
  });
}

// Video chưa ra quán (đang xử lý, lỗi, hoặc không tìm thấy quán) vẫn hiện thành thẻ chờ.
export function pendingItems(items, activeStatuses) {
  return (items || []).filter(
    (it) => activeStatuses.has(it.job?.status) || (it.job?.result?.places || []).length === 0,
  );
}

// Kết quả tìm kiếm là (job_id, index) → tìm quán đã lưu có nguồn từ đúng vị trí đó.
export function entryForResult(entries, jobId, index) {
  return entries.find((e) => e.sources.some((s) => s.job_id === jobId && s.index === index)) || null;
}

// Cập nhật rating tại chỗ (lạc quan); stars = null là xoá rating.
export function withRating(places, id, stars, comment) {
  return places.map((p) =>
    p.id === id ? { ...p, stars, comment: stars ? comment || null : null, rated_at: stars ? new Date().toISOString() : null } : p,
  );
}

export function withoutPlace(places, id) {
  return places.filter((p) => p.id !== id);
}

export function ratingLabel(stars) {
  return ["", "Tệ", "Tạm được", "Ổn", "Ngon", "Tuyệt vời"][stars] || "";
}
