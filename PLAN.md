# PLAN — MealMeal bước 1 (API trích xuất quán ăn từ video)

Tài liệu gốc: [INTENT.md](INTENT.md). Plan này chỉ ghi phần **cách làm**. Các quyết định đã chốt khi thảo luận:
- Chạy bất đồng bộ, làm theo lát dọc (xong từng tầng end-to-end rồi mới sang tầng sau).
- Public qua ngrok, bảo vệ bằng `X-API-Key`.
- Chuẩn hoá quán bằng Nominatim, dùng tạm thay cho Google Places.
- Chỉ tải video bằng yt-dlp, không dùng cookie, không có upload.
- Pytest cho phần logic thuần. Dùng git, commit theo từng mốc.

## Cấu trúc
```
momo/
  app/
    config.py      # pydantic-settings, đọc .env
    schema.py      # Pydantic: Place, Extraction, Job — đây chính là "spec"
    db.py          # sqlite3: jobs, videos, places, video_places, calls
    openrouter.py  # chat (text/video) + transcription, ghi cost từng call
    fetch.py       # yt-dlp: metadata, tải video ≤480p, ffmpeg tách audio / hạ chất lượng video
    places.py      # interface Resolver + NominatimResolver (1 req/s) + điểm match
    pipeline.py    # 3 tầng + điều kiện dừng
    prompts.py     # prompt trích xuất (tiếng Việt), coi transcript là nguồn có thể sai
    api.py         # FastAPI, auth, rate limit, ngrok
  bench/
    testset.jsonl  # bộ test (bạn điền link + nhãn)
    run.py         # chạy benchmark → reports/bench-<ngày>.md
  tests/           # test_stop.py, test_match.py, test_parse.py
  .env.example  .gitignore  pyproject.toml
```

## Biến môi trường (`.env`)
| Biến | Mặc định | Ghi chú |
|---|---|---|
| `OPENROUTER_API_KEY` | — | bắt buộc |
| `API_KEY` | — | header `X-API-Key` |
| `NGROK_AUTHTOKEN`, `NGROK_DOMAIN` | — | domain tĩnh miễn phí của ngrok, có thể bỏ trống |
| `PUBLIC_TUNNEL` | `0` | `1` thì mở tunnel ngrok khi server khởi động |
| `LLM_MODEL` | `z-ai/glm-5.3-flash` | đổi model ở đây khi benchmark |
| `ASR_MODEL` | `openai/whisper-large-v3-turbo` | |
| `RESOLVER` | `nominatim` | sau này thêm `google` |
| `MAX_VIDEO_SECONDS` | `300` | video dài hơn thì giảm fps lấy mẫu |
| `DB_PATH` | `momo.db` | |

## Contract chính (`app/schema.py`)
- `Place`: `name`, `address?`, `district?`, `city?`, `dishes[]`, `price_range?`, `opening_hours?`, `review?`, `timestamps[]`, `evidence[]` (`caption|speech|onscreen`), `confidence` (0–1), `place_id?`, `lat?`, `lon?`, `match?`.
- `Extraction`: `places[]`, `may_have_more_places`, `stopped_at_tier` (1–3), `needs_review`, `cost_usd`.
- `Job`: `id`, `url`, `status` (`queued|running|done|download_failed|error`), `result?`, `error?`, `created_at`.
- **API:**
  - `POST /extract {url}` → `202 {job_id}`. Nếu URL đã có trong cache thì trả kết quả cũ luôn.
  - `GET /jobs/{id}` → trạng thái và kết quả của job.
  - `GET /health`.
  - Mọi route trừ `/health` đều cần `X-API-Key`. Giới hạn 30 request/phút cho mỗi key; quá thì trả `429`.

## Logic lõi
- **Tầng 1:** `yt_dlp.extract_info(download=False)` lấy title, description, tags, location và duration, rồi gọi LLM ở chế độ text.
- **Tầng 2:**
  - Tải video với format `bv*[height<=480]+ba/b[height<=480]/b` vào `tmp/<job>`.
  - Tách audio: `ffmpeg -ac 1 -ar 16000`.
  - Gửi audio vào `ASR_MODEL` với `language=vi`.
  - Gọi LLM với metadata + transcript.
- **Tầng 3:**
  - Hạ chất lượng video: `ffmpeg -vf "mpdecimate,fps=1,scale=-2:480" -an`.
  - Gửi video dạng base64 qua Responses API của OpenRouter (`input_video`), kèm metadata + transcript.
