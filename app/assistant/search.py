"""Tìm quán trong thư viện của user bằng câu hỏi tự nhiên.

    câu hỏi ──LLM──▶ bộ lọc cứng {category, district, giá} + semantic_query (phần mô tả mơ hồ)
        1. lọc cứng các quán trong thư viện
        2. semantic_query → xếp hạng theo độ giống nghĩa (embedding, cache trong SQLite)
        3. LLM rerank top N kèm lý do ngắn (chỉ khi có semantic_query và > 3 ứng viên)
        4. ít hơn 3 quán khớp đủ điều kiện → bổ sung quán "gần giống" (nới giá → khu vực → loại quán)
"""
import hashlib
import json
import logging
import math
import re
from array import array
from collections import OrderedDict
from dataclasses import dataclass, field

from pydantic import BaseModel, ValidationError

from ..accounts import users
from ..core import db, openrouter
from ..core.config import get_settings
from ..extraction import jobs
from ..extraction.schema import Job, Place
from ..places import library
from ..places import shared
from ..social import service as social
from ..places.resolver import norm

log = logging.getLogger("uvicorn.error")

CATEGORIES = ["cafe", "trà sữa", "quán ăn", "nhà hàng", "ăn vặt", "lẩu nướng", "bar", "tiệm bánh"]

# ---------- tiện ích ----------
def parse_price(text: str | None) -> tuple[int | None, int | None]:
    """'25k-30k' → (25000, 30000); 'từ 35k' → (35000, None); '55.000đ' → (55000, 55000)."""
    if not text:
        return None, None
    t = norm(text).replace(".", "").replace(",", "")
    nums = []
    for m in re.finditer(r"(\d+)\s*(k|nghin|ngan|tr|trieu|d|vnd)?", t):
        v, unit = int(m.group(1)), m.group(2) or ""
        if unit in ("tr", "trieu"):
            v *= 1_000_000
        elif unit in ("k", "nghin", "ngan") or v < 1000:
            v *= 1000
        if v >= 1000:
            nums.append(v)
    if not nums:
        return None, None
    if t.startswith("tu ") or "tren" in t:
        return min(nums), None
    if "duoi" in t or "toi da" in t:
        return None, max(nums)
    return min(nums), max(nums)


_DISTRICT_NUM = re.compile(r"\b(?:quan|q|district|d)\s*\.?\s*0*(\d{1,2})\b")


def district_matches(wanted: str, place_text: str) -> bool:
    """'Quận 10' / 'Q10' / 'District 10' / 'Bình Thạnh' so với địa chỉ của quán (bỏ dấu)."""
    w = norm(wanted)
    hay = norm(place_text)
    m = _DISTRICT_NUM.search(w) or re.fullmatch(r"0*(\d{1,2})", w)
    if m:
        return m.group(1) in {x.group(1) for x in _DISTRICT_NUM.finditer(hay)}
    w = re.sub(r"^(quan|huyen|tp|thanh pho|phuong)\s+", "", w)
    return bool(w) and w in hay


def _place_area(p: Place) -> str:
    return " ".join(filter(None, [p.district, p.address, p.city, p.resolved_address]))


def place_text(p: Place, title: str | None = None) -> str:
    """Văn bản đại diện một quán để embedding."""
    parts = [
        p.name,
        p.category,
        ", ".join(p.vibe_tags or []),
        ", ".join(p.dishes or []),
        p.review,
        _place_area(p),
        title,
    ]
    return " | ".join(x for x in parts if x)


# ---------- embedding có cache ----------
def _vec_key(model: str, text: str) -> str:
    return f"{model}|{hashlib.sha1(text.encode()).hexdigest()}"


