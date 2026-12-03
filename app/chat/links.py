"""Link quán dán vào chat: nhận ra link TikTok / YouTube / Facebook / Google Maps, trích xuất quán của người gửi rồi tự
đăng thẻ quán vào cuộc trò chuyện (nên quán vào luôn danh sách quán của nhóm; danh sách đó là ngầm định, xem service).

Luồng: người gửi nhắn chữ có link → `start` (chạy nền) tạo một dòng `chat_links` `pending` cho mỗi link → video đi qua
`extraction.submit.submit_url` (cùng hạn mức/trần chi phí/cache với `POST /extract`, tính vào NGƯỜI GỬI), link Maps đi
qua `places.maps_add` → khi có kết quả `_finalize` đăng thẻ quán của người gửi và cập nhật trạng thái, rồi phát
`message_updated` để chip trong chat đổi trạng thái.

Hai nơi cùng có thể kết thúc một link (luồng nền của `start` và listener khi job xong) nên `_claim` giành quyền xử lý
bằng một UPDATE có điều kiện: mỗi link chỉ được hoàn tất đúng một lần.
"""
import logging
from concurrent.futures import ThreadPoolExecutor

from ..accounts import users
from ..core import db, urls
from ..core.events import log_event
from ..extraction import jobs
from ..extraction.submit import SubmitError, submit_url
from ..places import maps_add, maps_link, shared
from . import service as chat

log = logging.getLogger("uvicorn.error")

MAX_LINKS_PER_MESSAGE = 3   # link thứ 4 trở đi trong cùng một tin chỉ hiện dạng chip, không được xử lý
MAX_CARDS_PER_LINK = 5      # một video có thể nhắc nhiều quán: chỉ đăng tối đa chừng này thẻ cho mỗi link

_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="chat-link")
_FAILED_STATUSES = {"error", "download_failed"}
_ACTIVE_STATUSES = {"queued", "running"}


def submit(fn) -> None:
    """Chạy nền. Test thay hàm này bằng lệnh chạy ngay (giống pipeline.submit và chat_bot.submit)."""
    _pool.submit(fn)


def classify(url: str) -> tuple[str, str] | None:
    """(kind, platform) nếu link xử lý được: 'video' + tiktok|youtube|facebook, hoặc 'maps' + google_maps."""
    platform = urls.platform_of(url)
    if platform:
        return "video", platform
    if maps_link.is_maps_link(url):
        return "maps", "google_maps"
    return None


def find(text: str) -> list[tuple[str, str, str]]:
    """[(url, kind, platform)] của các link xử lý được trong tin, tối đa MAX_LINKS_PER_MESSAGE."""
    out = []
    for u in urls.find_links(text):
        c = classify(u)
        if c:
            out.append((u, *c))
        if len(out) >= MAX_LINKS_PER_MESSAGE:
            break
    return out


# ---------- dòng chat_links ----------
def _row(link_id: int):
    with db.connect() as conn:
        return conn.execute("SELECT * FROM chat_links WHERE id=?", (link_id,)).fetchone()


def _claim(link_id: int) -> bool:
    """Giành quyền hoàn tất link này (pending → working). False nếu nơi khác đã làm."""
    with db._lock, db.connect() as conn:
        return conn.execute("UPDATE chat_links SET status='working', updated_at=? WHERE id=? AND status='pending'",
                            (db.now(), link_id)).rowcount == 1


def _set(link_id: int, status: str, *, added: int = 0, already: int = 0, skipped: int = 0,
         error: str | None = None) -> None:
    with db._lock, db.connect() as conn:
        conn.execute("UPDATE chat_links SET status=?, added=?, already=?, skipped=?, error=?, updated_at=? WHERE id=?",
                     (status, added, already, skipped, error, db.now(), link_id))
    row = _row(link_id)
    if row:
        chat._publish_message(row["message_id"], updated=True)
        log_event(row["user_id"], "chat_link_done", row["job_id"],
                  {"platform": row["platform"], "kind": row["kind"], "status": status, "added": added})


def _attach_job(link_id: int, job_id: str) -> None:
    with db._lock, db.connect() as conn:
        conn.execute("UPDATE chat_links SET job_id=?, updated_at=? WHERE id=?", (job_id, db.now(), link_id))


# ---------- bắt đầu ----------
def start(user: users.User, conv_id: int, message_id: int, text: str) -> bool:
    """Gọi sau khi tin chữ đã được gửi: ghi nhận các link xử lý được và xử lý chúng ở nền. True nếu có link."""
    found = find(text)
    if not found:
        return False
    now = db.now()
    ids = []
    with db._lock, db.connect() as conn:
        for url, kind, platform in found:
            ids.append(conn.execute(
                "INSERT INTO chat_links(message_id,conversation_id,user_id,url,platform,kind,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?)", (message_id, conv_id, user.id, url, platform, kind, now, now)).lastrowid)
    log_event(user.id, "chat_link_sent", data={"conversation_id": conv_id, "links": len(ids),
                                               "platforms": [f[2] for f in found]})
    chat._publish_message(message_id, updated=True)   # chip hiện trạng thái "đang lấy quán" ngay
    for link_id in ids:
        submit(lambda lid=link_id, u=user: _process(u, lid))
    return True


