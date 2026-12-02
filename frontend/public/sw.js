// Service worker tối thiểu: để Chrome cho phép cài MealMeal và nhận "Chia sẻ" (share_target) từ ứng dụng khác.
// Không cache gì cả: dữ liệu luôn đi qua mạng (có đăng nhập bằng cookie), nên không có nguy cơ hiện dữ liệu cũ.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", () => {});
