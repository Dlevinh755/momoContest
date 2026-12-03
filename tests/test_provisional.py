from fastapi.testclient import TestClient

from app import api
from app.accounts import users
from app.extraction import jobs
from app.extraction.schema import Extraction, Place
from app.places import library, shared


def test_provisional_progress_visible_but_not_saved_or_reused():
    with TestClient(api.app) as c:
        # Startup deliberately fails jobs left running by a prior server process.
        # Create the active job after startup so this test exercises a live job.
        user = users.create_user("viewer", "matkhau-viewer-123")
        jid = jobs.create_job("https://youtu.be/provisional")
        jobs.update_job(jid, "running")
        assert jobs.save_provisional(jid, Extraction(places=[Place(name="Quán tạm", address="1 đường A")]))
        library.add_to_library(user.id, "https://youtu.be/provisional", jid)
        job = jobs.get_job(jid)
        assert job.result.provisional
        assert shared.list_places(user.id, with_friends=False) == []
        jobs.set_video_key(jid, "youtube:provisional")
        assert jobs.find_done_by_video_key("youtube:provisional") is None
        c.post("/auth/login", json={"username": "viewer", "password": "matkhau-viewer-123"})
        assert c.get("/me/progress").json() == [{"id": jid, "status": "running", "stage": None,
                                                   "preview": {"places": [{"name": "Quán tạm", "address": "1 đường A"}]}}]


def test_provisional_write_only_applies_while_running():
    jid = jobs.create_job("https://youtu.be/finished")
    jobs.update_job(jid, "done", Extraction(places=[Place(name="Quán thật")]))
    assert not jobs.save_provisional(jid, Extraction(places=[Place(name="Quán tạm")]))
    assert jobs.get_job(jid).result.places[0].name == "Quán thật"
