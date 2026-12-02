import html
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from ..accounts import users
from ..accounts.deps import logged_in
from ..core import ratelimit
from ..core.config import get_settings
from ..places import shared
from . import service
from .service import ListError

router = APIRouter()

_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"


def _call(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except ListError as e:
        raise HTTPException(e.status, e.message) from e


def _ip(request: Request) -> str:
    return request.client.host if request.client else "?"


# ---------- danh sách của tôi ----------
@router.get("/me/lists")
def my_lists(user: users.User = Depends(logged_in)) -> list[dict]:
    return service.my_lists(user.id)


class CreateList(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=300)


@router.post("/me/lists", status_code=201)
def create_list(req: CreateList, user: users.User = Depends(logged_in)) -> dict:
    ratelimit.check(f"list-create:{user.id}", 30)
    return _call(service.create_list, user.id, req.name, req.description)


@router.get("/me/lists/{list_id}")
def get_list(list_id: int, user: users.User = Depends(logged_in)) -> dict:
    """Xem một danh sách: của chính mình, hoặc của bạn bè khi họ để mức bạn bè / ai có link."""
    return _call(service.view_list, user.id, list_id)


class UpdateList(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=300)
    visibility: str | None = Field(default=None, max_length=10)
    show_ratings: bool | None = None


@router.patch("/me/lists/{list_id}")
def update_list(list_id: int, req: UpdateList, user: users.User = Depends(logged_in)) -> dict:
    fields = req.model_dump(exclude_unset=True)
    return _call(service.update_list, user.id, list_id, name=fields.get("name"),
                 description=fields.get("description"), visibility=fields.get("visibility"),
                 show_ratings=fields.get("show_ratings"), clear_description="description" in fields)


@router.delete("/me/lists/{list_id}", status_code=204)
def delete_list(list_id: int, user: users.User = Depends(logged_in)) -> None:
    _call(service.delete_list, user.id, list_id)


class AddPlaces(BaseModel):
    place_ids: list[int] = Field(min_length=1, max_length=200)


@router.post("/me/lists/{list_id}/places")
def add_places(list_id: int, req: AddPlaces, user: users.User = Depends(logged_in)) -> dict:
    return {"added": _call(service.add_places, user.id, list_id, req.place_ids)}


@router.delete("/me/lists/{list_id}/places/{place_id}", status_code=204)
def remove_place(list_id: int, place_id: int, user: users.User = Depends(logged_in)) -> None:
    _call(service.remove_place, user.id, list_id, place_id)


@router.post("/me/lists/{list_id}/share-link/regenerate")
def regenerate_list_link(list_id: int, user: users.User = Depends(logged_in)) -> dict:
    return {"share_token": _call(service.regenerate_token, user.id, list_id)}


@router.post("/me/places/{place_id}/share-link/regenerate")
def regenerate_place_link(place_id: int, user: users.User = Depends(logged_in)) -> dict:
    token = shared.regenerate_place_token(user.id, place_id)
    if not token:
        raise HTTPException(409, "Quán chưa bật chia sẻ bằng link.")
    return {"share_token": token}


# ---------- danh sách của bạn bè ----------
@router.get("/me/friends/{friend_id}/lists")
def friend_lists(friend_id: int, user: users.User = Depends(logged_in)) -> list[dict]:
    return _call(service.friend_lists, user.id, friend_id)


# ---------- lưu về thư viện của mình ----------
class SaveRequest(BaseModel):
    list_id: int | None = None
    list_token: str | None = Field(default=None, max_length=64)
    place_token: str | None = Field(default=None, max_length=64)
    place_ids: list[int] | None = Field(default=None, max_length=200)  # bỏ trống = cả danh sách


@router.post("/me/save")
def save(req: SaveRequest, user: users.User = Depends(logged_in)) -> dict:
    ratelimit.check(f"share-save:{user.id}", 30)
    if sum(bool(x) for x in (req.list_id, req.list_token, req.place_token)) != 1:
        raise HTTPException(400, "Chọn đúng một trong list_id, list_token hoặc place_token.")
    return _call(service.save_from, user.id, list_id=req.list_id, list_token=req.list_token,
                 place_token=req.place_token, place_ids=req.place_ids)


# ---------- xem công khai qua link (không cần đăng nhập) ----------
@router.get("/share/list/{token}")
def public_list(token: str, request: Request) -> dict:
    ratelimit.check(f"share:{_ip(request)}", 60)
    data = service.view_by_token(token)
    if not data:
        raise HTTPException(404, "Link không hợp lệ hoặc đã bị tắt.")
    return data


@router.get("/share/place/{token}")
def public_place(token: str, request: Request) -> dict:
    ratelimit.check(f"share:{_ip(request)}", 60)
    data = shared.public_place(token)
    if not data:
        raise HTTPException(404, "Link không hợp lệ hoặc đã bị tắt.")
    return data


# ---------- trang /l/<mã>, /p/<mã>: giao diện React + thẻ xem trước (Open Graph) cho Zalo/Messenger ----------
def _page(path: str, title: str, description: str, status: int = 200) -> HTMLResponse:
    base = get_settings().app_url.rstrip("/")
    meta = "\n".join([
        f'<meta property="og:site_name" content="MealMeal" />',
        '<meta property="og:type" content="website" />',
        f'<meta property="og:title" content="{html.escape(title, quote=True)}" />',
        f'<meta property="og:description" content="{html.escape(description, quote=True)}" />',
        f'<meta property="og:url" content="{html.escape(base + path, quote=True)}" />',
        '<meta name="twitter:card" content="summary" />',
        f'<meta name="description" content="{html.escape(description, quote=True)}" />',
    ])
    index = _DIST / "index.html"
    if index.is_file():
        doc = index.read_text(encoding="utf-8")
        doc = re.sub(r"<title>.*?</title>", lambda _: f"<title>{html.escape(title)}</title>", doc, count=1, flags=re.S)
        doc = doc.replace("</head>", meta + "\n</head>", 1)
    else:  # chưa build giao diện (chạy dev): vẫn trả thẻ xem trước
        doc = (f'<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>{html.escape(title)}</title>'
               f"{meta}</head><body>{html.escape(title)}</body></html>")
    return HTMLResponse(doc, status_code=status, headers={"Cache-Control": "no-cache"})


@router.get("/l/{token}", include_in_schema=False)
def list_page(token: str, request: Request) -> HTMLResponse:
    ratelimit.check(f"share:{_ip(request)}", 60)
    data = service.view_by_token(token)
    if not data:
        return _page(f"/l/{token}", "Link không hợp lệ · MealMeal", "Link chia sẻ này không còn dùng được.", 404)
    lst = data["list"]
    owner = lst["owner"] or {}
    who = owner.get("display_name") or owner.get("username") or "một người bạn"
    desc = f"{lst['count']} quán · danh sách của {who}" + (f". {lst['description']}" if lst["description"] else "")
    return _page(f"/l/{token}", f"{lst['name']} · MealMeal", desc[:200])


@router.get("/p/{token}", include_in_schema=False)
def place_page(token: str, request: Request) -> HTMLResponse:
    ratelimit.check(f"share:{_ip(request)}", 60)
    data = shared.public_place(token)
    if not data:
        return _page(f"/p/{token}", "Link không hợp lệ · MealMeal", "Link chia sẻ này không còn dùng được.", 404)
    p = data["card"]["place"]
    owner = data["owner"]
    who = owner.get("display_name") or owner.get("username")
    where = p.get("resolved_address") or ", ".join(x for x in (p.get("address"), p.get("district"), p.get("city")) if x)
    return _page(f"/p/{token}", f"{p['name']} · MealMeal", f"{where} · quán được {who} chia sẻ"[:200])
