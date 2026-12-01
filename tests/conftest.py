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
    from app.config import get_settings
    get_settings.cache_clear()
    from app import db
    db.init_db()
    yield
    get_settings.cache_clear()