def vectors(texts: list[str]) -> list[list[float]]:
    model = get_settings().embed_model
    keys = [_vec_key(model, t) for t in texts]
    found: dict[str, list[float]] = {}
    with db.connect() as conn:
        for i in range(0, len(keys), 500):
            chunk = keys[i:i + 500]
            q = f"SELECT key, vec FROM place_vectors WHERE key IN ({','.join('?' * len(chunk))})"
            for r in conn.execute(q, chunk):
                found[r["key"]] = array("f", r["vec"]).tolist()
    missing = [(k, t) for k, t in zip(keys, texts) if k not in found]
    for i in range(0, len(missing), 64):
        batch = missing[i:i + 64]
        vecs, _ = openrouter.embed([t for _, t in batch], model=model)
        with db._lock, db.connect() as conn:
            for (k, _), v in zip(batch, vecs):
                found[k] = v
                conn.execute("INSERT OR REPLACE INTO place_vectors(key,vec,created_at) VALUES(?,?,datetime('now'))",
                             (k, array("f", v).tobytes()))
    return [found[k] for k in keys]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


# ---------- phân tích câu hỏi ----------
class Query(BaseModel):
    category: str | None = None
    district: str | None = None
    city: str | None = None
    min_price: int | None = None
    max_price: int | None = None
    semantic_query: str | None = None


PARSE_SYSTEM = f"""Bạn chuyển câu hỏi tìm quán ăn/uống tiếng Việt thành bộ lọc JSON. Chỉ trả về MỘT object:
{{
  "category": string|null,      // MỘT trong {CATEGORIES} nếu câu hỏi nói rõ loại quán, ngược lại null
  "district": string|null,      // quận/huyện nếu có, chuẩn hoá: "Quận 10", "Bình Thạnh", "Thủ Đức"
  "city": string|null,          // "TP.HCM", "Hà Nội"... nếu có
  "min_price": number|null,     // VND / người
  "max_price": number|null,     // VND / người. "giá rẻ"/"bình dân": quán ăn 50000, cafe 40000; "dưới 100k": 100000
  "semantic_query": string|null // phần mô tả KHÔNG lọc được ở trên (phong cách, không gian, món, dịp),
                                // viết lại thành cụm từ mô tả, vd "không gian thiên nhiên, cây xanh, sân vườn".
                                // null nếu câu hỏi chỉ gồm các điều kiện trên.
}}
Không bịa điều kiện người dùng không nói."""

_parse_cache: "OrderedDict[str, Query]" = OrderedDict()


def _model() -> str | None:
    return get_settings().search_model or None


def _json(text: str) -> dict:
    t = text.strip()
    s, e = t.find("{"), t.rfind("}")
    if s == -1 or e == -1:
        raise ValueError("không có JSON")
    return json.loads(t[s:e + 1])


def parse_query(q: str) -> Query:
    key = norm(q)
    if key in _parse_cache:
        _parse_cache.move_to_end(key)
        return _parse_cache[key]
    try:
        res = openrouter.chat(PARSE_SYSTEM, q, model=_model(), tier=0)
        parsed = Query.model_validate(_json(res.text))
    except (ValueError, ValidationError) as e:
        log.warning("Không phân tích được câu hỏi '%s': %s", q, e)
        parsed = Query(semantic_query=q)
    if parsed.category and norm(parsed.category) not in {norm(c) for c in CATEGORIES}:
        parsed.category = None
    if not any([parsed.category, parsed.district, parsed.city, parsed.min_price, parsed.max_price,
                parsed.semantic_query]):
        parsed.semantic_query = q
    _parse_cache[key] = parsed
    if len(_parse_cache) > 256:
        _parse_cache.popitem(last=False)
    return parsed


# ---------- lọc ----------
@dataclass
class Candidate:
    job: Job
    index: int
    place: Place
    title: str | None
    updated_at: str
    score: float = 0.0
    reason: str | None = None
    relaxed: list[str] = field(default_factory=list)


