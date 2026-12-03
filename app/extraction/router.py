from fastapi import APIRouter, Depends, HTTPException

from ..accounts.deps import Caller, caller
from ..places import library
from . import jobs
from .schema import ExtractRequest, Job
from .submit import SubmitError, submit_url

router = APIRouter()


@router.post("/extract", status_code=202)
def extract(req: ExtractRequest, c: Caller = Depends(caller)) -> dict:
    try:
        return submit_url(c.user, req.url)
    except SubmitError as e:
        raise HTTPException(e.status, e.message) from e


@router.get("/jobs")
def list_jobs(limit: int = 30, c: Caller = Depends(caller)) -> list[Job]:
    """Toàn bộ job (admin / service). User thường dùng /me/videos."""
    if not c.can_see_all:
        raise HTTPException(403, "Chỉ admin")
    return jobs.list_jobs(min(max(limit, 1), 100))


@router.get("/jobs/{job_id}")
def get_job(job_id: str, c: Caller = Depends(caller)) -> Job:
    job = jobs.get_job(job_id)
    if not job or (not c.can_see_all and not library.owns_job(c.user.id, job_id)):
        raise HTTPException(404, "job not found")
    return job
