"""Pipeline 3 tầng, chạy từ rẻ đến đắt, dừng sớm khi kết quả đủ tốt.

Tầng 1: metadata → LLM text
Tầng 2: + transcript (Whisper) → LLM text
Tầng 3: + video đã thu nhỏ → LLM video
Mỗi tầng CỘNG THÊM nguồn vào ngữ cảnh, không thay thế nguồn trước.
"""
import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from pydantic import ValidationError

from . import db, fetch, openrouter, places, prompts
from .config import get_settings
from .schema import Extraction, LLMExtraction


def parse_llm(text: str) -> LLMExtraction:
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    start, end = t.find("{"), t.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("không tìm thấy JSON trong output")
    return LLMExtraction.model_validate(json.loads(t[start:end + 1]))


def is_done(ex: LLMExtraction, min_conf: float, min_match: float) -> bool:
    if not ex.places or ex.may_have_more_places:
        return False
    return all(
        p.name and p.confidence >= min_conf and p.place_id and (p.match or 0) >= min_match
        for p in ex.places
    )


@dataclass
class RunOutput:
    extraction: Extraction
    meta: dict = field(default_factory=dict)
    status: str = "done"
    error: str | None = None


def _extract(meta: dict, transcript: str | None, video: Path | None, *, model: str | None,
             job_id: str | None, tier: int) -> tuple[LLMExtraction, float]:
    user = prompts.build_user_text(meta, transcript, video is not None)
    res = openrouter.chat(prompts.SYSTEM, user, video_path=video, model=model, job_id=job_id, tier=tier)
    cost = res.cost_usd
    try:
        return parse_llm(res.text), cost
    except (ValueError, ValidationError) as e:
        # Gọi lại 1 lần, chỉ gửi text (không gửi lại video) kèm lỗi để model sửa
        fix = f"{user}\n\n## OUTPUT TRƯỚC BỊ LỖI ({e})\n{res.text[:4000]}\nHãy trả lại đúng JSON theo schema."
        res2 = openrouter.chat(prompts.SYSTEM, fix, model=model, job_id=job_id, tier=tier)
        return parse_llm(res2.text), cost + res2.cost_usd


def run_tiers(url: str, *, job_id: str | None = None, force_all: bool = False,
              llm_model: str | None = None, asr_model: str | None = None) -> RunOutput:
    s = get_settings()
    resolver = places.get_resolver(s.resolver)
    workdir = Path(s.tmp_dir) / (job_id or "bench")
    total = 0.0
    out = RunOutput(extraction=Extraction())

    def finish(ex: LLMExtraction, tier: int, transcript: str | None) -> Extraction:
        resolved = [places.resolve(p, resolver) for p in ex.places]
        return Extraction(places=resolved, may_have_more_places=ex.may_have_more_places,
                          stopped_at_tier=tier, cost_usd=round(total, 6), transcript=transcript)

    def good(ex: Extraction) -> bool:
        return not force_all and is_done(ex, s.min_confidence, s.min_match)

    try:
        # Tầng 1
        try:
            out.meta = fetch.fetch_metadata(url)
        except fetch.DownloadError as e:
            out.status, out.error = "download_failed", str(e)[:500]
            return out
        ex1, c = _extract(out.meta, None, None, model=llm_model, job_id=job_id, tier=1)
        total += c
        out.extraction = finish(ex1, 1, None)
        if good(out.extraction):
            return out

        # Tầng 2 và 3: lỗi ở đây không được làm mất kết quả các tầng trước đã trả tiền.
        tier = 2
        try:
            try:
                video = fetch.download_video(url, workdir)
            except fetch.DownloadError as e:
                out.status, out.error = "download_failed", str(e)[:500]
                out.extraction.needs_review = True
                return out
            audio = fetch.extract_audio(video)
            transcript = ""
            if audio:
                asr = openrouter.transcribe(audio, model=asr_model, job_id=job_id)
                total += asr.cost_usd
                transcript = asr.text
            ex2, c = _extract(out.meta, transcript, None, model=llm_model, job_id=job_id, tier=2)
            total += c
            out.extraction = finish(ex2, 2, transcript)
            if good(out.extraction):
                return out

            # Tầng 3
            tier = 3
            small = fetch.shrink_video(video, out.meta.get("duration"))
            ex3, c = _extract(out.meta, transcript, small, model=llm_model, job_id=job_id, tier=3)
            total += c
            out.extraction = finish(ex3, 3, transcript)
            out.extraction.needs_review = not is_done(out.extraction, s.min_confidence, s.min_match)
            return out
        except Exception as e:  # noqa: BLE001 — giữ kết quả tốt nhất đã có
            out.status = "partial"
            out.error = f"Tầng {tier} lỗi: {type(e).__name__}: {e}"[:1000]
            out.extraction.needs_review = True
            out.extraction.cost_usd = round(total, 6)
            return out
    finally:
        shutil.rmtree(workdir, ignore_errors=True)


def run(job_id: str, url: str) -> None:
    db.update_job(job_id, "running")
    try:
        out = run_tiers(url, job_id=job_id)
    except Exception as e:  # noqa: BLE001 — job nền phải luôn ghi lại lỗi
        db.update_job(job_id, "error", error=f"{type(e).__name__}: {e}"[:1000])
        return
    if out.meta:
        db.save_video(url, job_id, out.meta, out.extraction)
    db.update_job(job_id, out.status, result=out.extraction, error=out.error)
