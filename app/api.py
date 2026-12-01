import asyncio
import logging
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Security
from fastapi.security import APIKeyHeader
from fastapi.staticfiles import StaticFiles

from . import db, pipeline, places
from .config import get_settings
from .schema import ExtractRequest, Job

log = logging.getLogger("uvicorn.error")


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    db.init_db()
    try:
        r = places.get_resolver(s.resolver)
        log.info("Resolver: %s", r.name if r else "none")
    except (RuntimeError, ValueError) as e:
        log.warning("Cấu hình resolver lỗi — job sẽ báo lỗi cho đến khi sửa .env: %s", e)
    tunnel = None
    if s.public_tunnel:
        if not s.api_key:
            raise RuntimeError("PUBLIC_TUNNEL=1 nhưng chưa đặt API_KEY trong .env")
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
    if tunnel is not None:
        import ngrok
        await asyncio.to_thread(ngrok.disconnect)


app = FastAPI(title="momo", lifespan=lifespan)

_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
_hits: dict[str, deque] = defaultdict(deque)
_hits_lock = threading.Lock()


def require_key(key: str | None = Security(_key_header)) -> str:
    s = get_settings()
    if not s.api_key:
        raise HTTPException(500, "API_KEY chưa được cấu hình trong .env")
    if not key or not secrets.compare_digest(key, s.api_key):
        raise HTTPException(401, "Sai hoặc thiếu X-API-Key")
    now = time.monotonic()
    with _hits_lock:
        q = _hits[key]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= s.rate_limit_per_min:
            raise HTTPException(429, "Quá nhiều request, thử lại sau 1 phút")
        q.append(now)
    return key


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/extract", status_code=202, dependencies=[Depends(require_key)])
def extract(req: ExtractRequest, bg: BackgroundTasks) -> dict:
    cached = db.find_done_job(req.url)
    if cached:
        return {"job_id": cached, "cached": True}
    job_id = db.create_job(req.url)
    bg.add_task(pipeline.run, job_id, req.url)
    return {"job_id": job_id, "cached": False}


@app.get("/jobs", dependencies=[Depends(require_key)])
def list_jobs(limit: int = 30) -> list[Job]:
    return db.list_jobs(min(max(limit, 1), 100))


@app.get("/jobs/{job_id}", dependencies=[Depends(require_key)])
def get_job(job_id: str) -> Job:
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    return job


# Giao diện React (frontend/dist) — phục vụ cùng origin với API để ngrok chỉ cần 1 domain.
# Đặt cuối file để các route API ở trên được ưu tiên.
_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if _DIST.is_dir():
    app.mount("/", StaticFiles(directory=_DIST, html=True), name="ui")