def _matches(c: Candidate, q: Query, use: set[str]) -> bool:
    p = c.place
    if "price" in use and (q.max_price or q.min_price):
        lo, hi = p.price_min, p.price_max
        if lo is None and hi is None:
            lo, hi = parse_price(p.price_range)
        if q.max_price and lo is not None and lo > q.max_price:
            return False
        if q.min_price and hi is not None and hi < q.min_price:
            return False
    if "category" in use and q.category:
        cat = norm(p.category)
        if cat and cat != norm(q.category):
            return False
        if not cat and norm(q.category) not in norm(f"{p.name} {' '.join(p.dishes)}"):
            return False
    if "district" in use and q.district and not district_matches(q.district, _place_area(c.place)):
        return False
    if "district" in use and q.city and not q.district:
        city = norm(q.city).replace("tp ", "").replace("tp.", "")
        if city and city not in norm(_place_area(c.place)) and not (
                city in ("hcm", "ho chi minh", "sai gon") and re.search(r"hcm|ho chi minh|sai gon", norm(_place_area(c.place)))):
            return False
    return True


def _library(user_id: int) -> list[Candidate]:
    out = []
    for it in library.list_library(user_id, limit=2000):
        if not it.job or not it.job.result or it.job.status not in ("done", "partial"):
            continue
        for i, p in enumerate(it.job.result.places):
            if p.name:
                out.append(Candidate(it.job, i, p, it.job.result.title, it.updated_at))
    return out


# ---------- rerank ----------
RERANK_SYSTEM = """Bạn chấm mức phù hợp của các quán với yêu cầu của người dùng.
Chỉ trả về JSON: {"results": [{"i": số thứ tự, "score": 0-10, "reason": "lý do ngắn ≤ 15 từ, tiếng Việt"}]}
Chấm TẤT CẢ quán. score < 4 nghĩa là không phù hợp. Lý do nêu điểm khớp cụ thể (phong cách, món, giá, khu vực)."""


def rerank(q: str, cands: list[Candidate]) -> list[Candidate]:
    items = [{"i": i, "ten": c.place.name, "loai": c.place.category, "phong_cach": c.place.vibe_tags,
              "mon": c.place.dishes[:6], "gia": c.place.price_range, "khu_vuc": c.place.district,
              "nhan_xet": (c.place.review or "")[:200]} for i, c in enumerate(cands)]
    try:
        res = openrouter.chat(RERANK_SYSTEM, f"Yêu cầu: {q}\nCác quán:\n{json.dumps(items, ensure_ascii=False)}",
                              model=_model(), tier=0)
        scored = {int(r["i"]): r for r in _json(res.text).get("results", []) if "i" in r}
    except (ValueError, KeyError, TypeError) as e:
        log.warning("Rerank lỗi, giữ thứ tự embedding: %s", e)
        return cands
    kept = []
    for i, c in enumerate(cands):
        r = scored.get(i)
        if r is None:
            continue
        c.score = float(r.get("score") or 0) / 10
        c.reason = (r.get("reason") or "")[:120] or None
        if c.score >= 0.4:
            kept.append(c)
    kept.sort(key=lambda c: -c.score)
    return kept


# ---------- tìm ----------
# Thứ tự nới điều kiện: cafe ở quận khác hợp hơn quán ốc đúng quận, nên bỏ loại quán sau cùng
RELAX_ORDER = [("price", "giá"), ("district", "khu vực"), ("category", "loại quán")]


def _filter_reason(c: Candidate, q: Query) -> str:
    bits = []
    if q.category and c.place.category:
        bits.append(c.place.category)
    if q.district and c.place.district:
        bits.append(c.place.district)
    if (q.max_price or q.min_price) and c.place.price_range:
        bits.append(c.place.price_range)
    return " · ".join(bits) or None


