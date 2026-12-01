import asyncio
import logging
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response, Security
from fastapi.security import APIKeyHeader
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask
from pydantic import BaseModel, Field

from . import db, pipeline, places, search, urls, users
from .config import get_settings
from .schema import ExtractRequest, Job

log = logging.getLogger("uvicorn.error")

COOKIE = "momo_session"


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    db.init_db()
    storage = db.storage()
    log.info("Dữ liệu: %s (%s) — %d user, %d video", s.db_path, storage, *db.counts())
    if storage == "ephemeral":
        log.error("!!! CHƯA GẮN VOLUME: dữ liệu ở %s SẼ MẤT ở lần deploy sau. Railway → canvas → chuột phải service "
                  "→ Attach Volume, mount path /data", s.db_path)
    try:
        r = places.get_resolver(s.resolver)
        log.info("Resolver: %s", r.name if r else "none")
    except (RuntimeError, ValueError) as e:
        log.warning("Cấu hình resolver lỗi — job sẽ báo lỗi cho đến khi sửa .env: %s", e)
    if not users.list_users():
        if s.admin_username and s.admin_password:
            try:
                users.create_user(s.admin_username, s.admin_password, is_admin=True)
                log.info("Đã tạo admin đầu tiên '%s' từ ADMIN_USERNAME/ADMIN_PASSWORD", s.admin_username)
            except ValueError as e:
                log.error("Không tạo được admin từ biến môi trường: %s", e)
        else:
            log.warning("Chưa có tài khoản nào. Đặt ADMIN_USERNAME + ADMIN_PASSWORD, hoặc chạy: "
                        "python -m app.cli create-user <tên> --admin")
    tunnel = None
    if s.public_tunnel:
        import ngrok
        port = int(os.getenv("PORT", "8000"))
        if not s.ngrok_authtoken:
            raise RuntimeError("PUBLIC_TUNNEL=1 nhưng chưa đặt NGROK_AUTHTOKEN trong .env")
        kw = {"authtoken": s.ngrok_authtoken}
        if s.ngrok_domain:
            kw["domain"] = s.ngrok_domain
        tunnel = await asyncio.to_thread(ngrok.forward, port, **kw)
        log.info("ngrok public URL: %s", tunnel.url())
    yield
    pipeline.shutdown_queue()
    if tunnel is not None:
        import ngrok
        await asyncio.to_thread(ngrok.disconnect)


app = FastAPI(title="MealMeal", lifespan=lifespan)


# ---------- xác thực ----------
@dataclass
class Caller:
    """Ai đang gọi: user đăng nhập (cookie) hoặc script dùng X-API-Key (service, user=None)."""
    user: users.User | None

    @property
    def is_service(self) -> bool:
        return self.user is None

    @property
    def can_see_all(self) -> bool:
        return self.is_service or self.user.is_admin


_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
_hits: dict[str, deque] = defaultdict(deque)
_hits_lock = threading.Lock()


def _rate_limit(bucket: str, limit: int, window: float = 60) -> None:
    now = time.monotonic()
    with _hits_lock:
        q = _hits[bucket]
        while q and now - q[0] > window:
            q.popleft()
        if len(q) >= limit:
            raise HTTPException(429, "Quá nhiều request, thử lại sau 1 phút")
        q.append(now)


def caller(request: Request, key: str | None = Security(_key_header)) -> Caller:
    s = get_settings()
    user = users.user_from_session(request.cookies.get(COOKIE))
    if user:
        _rate_limit(f"user:{user.id}", s.rate_limit_per_min)
        return Caller(user)
    if key and s.api_key and secrets.compare_digest(key, s.api_key):
        _rate_limit("service", s.rate_limit_per_min)
        return Caller(None)
    raise HTTPException(401, "Chưa đăng nhập")


def logged_in(c: Caller = Depends(caller)) -> users.User:
    if c.user is None:
        raise HTTPException(403, "Cần đăng nhập bằng tài khoản")
    return c.user


