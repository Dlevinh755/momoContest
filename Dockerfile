# syntax=docker/dockerfile:1
# MealMeal: một image gồm API FastAPI + giao diện React đã build + ffmpeg + deno (yt-dlp cần để tải YouTube).
# Dữ liệu (SQLite) nằm ở /data — gắn volume vào đây để không mất khi deploy lại.

# ---------- 1. Build giao diện ----------
FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------- 2. Deno (runtime JS cho yt-dlp giải challenge YouTube) ----------
FROM denoland/deno:bin AS deno

# ---------- 3. Ứng dụng ----------
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    DB_PATH=/data/momo.db \
    TMP_DIR=/tmp/mealmeal \
    PORT=8000

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=deno /deno /usr/local/bin/deno
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv

WORKDIR /app
# Cài thư viện trước (cache layer), code sau
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app/ ./app/
COPY --from=ui /ui/dist ./frontend/dist

# /data: gắn volume ở nền tảng deploy (Railway cấm lệnh VOLUME trong Dockerfile; local dùng `docker run -v`)
RUN mkdir -p /data
EXPOSE 8000

# Railway/Render/Fly đặt biến PORT; chạy 1 worker vì job nền chạy trong tiến trình và SQLite một máy
CMD ["sh", "-c", "exec /app/.venv/bin/uvicorn app.api:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
