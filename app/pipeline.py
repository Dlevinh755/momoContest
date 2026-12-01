from . import db
from .schema import Extraction


def run(job_id: str, url: str) -> None:
    """Pipeline giả cho mốc 1."""
    db.update_job(job_id, "running")
    db.update_job(job_id, "done", result=Extraction(stopped_at_tier=0))
