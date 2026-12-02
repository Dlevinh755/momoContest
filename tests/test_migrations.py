import sqlite3

from app.core import db, migrations


def _tables() -> set[str]:
    with db.connect() as conn:
        return {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_fresh_db_applies_all_and_is_idempotent():
    # conftest đã chạy init_db() một lần
    assert {"jobs", "users", "user_videos", "schema_migrations"} <= _tables()
    assert migrations.run() == []  # chạy lại không áp dụng gì thêm
    with db.connect() as conn:
        versions = {r["version"] for r in conn.execute("SELECT version FROM schema_migrations")}
    assert versions == {f.stem for f in migrations.files()}


def test_legacy_db_without_migration_table_is_upgraded(tmp_path, monkeypatch):
    """DB tạo trước khi có migration: bảng jobs thiếu url_hash/video_key/stage, chưa có schema_migrations."""
    path = tmp_path / "old.db"
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE jobs (id TEXT PRIMARY KEY, url TEXT NOT NULL, status TEXT NOT NULL, result TEXT, error TEXT,
                           created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        INSERT INTO jobs VALUES('j1','https://youtu.be/abc123XYZ_-','done',NULL,NULL,'t','t');
    """)
    old.commit()
    old.close()
    monkeypatch.setenv("DB_PATH", str(path))
    from app.core.config import get_settings
    get_settings.cache_clear()
    db.init_db()
    with db.connect() as conn:
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(jobs)")}
        row = conn.execute("SELECT url_hash FROM jobs WHERE id='j1'").fetchone()
    assert {"url_hash", "video_key", "stage"} <= cols
    assert row["url_hash"]  # backfill từ URL
    assert "user_videos" in _tables()


def test_failed_migration_rolls_back(tmp_path, monkeypatch):
    bad = tmp_path / "sql"
    bad.mkdir()
    (bad / "0001_ok.sql").write_text("CREATE TABLE a(x);", encoding="utf-8")
    (bad / "0002_bad.sql").write_text("CREATE TABLE b(x); CREATE TABLE b(x);", encoding="utf-8")
    monkeypatch.setattr(migrations, "DIR", bad)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "x.db"))
    from app.core.config import get_settings
    get_settings.cache_clear()
    try:
        migrations.run()
        raise AssertionError("phải lỗi")
    except sqlite3.OperationalError:
        pass
    assert "a" in _tables() and "b" not in _tables()
    with db.connect() as conn:
        assert [r["version"] for r in conn.execute("SELECT version FROM schema_migrations")] == ["0001_ok"]
