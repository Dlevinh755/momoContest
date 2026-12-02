"""Khám phá: quán bạn bè đang chia sẻ, xếp bằng luật đơn giản và luôn ghi lý do.

Quy tắc:
- Chỉ lấy quán của BẠN BÈ (người lạ để sau). Mỗi quán theo đúng mức hiển thị của bạn đó (`friends`/`link`; mặc định theo
  `user_settings`), bỏ quán chưa có địa chỉ, quán mình đã lưu, và quán mọi bạn đều chấm thấp (TB dưới 3 sao).
- Chỉ trả `public_card` (không ghi chú riêng/bằng chứng/transcript) cộng sao và nhận xét bạn bè đã để mức chia sẻ.
- Lọc theo thành phố/quận do người dùng nhập tay (không dùng GPS).
- Điểm = 0,6 × sao bạn bè (quán chưa ai chấm tính 0,5) + 0,3 × độ mới (giảm dần, nửa vòng ~14 ngày) + 0,1 × số bạn đã lưu (tối đa 3).
"""
from datetime import datetime, timezone

from ..accounts import users
from ..core import db
from ..social import service as social
from . import shared
from .resolver import district_matches, norm

MIN_AVG_STARS = 3.0
MAX_LIMIT = 50


def _visible_rows(user_id: int, friends: list[int], shared_ids: list[int] | None = None) -> list:
    """Quán bạn bè đang cho bạn bè xem (chưa lọc quán mình đã lưu)."""
    if not friends:
        return []
    extra = f" AND up.shared_place_id IN ({','.join('?' * len(shared_ids))})" if shared_ids else ""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT up.id, up.user_id, up.shared_place_id, up.stars, up.comment, up.visibility, up.created_at, "
            "sp.city, sp.district, sp.address "
            "FROM user_places up JOIN shared_places sp ON sp.id=up.shared_place_id "
            f"WHERE up.deleted_at IS NULL AND COALESCE(sp.address,'')<>'' AND up.user_id IN ({','.join('?' * len(friends))})"
            + extra, [*friends, *(shared_ids or [])]).fetchall()
    private = social.private_by_default(friends)
    return [r for r in rows if (r["visibility"] or ("private" if r["user_id"] in private else "friends")) in ("friends", "link")]


def _mine(user_id: int) -> set[int]:
    with db.connect() as conn:
        return {r[0] for r in conn.execute("SELECT shared_place_id FROM user_places WHERE user_id=? AND deleted_at IS NULL",
                                           (user_id,))}


def _age_days(iso: str) -> float:
    try:
        t = datetime.fromisoformat(iso)
    except ValueError:
        return 365.0
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return max((datetime.now(timezone.utc) - t).total_seconds() / 86400, 0.0)


def _score(avg: float | None, newest_iso: str, n_friends: int) -> float:
    rating = (avg / 5) if avg else 0.5
    recency = 1 / (1 + _age_days(newest_iso) / 14)
    return 0.6 * rating + 0.3 * recency + 0.1 * min(n_friends, 3) / 3


def _name(p: dict) -> str:
    return p.get("display_name") or p.get("username") or "Một người bạn"


def _reason(rows: list, profiles: dict[int, dict], avg: float | None) -> str:
    rated = sorted((r for r in rows if r["stars"]), key=lambda r: (-r["stars"], r["created_at"]))
    if rated:
        top = rated[0]
        who = _name(profiles.get(top["user_id"], {}))
        if len(rated) == 1:
            return f"{who} chấm {top['stars']} sao"
        return f"{who} và {len(rated) - 1} bạn khác chấm trung bình {avg:.1f} sao".replace(".", ",")
    newest = max(rows, key=lambda r: r["created_at"])
    who = _name(profiles.get(newest["user_id"], {}))
    return f"{who} mới lưu quán này" if len(rows) == 1 else f"{who} và {len(rows) - 1} bạn khác đã lưu quán này"


def discover(user_id: int, city: str | None = None, district: str | None = None, limit: int = 30) -> dict:
    """{friends: số bạn, items: [{shared_place_id, card, reason, friends, friends_avg, friends_rated, saved_at}]}."""
    limit = min(max(limit, 1), MAX_LIMIT)
    friends = social.friend_ids(user_id)
    if not friends:
        return {"friends": 0, "items": []}
    mine = _mine(user_id)
    by_sid: dict[int, list] = {}
    for r in _visible_rows(user_id, friends):
        if r["shared_place_id"] not in mine:
            by_sid.setdefault(r["shared_place_id"], []).append(r)

    ranked = []
    for sid, rows in by_sid.items():
        area = " ".join(filter(None, [rows[0]["city"], rows[0]["district"], rows[0]["address"]]))
        if city and norm(city) not in norm(area):
            continue
        if district and not district_matches(district, area):
            continue
        stars = [r["stars"] for r in rows if r["stars"]]
        avg = sum(stars) / len(stars) if stars else None
        if avg is not None and avg < MIN_AVG_STARS:
            continue
        newest = max(r["created_at"] for r in rows)
        ranked.append((_score(avg, newest, len(rows)), newest, sid, rows, avg))
    ranked.sort(key=lambda x: (x[0], x[1]), reverse=True)

    profiles = users.public_profiles(friends)
    items = []
    for _, newest, sid, rows, avg in ranked:
        if len(items) >= limit:
            break
        # Chi tiết quán lấy từ nguồn của người xếp đầu; bạn nào không còn nguồn hợp lệ thì thử người kế tiếp
        for r in sorted(rows, key=lambda r: (r["stars"] is None, -(r["stars"] or 0), r["created_at"])):
            entries = shared.list_places(r["user_id"], [r["id"]], with_friends=False)
            if entries:
                break
        else:
            continue
        card = shared.public_card(entries[0], with_rating=False)
        card.pop("ref", None)  # id nội bộ của bạn: người xem không cần (lưu bằng shared_place_id)
        rated = [x for x in rows if x["stars"]]
        items.append({
            "shared_place_id": sid, "card": card, "reason": _reason(rows, profiles, avg), "saved_at": newest,
            "friends": [{"id": x["user_id"], "username": profiles[x["user_id"]]["username"],
                         "display_name": profiles[x["user_id"]]["display_name"], "stars": x["stars"],
                         "comment": x["comment"] if x["stars"] else None}
                        for x in sorted(rows, key=lambda x: (x["stars"] is None, -(x["stars"] or 0))) if x["user_id"] in profiles],
            "friends_avg": round(avg, 1) if avg else None, "friends_rated": len(rated),
        })
    return {"friends": len(friends), "items": items}


def save(user_id: int, shared_place_id: int) -> str | None:
    """Lưu một quán đang được khám phá về thư viện của mình (mượn nguồn của bạn). 'saved' | 'already' | None
    (quán không còn được bạn bè chia sẻ cho mình)."""
    friends = social.friend_ids(user_id)
    rows = _visible_rows(user_id, friends, [shared_place_id])
    for r in sorted(rows, key=lambda r: r["created_at"], reverse=True):
        outcome = shared.save_borrowed(user_id, r["id"])
        if outcome:
            return outcome
    return None
