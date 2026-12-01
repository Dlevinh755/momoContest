from contextlib import asynccontextmanager

from fastapi import BackgroundTasks, FastAPI, HTTPException

from . import db, pipeline
from .schema import ExtractRequest, Job


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="momo", lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    return {"ok": True}


@app.post("/extract", status_code=202)
def extract(req: ExtractRequest, bg: BackgroundTasks) -> dict:
    cached = db.find_done_job(req.url)
    if cached:
        return {"job_id": cached, "cached": True}
    job_id = db.create_job(req.url)
    bg.add_task(pipeline.run, job_id, req.url)
    return {"job_id": job_id, "cached": False}


@app.get("/jobs/{job_id}")
def get_job(job_id: str) -> Job:
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(404, "job not found")
    return job
