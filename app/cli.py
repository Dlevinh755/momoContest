"""Quản lý tài khoản (không có trang đăng ký công khai).

python -m uv run python -m app.cli create-user <username> [--admin] [--name "Tên hiển thị"]
python -m uv run python -m app.cli set-password <username>
python -m uv run python -m app.cli list-users
python -m uv run python -m app.cli claim-jobs <username>   # gắn các video đã xử lý trước khi có đăng nhập
python -m uv run python -m app.cli purge [--apply]          # xem trước / xoá chat cũ + video lỗi (xem --help)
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


def _purge(a) -> None:
    from datetime import date, datetime
    from pathlib import Path

    from .chat import service as chat
    from .core.config import get_settings

    do_chats = a.chats or not a.videos
    do_videos = a.videos or not a.chats
    if a.before:
        try:
            date.fromisoformat(a.before)
        except ValueError:
            sys.exit("--before phải có dạng YYYY-MM-DD")
        if not do_chats:
            sys.exit("--before chỉ áp dụng cho chat")
    dry = not a.apply
    print("XEM TRƯỚC (chưa xoá gì)" if dry else "ĐANG XOÁ")

    if a.apply:  # sao lưu cạnh DB (trên Railway là trong volume nên không mất khi deploy)
        db_path = get_settings().db_path
        target = Path(db_path).parent / "backups" / f"before-purge-{datetime.now():%Y%m%d-%H%M%S}.db"
        print("Đã sao lưu DB trước khi xoá:", db.backup_to(str(target)))

    if do_chats:
        r = chat.purge(a.before, dry)
        scope = f"trước {a.before}" if a.before else "toàn bộ"
        print(f"\nChat ({scope}): {r['messages']} tin nhắn, {r['conversations']} cuộc trò chuyện, "
              f"{r['members']} lượt thành viên, {r['polls']} poll, {r['chat_links']} link, {r['reports']} báo cáo")
    if do_videos:
        bad = jobs.find_bad(include_review=not a.keep_review)
        failed = sum(1 for j in bad if j["reason"] == "failed")
        print(f"\nVideo lỗi / thiếu thông tin: {len(bad)} job ({failed} lỗi, {len(bad) - failed} cần xem lại)")
        ids = [j["id"] for j in bad]
        lib = library.purge_jobs(ids, dry)
        jr = jobs.delete_jobs(ids, dry)
        print(f"  gỡ {lib['library_videos']} video khỏi thư viện người dùng, {lib['sources']} liên kết quán, "
              f"xoá {lib['places']} quán đã lưu (trong đó {lib['places_rated']} có sao / bình luận)")
        print(f"  xoá {jr['jobs']} job, {jr['videos']} bản metadata / transcript")
    if dry:
        print("\nChưa xoá gì. Thêm --apply để xoá thật (DB tự được sao lưu trước).")
    else:
        print("\nXong. Người đang mở app cần tải lại trang.")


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
    pg = sub.add_parser("purge", help="XOÁ HẲN chat cũ và video lỗi / thiếu thông tin (mặc định chỉ xem trước)")
    pg.add_argument("--chats", action="store_true", help="chỉ dọn chat")
    pg.add_argument("--videos", action="store_true", help="chỉ dọn video lỗi")
    pg.add_argument("--before", help="chỉ xoá tin nhắn / poll tạo trước ngày này (YYYY-MM-DD); bỏ trống = xoá toàn bộ chat")
    pg.add_argument("--keep-review", action="store_true",
                    help="giữ video đã xong nhưng còn đánh dấu 'cần xem lại' (mặc định xoá luôn)")
    pg.add_argument("--apply", action="store_true", help="thật sự xoá (sao lưu DB trước); không có cờ này chỉ in số liệu")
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
        elif a.cmd == "purge":
            _purge(a)
    except ValueError as e:
        sys.exit(f"Lỗi: {e}")


if __name__ == "__main__":
    main()
