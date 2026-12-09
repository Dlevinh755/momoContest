"""Contract dữ liệu của bước 1 — đây chính là spec."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Evidence = Literal["caption", "speech", "onscreen"]
JobStatus = Literal["queued", "running", "done", "partial", "download_failed", "error"]


class PlaceCandidate(BaseModel):
    """Một ứng viên chi nhánh do resolver tìm được (người dùng chọn lại khi không chắc). Không do LLM trả về."""
    place_id: str | None = None
    name: str = ""
    address: str | None = None
    lat: float | None = None
    lon: float | None = None
    maps_url: str | None = None
    score: float = 0.0


class Place(BaseModel):
    name: str | None = None
    address: str | None = None
    district: str | None = None
    city: str | None = None
    dishes: list[str] = Field(default_factory=list)
    price_range: str | None = None
    # Phục vụ tìm kiếm: loại quán, phong cách, giá dạng số (VND / người)
    category: str | None = None
    vibe_tags: list[str] = Field(default_factory=list)
    price_min: int | None = None
    price_max: int | None = None
    opening_hours: str | None = None
    review: str | None = None
    timestamps: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    # Điền bởi bước chuẩn hoá (resolver)
    place_id: str | None = None
    resolved_name: str | None = None
    resolved_address: str | None = None
    lat: float | None = None
    lon: float | None = None
    maps_url: str | None = None
    match: float | None = None
    candidates: list[PlaceCandidate] = Field(default_factory=list)   # tối đa 3, tốt nhất trước (xem resolver.resolve)
    # Điền bởi place_images: ảnh khung hình riêng của quán, CHỈ cho video nhiều quán (đường dẫn /place-img/...).
    # Không bao giờ do model trả về (parse_llm xoá). Rỗng thì giao diện dùng ảnh bìa của cả video.
    image: str | None = None


class LLMExtraction(BaseModel):
    """Phần model trả về."""
    places: list[Place] = Field(default_factory=list)
    may_have_more_places: bool = False


class Extraction(LLMExtraction):
    provisional: bool = False
    stopped_at_tier: int = 0
    needs_review: bool = False
    cost_usd: float = 0.0
    transcript: str | None = None
    duration_s: float | None = None          # thời gian xử lý của lần chạy này
    timings: dict[str, float] = Field(default_factory=dict)   # giây theo bước: metadata, download, audio, asr, shrink, llm1/2/3, total
    reused_from: str | None = None           # job_id gốc nếu kết quả được tái sử dụng (cùng video)
    title: str | None = None
    platform: str | None = None
    thumbnail: str | None = None


class ExtractRequest(BaseModel):
    url: str


class Job(BaseModel):
    id: str
    url: str
    status: JobStatus
    stage: str | None = None   # metadata | tier1 | download | asr | tier2 | tier3
    result: Extraction | None = None
    error: str | None = None
    error_message: str | None = None   # câu thông báo dễ hiểu cho người dùng (xem messages.friendly_error)
    created_at: datetime
    updated_at: datetime