def search(user_id: int, q: str, limit: int = 10) -> dict:
    s = get_settings()
    query = parse_query(q)
    lib = _library(user_id)
    full = {"price", "category", "district"}

    strict = [c for c in lib if _matches(c, query, full)]
    extra: list[Candidate] = []
    relaxed_labels: list[str] = []
    if len(strict) < 3:
        use = set(full)
        seen = {(c.job.id, c.index) for c in strict}
        for key, label in RELAX_ORDER:
            if len(strict) + len(extra) >= 3:
                break
            active = {"price": query.max_price or query.min_price, "category": query.category,
                      "district": query.district or query.city}[key]
            if not active:
                continue
            use.discard(key)
            relaxed_labels.append(label)
            for c in lib:
                if (c.job.id, c.index) not in seen and _matches(c, query, use):
                    c.relaxed = list(relaxed_labels)
                    extra.append(c)
                    seen.add((c.job.id, c.index))

    strict.sort(key=lambda c: c.updated_at, reverse=True)
    extra.sort(key=lambda c: c.updated_at, reverse=True)
    # Mọi ứng viên đều vừa một lượt rerank thì LLM sẽ chấm hết, khỏi cần embedding (đỡ ~1 giây)
    all_reranked = s.search_rerank and len(strict) + len(extra) <= s.rerank_top
    if query.semantic_query and (strict or extra) and not all_reranked:
        cands = strict + extra
        qv, *pv = vectors([query.semantic_query] + [place_text(c.place, c.title) for c in cands])
        for c, v in zip(cands, pv):
            c.score = cosine(qv, v)
        strict.sort(key=lambda c: -c.score)
        extra.sort(key=lambda c: -c.score)
    reranked = False
    # Câu hỏi có phần mô tả mơ hồ → LLM chấm lại top N, loại quán không liên quan, kèm lý do.
    # Câu chỉ gồm điều kiện cứng thì không cần (đã lọc chính xác, tiết kiệm 1 lần gọi).
    if query.semantic_query and s.search_rerank and (strict or extra):
        top = (strict + extra)[: s.rerank_top]
        strict_ids = {(c.job.id, c.index) for c in strict}
        top = rerank(q, top)
        reranked = True
        strict = [c for c in top if (c.job.id, c.index) in strict_ids]
        extra = [c for c in top if (c.job.id, c.index) not in strict_ids]

    results = []
    for c in (strict + extra)[:limit]:
        results.append({
            "job_id": c.job.id, "index": c.index,
            "reason": c.reason or _filter_reason(c, query),
            "score": round(c.score, 3), "relaxed": c.relaxed,
        })
    return {"query": query.model_dump(exclude_none=True), "relaxed": relaxed_labels if extra else [],
            "reranked": reranked, "total": len(lib), "results": results}


