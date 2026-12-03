# Deploy MealMeal (Railway + Docker)

MealMeal chạy trong **một container**: API FastAPI + giao diện React đã build + `ffmpeg` + `deno` (yt-dlp cần để tải YouTube).
Dữ liệu SQLite nằm ở `/data` — **phải gắn volume vào đây**, nếu không mất hết khi deploy lại.

## 1. Đưa code lên GitHub (private)
1. Trên github.com tạo repo **Private** (không tạo README/.gitignore).
2. Trong thư mục dự án:
   ```powershell
   git remote add origin https://github.com/<tên-bạn>/<repo>.git
   git branch -M main
   git push -u origin main
   ```
   Lần đầu Git sẽ mở cửa sổ đăng nhập GitHub.
3. Kiểm tra `.env` **không** nằm trên GitHub (đã có trong `.gitignore`).

## 2. Tạo dịch vụ trên Railway
1. railway.com → **New Project → Deploy from GitHub repo** → chọn repo. Railway tự nhận `Dockerfile`.
2. Service → **Variables**, thêm (xem bảng dưới). Không dán key vào chỗ nào khác.
3. Ở **canvas của project** (không phải tab Settings): chuột phải vào service → **Attach Volume**, mount path **`/data`**.
   Kiểm tra: mở `https://<domain>/health`, phải thấy `"storage":"persistent"`. Nếu là `"ephemeral"` thì volume chưa gắn và
   **dữ liệu sẽ mất ở lần deploy sau**. (Mount path khác `/data` cũng được: ứng dụng tự dùng `RAILWAY_VOLUME_MOUNT_PATH`.)
4. Service → **Settings → Networking → Generate Domain** để có URL `https://….up.railway.app` (có HTTPS).
5. Service → **Settings → Deploy**: đặt Healthcheck path `/health`.
6. Mỗi lần `git push` lên `main`, Railway tự build và deploy lại.

### Biến môi trường
| Biến | Giá trị |
|---|---|
| `OPENROUTER_API_KEY` | key OpenRouter |
| `ADMIN_USERNAME`, `ADMIN_PASSWORD` | tài khoản admin đầu tiên (≥ 8 ký tự). Chỉ dùng khi DB chưa có user; **đăng nhập xong nên xoá `ADMIN_PASSWORD`** khỏi Variables |
| `RESOLVER` | `none` (hoặc `nominatim`). `google` hiện KHÔNG dùng được: API Google Maps bị chặn ở Việt Nam (xem `known-issues.md` A1) |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `APP_URL` | gửi email xác minh / đặt lại mật khẩu. `APP_URL` là gốc của link trong email (vd `https://<domain>`). Để trống `SMTP_HOST` thì email chỉ ghi ra log |
| `DAILY_BUDGET_USD` | trần chi phí mỗi ngày, ví dụ `1.0` |
| `USER_DAILY_VIDEOS` | số video mới mỗi người mỗi ngày, ví dụ `30` |
| `USER_DAILY_SEARCHES` | số lượt tìm mỗi người mỗi ngày (mặc định `100`; admin không giới hạn) |
| `MAX_VIDEO_SECONDS` | video dài hơn chỉ được nghe đoạn đầu, không chạy tầng 3 (mặc định `600`) |
| `MAX_CONCURRENT_JOBS` | số video xử lý cùng lúc (mặc định `2`, hợp với server 1 GB RAM) |
| `PUBLIC_TUNNEL` | **`0`** (không dùng ngrok trên server) |

`DB_PATH=/data/momo.db`, `TMP_DIR` và `PORT` đã được đặt sẵn trong Dockerfile / Railway.
Các biến tuỳ chọn khác: xem `app/config.py` (`LLM_MODEL`, `ASR_MODEL`, `ASR_SPEED`, …).

## 3. Sau khi deploy
1. Mở URL Railway → đăng nhập bằng `ADMIN_USERNAME` / `ADMIN_PASSWORD`.
2. **Thử gửi một link YouTube, TikTok và Facebook.** IP của máy chủ cloud thường bị các nền tảng nghi ngờ
   (YouTube hay báo "Sign in to confirm you're not a bot"). Nếu bị chặn: cần proxy dân cư hoặc chạy phần tải video
   ở máy khác.
3. Tạo tài khoản cho người khác: Railway → service → **Shell** (hoặc `railway run`):
   ```
   python -m app.cli create-user <tên>
   ```
   (Trong image không có `uv`; dùng `/app/.venv/bin/python -m app.cli …`.)

> **Đã gặp (2026-12-02):** Railway bị YouTube chặn, TikTok và Facebook chạy được. Chi tiết: [youtube-blocked.md](youtube-blocked.md).

## 4. Sao lưu
- Admin đăng nhập rồi mở `https://<domain>/admin/backup` để tải file `.db` (bản sao nhất quán, an toàn khi đang chạy).
- Nên tải về **ít nhất mỗi vài ngày**. Khôi phục: tạo volume mới, chép file vào `/data/momo.db`.
- Hoặc trong shell của server: `/app/.venv/bin/python -m app.cli backup /data/backups/mealmeal.db`.

## 5. Chạy thử image trên máy
```powershell
docker build -t mealmeal:local .
docker run --rm -p 8080:8000 -v mealmeal-data:/data --env-file .env `
  -e PUBLIC_TUNNEL=0 -e ADMIN_USERNAME=admin -e ADMIN_PASSWORD=<mật-khẩu> mealmeal:local
```
Mở http://127.0.0.1:8080. Image nặng khoảng 1 GB (ffmpeg, deno, thư viện Python).

## 6. Chuyển nền tảng khác
Image chạy được trên mọi nơi có Docker (VPS, Fly.io, Google Cloud…). Chuyển dữ liệu bằng cách chép file `momo.db`.
Khi cần nhiều máy chủ hoặc nhiều người dùng thật, cân nhắc chuyển SQLite sang Postgres.
