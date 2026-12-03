# Vấn đề: YouTube chặn máy chủ Railway

> **Trạng thái:** chưa xử lý, đang cân nhắc proxy. **Ghi lại:** 2026-12-02.
> **Hoãn (2026-12-03):** server của chủ dự án đang hỏng nên chưa làm được; để lại làm sau khi server chạy lại. Danh sách việc trong code ở cuối file vẫn chưa làm.

## Hiện tượng
Gửi link YouTube (vd `https://www.youtube.com/shorts/8xwlkbBKRVk`) trên Railway thì job `download_failed`. Log:

```
ERROR: [youtube] 8xwlkbBKRVk: Sign in to confirm you're not a bot.
```

## Nguyên nhân
YouTube chặn theo IP trung tâm dữ liệu. Không phải lỗi link hay code; deploy lại hoặc thử lại thường không hết.

| Nơi chạy | YouTube | TikTok | Facebook |
|---|---|---|---|
| Railway | bị chặn (đã thử 1 link Shorts) | được (người dùng xác nhận) | được (người dùng xác nhận) |
| Máy nhà | được (cùng link: metadata, tải, ffmpeg) | — | — |

## Các cách xử lý
| Cách | Chi phí | Nhận xét |
|---|---|---|
| Proxy dân cư, chỉ cho YouTube | theo GB | Đề xuất. Link trên nặng ~1,6 MB ở 480p → ~600 video ngắn/GB (ước tính thô) |
| Chạy app ở máy nhà + ngrok | miễn phí | Máy phải bật liên tục |
| Tạm không hỗ trợ YouTube | miễn phí | Cần thông báo lỗi rõ ràng |
| Cookie YouTube | miễn phí | Không khuyên: nhanh hết hạn, tài khoản có thể bị khoá, trái thiết kế "không cookie" |

## Nếu dùng proxy
- Ứng viên: DataImpulse (~$1/GB, nạp tối thiểu $5; giá tham khảo 2026-12, kiểm tra lại). Chưa kiểm chứng qua được YouTube.
- Chọn **residential**, trả theo GB, HTTP, có **sticky session** 5–10 phút (link tải thường gắn với IP lấy link).
- Thử khoảng 5 link trên máy trước khi nạp thêm:
  ```powershell
  python -m uv run yt-dlp --proxy "http://USER:PASS@HOST:PORT" -f "ba[abr<=64]/ba" -o "test.%(ext)s" "<link>"
  ```
- Chuỗi proxy là bí mật: chỉ đặt trong Railway Variables, không commit. Tải video có thể trái điều khoản YouTube.

## Việc cần làm trong code (chưa làm)
- [ ] Biến `YOUTUBE_PROXY`, chỉ áp dụng cho link YouTube (cả lấy metadata và tải); `.env.example`, `docs/deploy.md`.
- [ ] Gặp "confirm you're not a bot": không thử lại, báo "YouTube đang chặn máy chủ, hãy thử link TikTok".
- [ ] Chỉ tải âm thanh ở tầng 2 để giảm băng thông proxy.
- [ ] Test, rồi gửi thử YouTube thật trên Railway.
