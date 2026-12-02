# Ý tưởng: Tải YouTube qua server ở nhà (home-fetcher)

> **Trạng thái:** chưa triển khai, dự kiến làm 2026-12-03 nếu các bước kiểm tra bên dưới cho thấy cần.
> **Ghi lại:** 2026-12-02.

## Vấn đề
IP datacenter (Railway) dễ bị YouTube chặn ("Sign in to confirm you're not a bot"). **Chưa xác nhận** Railway có bị chặn thật hay không.

## Hiện có
Máy tính cũ ở nhà, Linux, chạy server nhẹ, không qua VPN; Cloudflare Tunnel có tên miền riêng trỏ tới máy này.

## Hướng đã chọn: dịch vụ tải HTTP, không phải proxy
Proxy dùng lệnh CONNECT, không đi qua public hostname của Tunnel được (phải chạy thêm `cloudflared access tcp` trên Railway).

    Railway ──HTTPS──▶ yt.<tên-miền> ──Tunnel──▶ server nhà (FastAPI + yt-dlp + deno) ──IP nhà──▶ YouTube

- API: `POST /metadata`, `POST /audio`, `POST /video` (360p, chỉ khi lên tầng 3). ffmpeg và AI vẫn ở Railway.
- Metadata và tải phải cùng ở server nhà (link tải thường gắn với IP).
- Chỉ link YouTube đi đường này; dịch vụ lỗi thì tải trực tiếp, vẫn lỗi mới báo.
- Biến Railway: `YT_FETCH_URL`, `YT_FETCH_KEY`, Client ID/Secret của Cloudflare Access. Trống = chạy như hiện nay.
- Bảo mật: Access Service Token + khoá riêng, chỉ nhận tên miền YouTube, giới hạn thời lượng, tối đa 2 lượt tải cùng lúc.
- Cloudflare ngắt request im lặng quá khoảng 100 giây. Phải cập nhật yt-dlp/deno ở cả hai nơi.

## Kiểm tra trước khi làm
1. Trên server nhà: `uname -m; nproc; free -h; df -h /; docker --version; python3 --version` (cần x86_64 hoặc aarch64).
2. Trên server nhà, thử tải thật:

       docker run --rm python:3.12-slim sh -c 'apt-get update -qq && apt-get install -y -qq curl unzip >/dev/null && curl -fsSL https://deno.land/install.sh | sh >/dev/null && export PATH=$PATH:/root/.deno/bin && pip install -q "yt-dlp[default]" && time yt-dlp -f "ba[abr<=64]/ba" -o /tmp/a.m4a "https://www.youtube.com/watch?v=4VVVmT4sMyE"'

3. Gửi 4–5 link YouTube trên MealMeal ở Railway. Không bị chặn thì chưa cần làm.

## Việc cần làm
- Code: thư mục `home-fetcher/` (dịch vụ, Dockerfile, compose); rẽ nhánh YouTube trong `app/fetch.py` (sau khi phần tối ưu tốc độ đang sửa file này hoàn tất); test.
- Người vận hành: `docker compose up -d`; thêm hostname vào tunnel (nếu cloudflared chạy trong Docker thì trỏ tới tên container, chung mạng); tạo Service Token; điền biến trên Railway.

## Phương án khác
Tailscale + proxy; worker ở nhà tự lấy việc (hợp khi máy hay tắt, nhiều code hơn); thuê proxy dân cư.
