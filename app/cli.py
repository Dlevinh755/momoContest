"""Quản lý tài khoản (không có trang đăng ký công khai).

python -m uv run python -m app.cli create-user <username> [--admin] [--name "Tên hiển thị"]
python -m uv run python -m app.cli set-password <username>
python -m uv run python -m app.cli list-users
python -m uv run python -m app.cli claim-jobs <username>   # gắn các video đã xử lý trước khi có đăng nhập
"""
import argparse
import getpass
import sys

from .accounts import users
from .core import db
from .extraction import jobs
from .places import library


def _ask_password() -> str:
    pw = getpass.getpass("Mật khẩu (tối thiểu 8 ký tự): ")
    if pw != getpass.getpass("Nhập lại: "):
        sys.exit("Hai lần nhập không khớp.")
    return pw


def main() -> None:
    ap = argparse.ArgumentParser(prog="app.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-user")
    c.add_argument("username")
    c.add_argument("--admin", action="store_true")
    c.add_argument("--name")
    sub.add_parser("set-password").add_argument("username")
    sub.add_parser("list-users")
    sub.add_parser("claim-jobs").add_argument("username")
    sub.add_parser("backup", help="sao lưu SQLite ra file").add_argument("path", nargs="?")
    sub.add_parser("enrich", help="bổ sung loại quán / phong cách / giá số cho video cũ (phục vụ tìm kiếm)")
    a = ap.parse_args()

    db.init_db()
    try:
        if a.cmd == "create-user":
            u = users.create_user(a.username, _ask_password(), a.name, a.admin)
            print(f"Đã tạo user '{u.username}'{' (admin)' if u.is_admin else ''}.")
        elif a.cmd == "set-password":
            users.set_password(a.username, _ask_password())
            print("Đã đổi mật khẩu, các phiên đăng nhập cũ đã bị huỷ.")
        elif a.cmd == "list-users":
            for u in users.list_users():
                print(f"{u['id']:>3}  {u['username']:<20} {'admin' if u['is_admin'] else '     '}  "
                      f"{library.count_videos(u['id']):>4} video  đăng nhập lần cuối: {u['last_login_at'] or '—'}")
        elif a.cmd == "claim-jobs":
            match = [u for u in users.list_users() if u["username"].lower() == a.username.lower()]
            if not match:
                sys.exit(f"Không có user '{a.username}'")
            print(f"Đã gắn {library.claim_unowned_jobs(match[0]['id'])} video vào thư viện của {a.username}.")
        elif a.cmd == "backup":
            from datetime import datetime
            print("Đã sao lưu:", db.backup_to(a.path or f"backups/mealmeal-{datetime.now():%Y%m%d-%H%M%S}.db"))
        elif a.cmd == "enrich":
            from .assistant import search
            done = 0
            for job in jobs.list_jobs(100000):
                r = job.result
                if job.status in ("done", "partial") and r and r.places and any(p.category is None for p in r.places):
                    try:
                        done += search.enrich_job(job)
                        print(f"  {job.id}: {', '.join(p.name or '?' for p in r.places)}")
                    except Exception as e:  # noqa: BLE001
                        print(f"  {job.id}: lỗi {e}")
            print(f"Đã bổ sung {done} video.")
    except ValueError as e:
        sys.exit(f"Lỗi: {e}")


if __name__ == "__main__":
    main()
