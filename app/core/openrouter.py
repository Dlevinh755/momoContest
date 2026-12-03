"""Client OpenRouter: chat (text / video) và speech-to-text. Mọi call đều ghi chi phí."""
import base64
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import httpx

from . import budget
from .config import get_settings

TIMEOUT = httpx.Timeout(180.0, connect=15.0)


_client: httpx.Client | None = None
_client_lock = threading.Lock()


def _post(path: str, body: dict) -> dict:
    """POST qua client dùng chung: giữ kết nối TLS giữa các lần gọi (đỡ ~0.1s bắt tay mỗi lần)."""
    global _client
    headers = _headers()
    with _client_lock:
        if _client is None:
            _client = httpx.Client(timeout=TIMEOUT, limits=httpx.Limits(keepalive_expiry=30))
    url = f"{get_settings().openrouter_base_url}{path}"
    try:
        r = _client.post(url, json=body, headers=headers)
    except httpx.RemoteProtocolError:
        # Kết nối giữ sẵn vừa bị server đóng trước khi nhận yêu cầu → gửi lại một lần
        r = _client.post(url, json=body, headers=headers)
    r.raise_for_status()
    return r.json()


@dataclass
class CallResult:
    text: str
    cost_usd: float


def _headers() -> dict:
    key = get_settings().openrouter_api_key
    if not key:
        raise RuntimeError("Thiếu OPENROUTER_API_KEY trong .env")
    return {"Authorization": f"Bearer {key}", "X-Title": "MealMeal"}


def _log_failed(job_id: str | None, kind: str, model: str, tier: int, t0: float) -> None:
    """Ghi cuộc gọi lỗi (cost 0) để tính tỷ lệ lỗi; không bao giờ che lỗi gốc."""
    try:
        budget.log_call(job_id, kind, model, tier, 0.0, int((time.monotonic() - t0) * 1000), ok=False)
    except Exception:
        pass


def _cost(data: dict) -> float:
    usage = data.get("usage") or {}
    try:
        return float(usage.get("cost") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def chat(system: str, user_text: str, *, video_path: Path | None = None, images: list[Path] | None = None,
         model: str | None = None, job_id: str | None = None, tier: int = 0) -> CallResult:
    s = get_settings()
    model = model or s.llm_model
    content: list[dict] = [{"type": "text", "text": user_text}]
    if video_path is not None:
        b64 = base64.b64encode(video_path.read_bytes()).decode()
        content.append({"type": "video_url", "video_url": {"url": f"data:video/mp4;base64,{b64}"}})
    for img in images or []:
        b64 = base64.b64encode(img.read_bytes()).decode()
        content.append({"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}})
    body = {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}],
        "response_format": {"type": "json_object"},
        "temperature": 0,
    }
    if s.llm_reasoning_effort:
        body["reasoning"] = {"effort": s.llm_reasoning_effort}
    kind = "video" if video_path else "image" if images else "text"
    t0 = time.monotonic()
    try:
        data = _post("/chat/completions", body)
        if "error" in data:
            raise RuntimeError(f"OpenRouter error: {data['error']}")
    except Exception:
        _log_failed(job_id, kind, model, tier, t0)
        raise
    res = CallResult(text=data["choices"][0]["message"]["content"] or "", cost_usd=_cost(data))
    budget.log_call(job_id, kind, model, tier, res.cost_usd, int((time.monotonic() - t0) * 1000))
    return res


def transcribe(audio_path: Path, *, model: str | None = None, job_id: str | None = None,
               tier: int = 2) -> CallResult:
    s = get_settings()
    model = model or s.asr_model
    body = {
        "model": model,
        "input_audio": {"data": base64.b64encode(audio_path.read_bytes()).decode(),
                        "format": audio_path.suffix.lstrip(".")},
        "language": "vi",
    }
    t0 = time.monotonic()
    try:
        data = _post("/audio/transcriptions", body)
    except Exception:
        _log_failed(job_id, "asr", model, tier, t0)
        raise
    res = CallResult(text=(data.get("text") or "").strip(), cost_usd=_cost(data))
    budget.log_call(job_id, "asr", model, tier, res.cost_usd, int((time.monotonic() - t0) * 1000))
    return res


def embed(texts: list[str], *, model: str | None = None, job_id: str | None = None) -> tuple[list[list[float]], float]:
    """Embedding cho danh sách văn bản (một request). Trả (vectors theo thứ tự, chi phí)."""
    s = get_settings()
    model = model or s.embed_model
    t0 = time.monotonic()
    try:
        data = _post("/embeddings", {"model": model, "input": texts})
    except Exception:
        _log_failed(job_id, "embed", model, 0, t0)
        raise
    vecs = [d["embedding"] for d in sorted(data["data"], key=lambda d: d["index"])]
    cost = _cost(data)
    budget.log_call(job_id, "embed", model, 0, cost, int((time.monotonic() - t0) * 1000))
    return vecs, cost