def discover(user_id: int, city: str | None = None, district: str | None = None, limit: int = 30) -> list[dict]:
    """Friend-only discovery. Return an allowlisted public projection and an explicit recommendation reason."""
    friends = social.friend_ids(user_id)
    if not friends:
        return []
    with db.connect() as conn:
        saved = {r[0] for r in conn.execute("SELECT shared_place_id FROM user_places WHERE user_id=? AND deleted_at IS NULL", (user_id,))}
        private = social.private_by_default(friends)
        rows = conn.execute(
            f"SELECT up.user_id,up.shared_place_id,up.stars,up.visibility,up.created_at,sp.address "
            f"FROM user_places up JOIN shared_places sp ON sp.id=up.shared_place_id "
            f"WHERE up.user_id IN ({','.join('?' * len(friends))}) AND up.deleted_at IS NULL AND COALESCE(sp.address,'')<>''",
            friends).fetchall()
    visible = [r for r in rows if r["shared_place_id"] not in saved and
               (r["visibility"] or ("private" if r["user_id"] in private else "friends")) in ("friends", "link")]
    profiles = users.public_profiles(friends)
    by_user: dict[int, list[dict]] = {}
    for uid in friends:
        by_user[uid] = shared.list_places(uid, with_friends=False)
    candidates = []
    seen = set()
    for r in visible:
        sid = r["shared_place_id"]
        if sid in seen: continue
        seen.add(sid)
        same_place = [x for x in visible if x["shared_place_id"] == sid]
        rated = [x for x in same_place if x["stars"]]
        reason_row = max(rated, key=lambda x: x["stars"]) if rated else max(same_place, key=lambda x: x["created_at"])
        owner = reason_row["user_id"]
        entry = next((p for p in by_user[owner] if p["shared_place_id"] == sid), None)
        if not entry: continue
        place = entry["place"]
        area = " ".join(str(place.get(k) or "") for k in ("city", "district", "address"))
        if city and norm(city) not in norm(area): continue
        if district and not district_matches(district, area): continue
        profile = profiles.get(owner, {})
        top_rating = reason_row["stars"]
        reason = f"{profile.get('display_name') or profile.get('username')} chấm {top_rating} sao" if top_rating else f"{profile.get('display_name') or profile.get('username')} mới lưu quán này"
        safe = {k: place.get(k) for k in ("name","address","district","city","dishes","price_range","price_min","price_max","category","vibe_tags","review","opening_hours","maps_url","resolved_name","resolved_address","lat","lon")}
        candidates.append({"shared_place_id": sid, "place": safe, "reason": reason,
                           "friend": {"id": owner, "username": profile.get("username"), "display_name": profile.get("display_name")},
                           "stars": top_rating, "saved_at": r["created_at"], "source": entry["sources"][0].get("url") if entry["sources"] else None,
                           "_score": (top_rating or 0) * 10 + max(0, 30 - int((__import__('datetime').datetime.now() - __import__('datetime').datetime.fromisoformat(reason_row["created_at"].replace('Z','+00:00')).replace(tzinfo=None)).total_seconds() / 86400)) / 30})
    candidates.sort(key=lambda x: (x["_score"], x["saved_at"]), reverse=True)
    return [{k:v for k,v in x.items() if k != "_score"} for x in candidates[:min(max(limit,1),50)]]


# ---------- bổ sung trường cho video cũ ----------
ENRICH_SYSTEM = f"""Cho danh sách quán đã trích xuất từ một video review và ngữ cảnh video, hãy bổ sung cho TỪNG quán:
category (MỘT trong {CATEGORIES} hoặc null), vibe_tags (0-5 tag phong cách/không gian), price_min, price_max (VND/người hoặc null).
Chỉ trả về JSON: {{"places": [{{"i": số thứ tự, "category": ..., "vibe_tags": [...], "price_min": ..., "price_max": ...}}]}}
Không bịa: không rõ thì để null / []."""


def enrich_job(job: Job) -> bool:
    """Gắn category / vibe_tags / giá số cho job cũ (một lần gọi LLM text). Trả True nếu có cập nhật."""
    r = job.result
    if not r or not r.places:
        return False
    meta = jobs.video_metadata(job.id)
    ctx = {"title": meta.get("title") or r.title, "description": (meta.get("description") or "")[:1500],
           "tags": meta.get("tags"), "transcript": (r.transcript or "")[:3000]}
    places_in = [{"i": i, "name": p.name, "dishes": p.dishes, "price_range": p.price_range, "review": p.review,
                  "district": p.district} for i, p in enumerate(r.places)]
    res = openrouter.chat(ENRICH_SYSTEM, json.dumps({"video": ctx, "places": places_in}, ensure_ascii=False),
                          model=_model(), job_id=job.id, tier=0)
    data = {int(x["i"]): x for x in _json(res.text).get("places", []) if "i" in x}
    changed = False
    for i, p in enumerate(r.places):
        d = data.get(i)
        if not d:
            continue
        cat = d.get("category")
        p.category = cat if cat and norm(cat) in {norm(c) for c in CATEGORIES} else None
        p.vibe_tags = [str(t) for t in (d.get("vibe_tags") or [])][:5]
        p.price_min = d.get("price_min") if isinstance(d.get("price_min"), int) else None
        p.price_max = d.get("price_max") if isinstance(d.get("price_max"), int) else None
        if p.price_min is None and p.price_max is None:
            p.price_min, p.price_max = parse_price(p.price_range)
        changed = True
    if changed:
        jobs.update_job(job.id, job.status, result=r, error=job.error)
    return changed