- **Sau mỗi tầng:**
  - Parse JSON. Nếu lỗi, gọi lại 1 lần kèm thông báo lỗi.
  - Chuẩn hoá từng quán: query `"<tên>, <quận>, <thành phố>, Việt Nam"`, cache theo (tên, quận).
  - `match = 0.6 × name_sim + 0.4 × addr_sim`. Cả hai đều dùng `rapidfuzz.token_set_ratio` trên chuỗi đã bỏ dấu và viết thường.
- **Điều kiện dừng:** `places` khác rỗng **và** mọi quán đều có `name`, `confidence ≥ 0.8`, `place_id` và `match ≥ 0.75` **và** `may_have_more_places` bằng false.
  - Hết tầng 3 mà vẫn chưa đạt thì đặt `needs_review = true`.
  - Nếu tải video lỗi thì dừng ở tầng 1 với `status = download_failed`.
- Luôn xoá `tmp/<job>` sau khi xong. Khi server khởi động, các job đang `running` dở được đánh dấu `error`.

## Các mốc (mỗi mốc 1 commit)
1. **Khung dự án:** `uv init`, thêm các thư viện (fastapi, uvicorn, httpx, pydantic-settings, yt-dlp, rapidfuzz, unidecode, ngrok, pytest), `schema.py`, `db.py`, API job chạy pipeline giả.
   ✅ `POST /extract` → `GET /jobs/{id}` trả kết quả giả.
2. **Tầng 1 end-to-end:** `fetch.py` (metadata), `openrouter.py` (chat), `places.py`, điều kiện dừng, test cho logic dừng, match và parse.
   ✅ Một link YouTube có caption ghi tên quán thì dừng ở tầng 1 với `place_id`. `pytest` pass.
3. **Tầng 2:** tải video, tách audio, Whisper.
   ✅ Video có lời nói nhưng caption không có tên quán thì dừng ở tầng 2.
4. **Tầng 3:** hạ chất lượng video, gọi LLM với video.
   ✅ Video chỉ có chữ trên màn hình thì trích được tên quán ở tầng 3.
5. **Benchmark:** `bench/run.py` với các tuỳ chọn `--force-all-tiers`, `--llm`, `--asr`. Báo cáo gồm độ đúng tên quán (fuzzy ≥ 85), độ đúng quận, tỉ lệ dừng ở từng tầng, chi phí trung bình và độ trễ.
   ✅ Chạy được trên 5 video, có so sánh với baseline `google/gemini-2.5-flash-lite`.
6. **Public:** auth, giới hạn request, ngrok.
   ✅ Gọi qua URL ngrok: thiếu key thì nhận `401`, gọi quá nhiều thì nhận `429`.

## Bộ test (`bench/testset.jsonl`)
Mỗi dòng một video:
`{"url": "...", "platform": "tiktok|youtube|facebook", "kind": "speech|music_only|onscreen|multi", "places": [{"name": "...", "district": "...", "city": "..."}]}`

Mình tạo sẵn 5 dòng mẫu, phần `url` và nhãn để trống cho bạn điền. Video phải do bạn chọn. Mục tiêu là 30 video, phủ đủ 3 nền tảng và 4 loại `kind`.

## Lệnh thường dùng
```powershell
pip install uv
uv sync
uv run uvicorn app.api:app --reload
uv run pytest
uv run python -m bench.run --force-all-tiers
```

## Rủi ro riêng của plan này
- Nominatim có ít dữ liệu quán ăn Việt Nam, nên `match ≥ 0.75` có thể hiếm khi đạt và pipeline sẽ hay chạy đến tầng 3. Benchmark phải đo độ đúng tên quán tách riêng khỏi `place_id`, và đây là lý do chính để chuyển sang Google Places.
- Chưa kiểm chứng GLM-5.3-Flash có hỗ trợ ép output theo JSON schema qua OpenRouter hay không. Nếu không, dùng cách parse + gọi lại 1 lần, như đã ghi ở trên.
- Giới hạn kích thước video khi gửi base64 qua OpenRouter chưa được kiểm chứng. Video sau khi hạ chất lượng cần giữ dưới khoảng 20MB; nếu lớn hơn thì giảm fps.

## Triển khai
Xem [docs/deploy.md](docs/deploy.md): Docker + Railway, volume `/data`, sao lưu `/admin/backup`.

## Giai đoạn sau
Đăng nhập (JWT thay API key), Google Places, cookie/upload, chatbot + pgvector, Docker.

- **Quán là đối tượng chính** (mỗi review video trỏ tới một quán, gộp theo Google `place_id`, gộp/tách bằng tay, nền cho gợi ý quán ngoài danh sách): xem [docs/ideas/restaurants.md](docs/ideas/restaurants.md). Chờ Google Places hoạt động lại.