def polling_user(request: Request) -> users.User:
    """Đăng nhập cho endpoint hỏi tiến độ: hạn mức riêng, không ăn vào hạn mức thao tác của user."""
    user = users.user_from_session(request.cookies.get(COOKIE))
    if not user:
        raise HTTPException(401, "Chưa đăng nhập")
    _rate_limit(f"poll:{user.id}", 120)
    return user


class LoginRequest(BaseModel):
    username: str = Field(max_length=64)
    password: str = Field(max_length=256)


@app.post("/auth/login")
def login(req: LoginRequest, request: Request, response: Response) -> users.User:
    ip = request.client.host if request.client else "?"
    _rate_limit(f"login:{ip}", 10)  # chống dò mật khẩu
    user = users.authenticate(req.username, req.password)
    if not user:
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu")
    token = users.create_session(user, request.headers.get("user-agent"))
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(COOKIE, token, max_age=users.SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=secure, path="/")
    users.log_event(user.id, "login")
    return user


@app.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    users.delete_session(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE, path="/")


@app.get("/auth/me")
def me(user: users.User = Depends(logged_in)) -> users.User:
    return user


# ---------- trích xuất ----------
@app.get("/health")
def health() -> dict:
    return {"ok": True, "storage": db.storage()}


_submit_lock = threading.Lock()


def _over_budget() -> bool:
    b = get_settings().daily_budget_usd
    return b > 0 and db.spent_today() >= b


@app.post("/extract", status_code=202)
def extract(req: ExtractRequest, c: Caller = Depends(caller)) -> dict:
    with _submit_lock:  # kiểm tra + tạo job phải liền nhau, nếu không hai request cùng link tạo hai job
        return _extract(req, c)


def _extract(req: ExtractRequest, c: Caller) -> dict:
    # Link đang được xử lý cũng dùng chung job → không trả tiền lần hai. Phải hỏi job đang chạy TRƯỚC:
    # nếu hỏi ngược lại, job vừa xong giữa hai câu hỏi sẽ bị bỏ sót.
    active = db.find_active_job(req.url)
    job_id = active or db.find_done_job(req.url)
    cached = job_id is not None
    if not cached:
        # Video đã có kết quả thì luôn cho phép (không tốn tiền); chỉ giới hạn video mới
        s = get_settings()
        if c.user and not c.user.is_admin and s.user_daily_videos > 0 \
                and users.new_videos_today(c.user.id) >= s.user_daily_videos:
            raise HTTPException(429, f"Bạn đã gửi {s.user_daily_videos} video mới hôm nay, thử lại ngày mai.")
        if _over_budget():
            log.warning("Đã chạm trần chi phí ngày %.2f USD — tạm dừng nhận video mới", s.daily_budget_usd)
            raise HTTPException(503, "Hệ thống tạm ngưng nhận video mới hôm nay, vui lòng thử lại ngày mai.")
        job_id = db.create_job(req.url)
        pipeline.submit(job_id, req.url)
    if c.user:
        users.add_to_library(c.user.id, req.url, job_id)
        users.log_event(c.user.id, "video_submitted", job_id, {"url": req.url, "cached": cached})
    return {"job_id": job_id, "cached": cached, "processing": active is not None or not cached}


@app.get("/jobs")
def list_jobs(limit: int = 30, c: Caller = Depends(caller)) -> list[Job]:
    """Toàn bộ job (admin / service). User thường dùng /me/videos."""
    if not c.can_see_all:
        raise HTTPException(403, "Chỉ admin")
    return db.list_jobs(min(max(limit, 1), 100))


@app.get("/jobs/{job_id}")
def get_job(job_id: str, c: Caller = Depends(caller)) -> Job:
    job = db.get_job(job_id)
    if not job or (not c.can_see_all and not users.owns_job(c.user.id, job_id)):
        raise HTTPException(404, "job not found")
    return job


# ---------- thư viện & hành vi của user ----------
@app.get("/me/videos")
def my_videos(limit: int = 50, offset: int = 0, user: users.User = Depends(logged_in)) -> list[users.LibraryItem]:
    return users.list_library(user.id, min(max(limit, 1), 200), max(offset, 0))


