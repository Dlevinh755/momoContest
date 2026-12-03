"""API admin chạy lại video cũ. Batch chỉ ở RAM; khi khởi động lại trạng thái sẽ mất."""
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from ..accounts import users
from ..accounts.deps import admin_user
from ..core import budget
from ..extraction import jobs, pipeline, reextract

router = APIRouter()
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="admin-reextract")
_lock = threading.RLock()
_batches: dict[str, dict] = {}
_reserved: dict[str, str] = {}


class StartBatch(BaseModel):
    job_ids: list[str] = Field(min_length=1, max_length=20)
    max_cost_usd: float = Field(default=0.5, gt=0)


def submit(batch_id: str) -> None:
    """Điểm thay thế đồng bộ trong test, cùng quy ước với pipeline.submit."""
    _pool.submit(_run, batch_id)


def _run(batch_id: str) -> None:
    with _lock:
        batch = _batches.get(batch_id)
    if not batch:
        return
    spent = 0.0
    for job_id in batch["job_ids"]:
        if spent >= batch["max_cost_usd"]:
            break
        if budget.over_budget():
            break
        try:
            outcome = reextract.reextract_job(job_id)
            spent += float(outcome.cost or 0)
            batch["spent_usd"] = round(spent, 6)
            batch["items"].append({"job_id": job_id, "ok": outcome.ok, "note": outcome.note,
                                   "before": [_place(p) for p in outcome.before],
                                   "after": [_place(p) for p in outcome.after]})
        except Exception as e:  # noqa: BLE001
            batch["failed"] += 1
            batch["items"].append({"job_id": job_id, "ok": False, "note": str(e)[:200], "before": [], "after": []})
        else:
            if not outcome.ok:
                batch["failed"] += 1
        finally:
            batch["done"] += 1
    with _lock:
        batch["status"] = "done"
        for job_id in batch["job_ids"]:
            if _reserved.get(job_id) == batch_id:
                del _reserved[job_id]


def _place(place) -> dict:
    return {"name": place.name, "address": place.address}


@router.get("/reextract")
def preview(only: str = Query("fix", pattern="^(fix|review|noaddr|all)$"),
            limit: int = Query(100, ge=1, le=500), _: users.User = Depends(admin_user)) -> dict:
    found = jobs.find_stale(pipeline.PIPELINE_VERSION, only=only)[:limit]
    if only == "noaddr":
        found = [{**job, "reason": "noaddr"} for job in found]
    return {"version": pipeline.PIPELINE_VERSION, "count": len(found),
            "estimated_cost_usd": round(len(found) * reextract.EST_COST_USD, 6), "jobs": found}


@router.post("/reextract", status_code=202)
def start(req: StartBatch, _: users.User = Depends(admin_user)) -> dict:
    if budget.over_budget():
        raise HTTPException(503, "Đã chạm trần chi phí hôm nay")
    if len(set(req.job_ids)) != len(req.job_ids):
        raise HTTPException(400, "job_ids không được trùng")
    # Chỉ job done hợp lệ; tránh queued/running dù trạng thái đổi sau preview.
    for jid in req.job_ids:
        job = jobs.get_job(jid)
        if not job or job.status != "done":
            raise HTTPException(409, f"Job {jid} không ở trạng thái done")
    batch_id = uuid.uuid4().hex[:12]
    with _lock:
        conflicts = [jid for jid in req.job_ids if jid in _reserved]
        if conflicts:
            raise HTTPException(409, f"Job đang thuộc batch khác: {', '.join(conflicts)}")
        for jid in req.job_ids:
            _reserved[jid] = batch_id
        _batches[batch_id] = {"status": "running", "done": 0, "failed": 0, "spent_usd": 0.0,
                              "items": [], "job_ids": req.job_ids, "max_cost_usd": req.max_cost_usd}
    try:
        submit(batch_id)
    except Exception:
        with _lock:
            _batches.pop(batch_id, None)
            for jid in req.job_ids:
                if _reserved.get(jid) == batch_id:
                    del _reserved[jid]
        raise
    return {"batch_id": batch_id}


@router.get("/reextract/{batch_id}")
def get_batch(batch_id: str, _: users.User = Depends(admin_user)) -> dict:
    with _lock:
        batch = _batches.get(batch_id)
        if not batch:
            raise HTTPException(404, "Không tìm thấy batch")
        return {k: batch[k] for k in ("status", "done", "failed", "spent_usd", "items")}