def _process(user: users.User, link_id: int) -> None:
    try:
        row = _row(link_id)
        if not row or row["status"] != "pending":
            return
        if row["kind"] == "maps":
            _process_maps(user, row)
        else:
            _process_video(user, row)
    except Exception:  # noqa: BLE001 — việc nền không được để link kẹt ở "đang lấy"
        log.exception("Không xử lý được link chat %s", link_id)
        if _claim(link_id):
            _set(link_id, "failed", error="Có lỗi khi xử lý link này. Bạn thử gửi lại sau nhé.")


def _process_video(user: users.User, row) -> None:
    try:
        res = submit_url(user, row["url"])
    except SubmitError as e:
        if _claim(row["id"]):
            _set(row["id"], "limited" if e.status in (403, 429, 503) else "failed", error=e.message)
        return
    _attach_job(row["id"], res["job_id"])
    # Job có thể đã xong trước khi dòng này có job_id (nên listener bỏ sót) hoặc là bản cache: kiểm tra lại ngay.
    on_job_finished(res["job_id"])


def _process_maps(user: users.User, row) -> None:
    try:
        upid, _ = maps_add.add_from_link(user.id, row["url"])
    except maps_add.MapsAddError as e:
        if _claim(row["id"]):
            _set(row["id"], "limited" if e.status == 429 else "failed", error=e.message)
        return
    if _claim(row["id"]):
        _finalize(row, [upid])


# ---------- khi job xong ----------
def on_job_finished(job_id: str) -> None:
    """Hoàn tất mọi link chat đang chờ job này (listener của pipeline, cũng được gọi lúc khởi động và sau submit)."""
    job = jobs.get_job(job_id)
    if not job or job.status in _ACTIVE_STATUSES:
        return
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM chat_links WHERE job_id=? AND status='pending' AND kind='video'",
                            (job_id,)).fetchall()
    for row in rows:
        if not _claim(row["id"]):
            continue
        if job.status in _FAILED_STATUSES or not job.result:
            _set(row["id"], "failed", error=job.error_message or "Không xử lý được video này.")
        else:
            _finalize(row, shared.place_ids_for_job(row["user_id"], job_id))


def reconcile() -> None:
    """Lúc khởi động: link đang chờ mà job đã kết thúc (server khởi động lại giữa chừng) thì hoàn tất nốt."""
    with db.connect() as conn:
        pending = conn.execute("SELECT DISTINCT job_id FROM chat_links WHERE status='pending' AND job_id IS NOT NULL"
                               ).fetchall()
        orphan = conn.execute("SELECT id FROM chat_links WHERE status='pending' AND job_id IS NULL").fetchall()
    for r in pending:
        on_job_finished(r["job_id"])
    for r in orphan:   # chưa kịp có job khi server tắt: không còn gì để chờ
        if _claim(r["id"]):
            _set(r["id"], "failed", error="Máy chủ vừa khởi động lại khi đang xử lý link này. Bạn gửi lại link nhé.")


# ---------- đăng thẻ quán ----------
def _finalize(row, place_ids: list[int]) -> None:
    """Đăng thẻ quán của người gửi vào cuộc trò chuyện (quán đã có trong danh sách thì bỏ qua) rồi chốt trạng thái."""
    link_id, conv_id, sender = row["id"], row["conversation_id"], row["user_id"]
    added = already = skipped = 0
    try:
        with db._lock, db.connect() as conn:
            conv, _ = chat._require_member(conn, conv_id, sender)
            chat._check_can_send(conn, conv, sender)   # còn là thành viên, không bị chặn, còn là bạn (1-1)
            have = {p["shared_place_id"] for p in chat._place_messages(conn, conv_id, set()) if p["shared_place_id"]}
        posted: list[int] = []
        for upid in place_ids:
            if added >= MAX_CARDS_PER_LINK:
                break
            snap = shared.chat_snapshot(sender, upid, False)
            if not snap:   # chưa có địa chỉ: chưa đủ thông tin để chia sẻ
                skipped += 1
                continue
            if snap["shared_place_id"] in have:
                already += 1
                continue
            with db._lock, db.connect() as conn:
                posted.append(chat._insert(conn, conv_id, sender, "place", None, snap))
            have.add(snap["shared_place_id"])
            added += 1
        for mid in posted:
            chat._publish_message(mid)
    except chat.ChatError:   # người gửi đã rời nhóm / bị chặn / hết là bạn: quán vẫn nằm trong thư viện của họ
        _set(link_id, "empty", skipped=len(place_ids))
        return
    if added:
        log_event(sender, "chat_place_sent", data={"conversation_id": conv_id, "via": "link", "count": added})
    _set(link_id, "done" if (added or already) else "empty", added=added, already=already, skipped=skipped)
