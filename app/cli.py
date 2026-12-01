"""Quản lý tài khoản (không có trang đăng ký công khai).

python -m uv run python -m app.cli create-user <username> [--admin] [--name "Tên hiển thị"]
python -m uv run python -m app.cli set-password <username>
python -m uv run python -m app.cli list-users
python -m uv run python -m app.cli claim-jobs <username>   # gắn các video đã xử lý trước khi có đăng nhập
"""
import argparse
import getpass
import sys

from . import db, users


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
                      f"{u['videos']:>4} video  đăng nhập lần cuối: {u['last_login_at'] or '—'}")
        elif a.cmd == "claim-jobs":
            match = [u for u in users.list_users() if u["username"].lower() == a.username.lower()]
            if not match:
                sys.exit(f"Không có user '{a.username}'")
            print(f"Đã gắn {users.claim_unowned_jobs(match[0]['id'])} video vào thư viện của {a.username}.")
    except ValueError as e:
        sys.exit(f"Lỗi: {e}")


if __name__ == "__main__":
    main()
