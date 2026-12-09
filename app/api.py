"""Lắp ráp ứng dụng: lifespan, router của từng module và giao diện React. Entry point: app.api:app."""
import asyncio
import logging
import mimetypes
import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.background import BackgroundTask

from .accounts import router as accounts_router
from .accounts import users
from .accounts.deps import logged_in
from .admin import router as admin_router
from .assistant import router as assistant_router
from .chat import links as chat_links
from .chat import router as chat_router
from .core import db
from .core.config import get_settings
from .extraction import jobs, pipeline, place_images
from .extraction import router as extraction_router
from .lists import router as lists_router
from .places import resolver, shared
from .places import router as places_router
from .social import router as social_router

log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    db.init_db()
    jobs.fail_stale()
    shared.sync_all()
    pipeline.add_finish_listener(chat_links.on_job_finished)
    chat_links.reconcile()
    storage = db.storage()
    log.info("Dữ liệu: %s (%s) — %d user, %d video", s.db_path, storage, len(users.list_users()), jobs.count())
    if storage == "ephemeral":
        log.error("!!! CHƯA GẮN VOLUME: dữ liệu ở %s SẼ MẤT ở lần deploy sau. Railway → canvas → chuột phải service "
                  "→ Attach Volume, mount path /data", s.db_path)
    try:
        r = resolver.get_resolver(s.resolver)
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
for _r in (accounts_router, extraction_router, place_images, places_router, assistant_router, social_router, lists_router, chat_router, admin_router):
    app.include_router(_r.router)


@app.get("/health")
def health() -> dict:
    return {"ok": True, "storage": db.storage()}


@app.get("/admin/backup")
def backup(user: users.User = Depends(logged_in)) -> FileResponse:
    """Admin tải bản sao lưu SQLite (nhất quán, chụp lúc gọi)."""
    if not user.is_admin:
        raise HTTPException(403, "Chỉ admin")
    name = f"mealmeal-{datetime.now():%Y%m%d-%H%M%S}.db"
    path = db.backup_to(str(Path(get_settings().tmp_dir) / "backup" / name))
    return FileResponse(path, filename=name, media_type="application/x-sqlite3",
                        background=BackgroundTask(os.remove, path))


# Giao diện React (frontend/dist) — phục vụ cùng origin với API để ngrok chỉ cần 1 domain.
# Đặt cuối file để các route API ở trên được ưu tiên.
_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if _DIST.is_dir():
    mimetypes.add_type("application/manifest+json", ".webmanifest")

    @app.get("/share-target", include_in_schema=False)
    def share_target() -> FileResponse:
        """Điểm nhận "Chia sẻ" của Android (manifest share_target): giao diện đọc ?title&text&url rồi lưu link."""
        return FileResponse(_DIST / "index.html")

    app.mount("/", StaticFiles(directory=_DIST, html=True), name="ui")
