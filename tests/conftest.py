import pytest


@pytest.fixture(autouse=True)
def _isolated_settings(monkeypatch, tmp_path):
    """Test không phụ thuộc vào .env thật: DB tạm, resolver không cần key, không gọi mạng."""
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setenv("TMP_DIR", str(tmp_path / "tmp"))
    monkeypatch.setenv("RESOLVER", "nominatim")
    monkeypatch.setenv("GOOGLE_MAPS_API_KEY", "")
    monkeypatch.setenv("PUBLIC_TUNNEL", "0")  # không mở ngrok khi test
    monkeypatch.setenv("ADMIN_USERNAME", "")
    monkeypatch.setenv("ADMIN_PASSWORD", "")
    monkeypatch.setenv("RAILWAY_VOLUME_MOUNT_PATH", "")
    monkeypatch.setenv("RAILWAY_PROJECT_ID", "")
    monkeypatch.setenv("COVER_IMAGES", "false")   # không tải ảnh bìa từ mạng; test cần thì bật + giả lập _fetch_image
    from app.core.config import get_settings
    get_settings.cache_clear()
    from app.core import db
    db.init_db()
    # Chạy job ngay lập tức thay vì qua hàng đợi nền, để test không phải chờ
    from app.extraction import pipeline
    monkeypatch.setattr(pipeline, "submit", lambda job_id, url: pipeline.run(job_id, url))
    yield
    get_settings.cache_clear()
