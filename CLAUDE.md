# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

MealMeal (internal name `momo` is kept for the DB file `momo.db`, cookie `momo_session` and package names): FastAPI service that extracts restaurant info from food videos (TikTok / YouTube / Facebook). Goals and decisions: `INTENT.md`; implementation plan: `PLAN.md`. Docs and prompts are in Vietnamese.

## Commands
- Install: `python -m uv sync` (uv is installed via pip on this machine, so prefix with `python -m`)
- Run API: `python -m uv run uvicorn app.api:app --reload` (set `PUBLIC_TUNNEL=1` in `.env` to expose via ngrok)
- Backfill search fields (category / vibe_tags / numeric price) for old videos: `python -m uv run python -m app.cli enrich`
- Accounts (no public signup): `python -m uv run python -m app.cli create-user <name> [--admin]` · `set-password` · `list-users` · `claim-jobs <name>` (attach pre-login jobs to a library)
- Deploy: `Dockerfile` (UI build + Python + ffmpeg + deno) → Railway with a volume at `/data`; steps in `docs/deploy.md`. Local image test: `docker build -t mealmeal:local .`. Admin can download a consistent SQLite backup at `GET /admin/backup`; `python -m app.cli backup [path]`. First admin on an empty DB comes from `ADMIN_USERNAME`/`ADMIN_PASSWORD`.
- Tests: `python -m uv run pytest` · single test: `python -m uv run pytest tests/test_logic.py::test_stops_at_tier1`
- Benchmark: `python -m uv run python -m bench.run [--force-all-tiers] [--llm MODEL] [--asr MODEL]` → `reports/`
- UI (React + Vite + Tailwind v4 in `frontend/`): `npm run build` there → `frontend/dist`, which FastAPI serves at `/` (same origin as the API, so one ngrok domain covers both). Dev with hot reload: `npm run dev` (port 5173, proxies API to :8000). Rebuild after UI changes or the server keeps serving the old bundle. Logo: redrawn as SVG in `frontend/src/Logo.jsx` (`Mark`, `Icon`) and `frontend/public/favicon.svg`; the original raster design is kept in `docs/brand/logo-original.webp` (v2: cat head + chopsticks, wordmark "MealMeal" capitalised; v1 cat-in-bowl is `logo-v1-cat-bowl.webp`).

## Architecture
- `app/pipeline.py` is the core: 3 tiers, cheap → expensive, each tier ADDS context (metadata → + Whisper transcript → + shrunk video) and re-runs the LLM; stops early when `is_done()` (every place has name, confidence ≥ 0.8, place_id, match ≥ 0.75, and `may_have_more_places` false).
- Cost controls (all in `app/config.py`, overridable via `.env`): after tier 2, `TIER2_ACCEPT_CONFIDENCE` (0.6) stops before the expensive tier 3 and marks `needs_review`; tier 3 sends only scene-change frames at `VIDEO_HEIGHT` (360p), clamped to `MIN_FRAMES`..`MAX_FRAMES` with even sampling as fallback; audio is sped up `ASR_SPEED` (1.15x; 1.25 dropped ~half the transcript in testing) because Whisper bills per audio second; `POST /extract` refuses NEW videos (cached ones always pass) when `DAILY_BUDGET_USD` (sum of `calls.cost_usd` since local midnight, `TZ_OFFSET_HOURS`) is reached (503) or a non-admin user exceeds `USER_DAILY_VIDEOS` (429).
- Natural-language search (`app/search.py`, `POST /me/search`): LLM parses the question into hard filters (category, district, price) + `semantic_query`; hard filters run in Python over the user's library; `semantic_query` ranks by embedding (`EMBED_MODEL`, default `baai/bge-m3`, vectors cached in SQLite `place_vectors`); then an LLM rerank scores the top `RERANK_TOP` and drops score < 0.4 (only when there is a semantic part). Fewer than 3 strict matches → relax price → district → category and flag those as "gần giống". Each search is logged as a `search` user event.
- `app/schema.py` is the contract (Place / Extraction / Job). `app/prompts.py` defines the JSON the LLM must return; keep the two in sync.
- All models go through OpenRouter (`app/openrouter.py`, every call logged with cost in the `calls` table). Model ids come from `.env` (`LLM_MODEL`, `ASR_MODEL`).
- Place resolution is behind the `Resolver` protocol in `app/places.py`: `google` (default, Places API (New) Text Search with a minimal field mask, needs `GOOGLE_MAPS_API_KEY`), `nominatim`, or `none` (then `is_done()` drops the place_id/match requirement). Lookups are cached in SQLite `geo_cache` so the same query is never billed twice; resolver errors are logged and leave the place unresolved instead of failing the job.
- Reuse: `app/urls.py` canonicalizes URLs (drops tracking params, normalizes youtu.be/shorts) → `jobs.url_hash` cache hit in `POST /extract`; after metadata, `jobs.video_key` (`platform:id`) catches short links. Only `done` jobs are reused.
- Jobs expose `stage` (metadata → tier1 → download → asr → tier2 → tier3) for the UI progress view.
- API is async-by-job: `POST /extract` → `job_id`, `GET /jobs/{id}`; jobs run in FastAPI BackgroundTasks and persist in SQLite (`app/db.py`).
- Auth (`app/users.py`, `app/api.py`): username/password (scrypt) → opaque session token in httpOnly cookie `momo_session` (DB stores only its sha256, 30 days, revoked on logout/password change). `X-API-Key` still works as a service caller (user=None) for scripts. Non-admin users only see jobs in their own library (`GET /jobs/{id}` → 404 otherwise); `GET /jobs` is admin/service only.
- Personalization data model: `jobs` are shared across users (a video is never paid for twice); `user_videos` is each user's library (soft delete via `deleted_at`, unique per `url_hash`); `user_events` is the behaviour log for the future recommendation agent (`login`, `video_submitted`, `video_removed`, `note_updated` server-side; client events whitelisted in `users.CLIENT_EVENTS` via `POST /me/events`). Add new event types there rather than new tables.

## Gotchas
- Cloud/datacenter IPs are often blocked by YouTube ("Sign in to confirm you're not a bot"); yt-dlp needs `deno` + `yt-dlp-ejs` (both in the image). Verify downloads on the real server after deploying.
- GLM-5.3-Flash on OpenRouter rejects disabling reasoning (`enabled:false` / `effort:none` → 400). `LLM_REASONING_EFFORT=minimal` gives 0 reasoning tokens (~7x faster, ~14x cheaper); keep it unless a model needs reasoning.
- Don't name a setting `PUBLIC`: Windows already defines `PUBLIC=C:\Users\Public`, which breaks pydantic-settings parsing.
- Tests use `tests/conftest.py` (autouse) to isolate from the real `.env`: temp DB, `RESOLVER=nominatim`, no Google key. Mock `places.resolve` / `httpx.post` rather than hitting the network.
- Vietnam's 2025 administrative reform: OSM addresses use new ward names and often no "Quận", so district-based address similarity is weak.
- Downloads use yt-dlp without cookies by design; failures return `status: download_failed` with the tier-1 result.