@app.get("/me/progress")
def progress(user: users.User = Depends(polling_user)) -> list[dict]:
    """Video đang xử lý của user (chỉ trạng thái, rất nhẹ) để giao diện hỏi định kỳ."""
    return users.active_jobs(user.id)


@app.delete("/me/videos/{item_id}", status_code=204)
def remove_video(item_id: int, user: users.User = Depends(logged_in)) -> None:
    job_id = users.remove_from_library(user.id, item_id)
    if job_id is None:
        raise HTTPException(404, "không tìm thấy")
    users.log_event(user.id, "video_removed", job_id)


class NoteRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)


@app.patch("/me/videos/{item_id}", status_code=204)
def update_note(item_id: int, req: NoteRequest, user: users.User = Depends(logged_in)) -> None:
    if not users.set_note(user.id, item_id, req.note):
        raise HTTPException(404, "không tìm thấy")
    users.log_event(user.id, "note_updated", data={"item_id": item_id})


@app.get("/admin/backup")
def backup(user: users.User = Depends(logged_in)) -> FileResponse:
    """Admin tải bản sao lưu SQLite (nhất quán, chụp lúc gọi)."""
    if not user.is_admin:
        raise HTTPException(403, "Chỉ admin")
    from datetime import datetime
    name = f"mealmeal-{datetime.now():%Y%m%d-%H%M%S}.db"
    path = db.backup_to(str(Path(get_settings().tmp_dir) / "backup" / name))
    return FileResponse(path, filename=name, media_type="application/x-sqlite3",
                        background=BackgroundTask(os.remove, path))


class SearchRequest(BaseModel):
    q: str = Field(min_length=2, max_length=300)


@app.post("/me/search")
def search_places(req: SearchRequest, user: users.User = Depends(logged_in)) -> dict:
    """Tìm quán trong thư viện bằng câu hỏi tự nhiên (lọc cứng + embedding + LLM rerank)."""
    if urls.has_link(req.q):
        # Giao diện đã tự chuyển sang lưu link; chặn thêm ở đây để không tốn một lần gọi AI vô nghĩa
        raise HTTPException(400, "Đây là link, không phải câu hỏi. Dán vào mục lưu quán để thêm video.")
    s = get_settings()
    if not user.is_admin and s.user_daily_searches > 0 and users.searches_today(user.id) >= s.user_daily_searches:
        raise HTTPException(429, f"Bạn đã tìm {s.user_daily_searches} lần hôm nay, thử lại ngày mai.")
    if _over_budget():
        log.warning("Đã chạm trần chi phí ngày %.2f USD — tạm dừng tìm kiếm", s.daily_budget_usd)
        raise HTTPException(503, "Hệ thống tạm ngưng tìm kiếm hôm nay, vui lòng thử lại ngày mai.")
    res = search.search(user.id, req.q.strip())
    users.log_event(user.id, "search", data={"q": req.q.strip(), "query": res["query"],
                                             "n": len(res["results"])})
    return res


class EventRequest(BaseModel):
    type: str
    job_id: str | None = None
    data: dict | None = None


@app.post("/me/events", status_code=204)
def track(req: EventRequest, user: users.User = Depends(logged_in)) -> None:
    """Hành vi phía giao diện (xem kết quả, mở Maps…) — dữ liệu cho gợi ý cá nhân hoá sau này."""
    if req.type not in users.CLIENT_EVENTS:
        raise HTTPException(400, f"type phải thuộc {sorted(users.CLIENT_EVENTS)}")
    if req.job_id and not users.owns_job(user.id, req.job_id):
        raise HTTPException(404, "job not found")
    data = req.data if req.data and len(str(req.data)) <= 2000 else None
    users.log_event(user.id, req.type, req.job_id, data)


# Giao diện React (frontend/dist) — phục vụ cùng origin với API để ngrok chỉ cần 1 domain.
# Đặt cuối file để các route API ở trên được ưu tiên.
_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if _DIST.is_dir():
    app.mount("/", StaticFiles(directory=_DIST, html=True), name="ui")
