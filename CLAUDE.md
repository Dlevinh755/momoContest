# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

momo: FastAPI service that extracts restaurant info from food videos (TikTok / YouTube / Facebook). Goals and decisions: `INTENT.md`; implementation plan: `PLAN.md`. Docs and prompts are in Vietnamese.

## Commands
- Install: `python -m uv sync` (uv is installed via pip on this machine, so prefix with `python -m`)
- Run API: `python -m uv run uvicorn app.api:app --reload` (set `PUBLIC_TUNNEL=1` in `.env` to expose via ngrok)
- Tests: `python -m uv run pytest` · single test: `python -m uv run pytest tests/test_logic.py::test_stops_at_tier1`
- Benchmark: `python -m uv run python -m bench.run [--force-all-tiers] [--llm MODEL] [--asr MODEL]` → `reports/`

## Architecture
- `app/pipeline.py` is the core: 3 tiers, cheap → expensive, each tier ADDS context (metadata → + Whisper transcript → + shrunk video) and re-runs the LLM; stops early when `is_done()` (every place has name, confidence ≥ 0.8, place_id, match ≥ 0.75, and `may_have_more_places` false).
- `app/schema.py` is the contract (Place / Extraction / Job). `app/prompts.py` defines the JSON the LLM must return; keep the two in sync.
- All models go through OpenRouter (`app/openrouter.py`, every call logged with cost in the `calls` table). Model ids come from `.env` (`LLM_MODEL`, `ASR_MODEL`).
- Place resolution is behind the `Resolver` protocol in `app/places.py` (Nominatim now, Google Places planned via `RESOLVER`).
- API is async-by-job: `POST /extract` → `job_id`, `GET /jobs/{id}`; jobs run in FastAPI BackgroundTasks and persist in SQLite (`app/db.py`). Auth = `X-API-Key` + in-memory per-key rate limit.

## Gotchas
- Don't name a setting `PUBLIC`: Windows already defines `PUBLIC=C:\Users\Public`, which breaks pydantic-settings parsing.
- Vietnam's 2025 administrative reform: OSM addresses use new ward names and often no "Quận", so district-based address similarity is weak.
- Downloads use yt-dlp without cookies by design; failures return `status: download_failed` with the tier-1 result.
