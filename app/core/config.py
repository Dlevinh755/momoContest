from functools import lru_cache
from pathlib import PurePosixPath

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"
    llm_model: str = "z-ai/glm-5.3-flash"
    asr_model: str = "openai/whisper-large-v3-turbo"
    # GLM-5.3-Flash không cho tắt reasoning; "minimal" cho 0 token reasoning (nhanh ~7x, rẻ ~14x).
    # Để trống thì dùng mặc định của model.
    llm_reasoning_effort: str = "minimal"

    api_key: str = ""
    rate_limit_per_min: int = 30

    public_tunnel: bool = False  # env PUBLIC_TUNNEL (PUBLIC trùng biến hệ thống Windows)
    ngrok_authtoken: str = ""
    ngrok_domain: str = ""

    # "google" (Places API New) | "nominatim" | "none" = tắt (dừng sớm không cần place_id)
    resolver: str = "google"
    google_maps_api_key: str = ""
    # Video dài hơn mức này chỉ được nghe N giây đầu, bỏ tầng 3 và đánh dấu needs_review. 0 = không giới hạn
    max_video_seconds: int = 600
    max_concurrent_jobs: int = 2  # số video xử lý cùng lúc (ffmpeg tốn RAM; server nhỏ chỉ có 1 GB)
    max_video_mb: int = 20
    # Tầng 3: chỉ lấy khung hình khi cảnh thay đổi; giới hạn số khung để giữ token thấp
    video_height: int = 720   # 360p đọc sai tên đường trên chữ cách điệu ("Tuệ Tĩnh" → "Tỉnh lộ 10"); 720p đúng, tầng 3 đắt ~2x (vẫn < 0,001 USD/video)
    scene_threshold: float = 0.25
    frame_gap_s: float = 1.5      # ít nhất một khung mỗi ngần này giây (chữ nổi hay hiện giữa cảnh, không có đổi cảnh để bắt)
    tail_seconds: float = 3.0     # những giây cuối video (địa chỉ, giờ mở cửa hay hiện ở đó) được lấy dày hơn
    min_frames: int = 4
    max_frames: int = 40
    # Tăng tốc audio trước khi gửi Whisper (tính tiền theo giây audio). 1.0 = tắt
    asr_speed: float = 1.15  # 1.25 làm mất gần nửa transcript khi thử; 1.15 giữ đủ lời

    # Tìm quán bằng ngôn ngữ tự nhiên
    search_model: str = ""              # trống = dùng LLM_MODEL
    embed_model: str = "baai/bge-m3"    # đa ngôn ngữ, xếp hạng tiếng Việt tốt nhất khi so (rẻ nhất)
    search_rerank: bool = True          # LLM xếp hạng lại top khi câu hỏi có phần mô tả mơ hồ
    rerank_top: int = 10

    # Tạo admin đầu tiên khi DB chưa có tài khoản nào (tiện cho server mới). Đặt trong biến môi trường
    # của nền tảng deploy, đăng nhập xong nên xoá ADMIN_PASSWORD và đổi mật khẩu bằng app.cli.
    admin_username: str = ""
    admin_password: str = ""

    # Đăng ký mở. Mặc định TẮT: admin bật khi sẵn sàng (lưu trong DB, ghi đè giá trị này)
    signup_enabled: bool = False
    signup_per_ip_per_hour: int = 5
    app_url: str = "http://localhost:8000"  # gốc của link trong email (xác minh, đặt lại mật khẩu)
    # Gửi email qua SMTP. Để trống SMTP_HOST thì chỉ ghi nội dung email ra log (chạy cục bộ)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    smtp_starttls: bool = True

    db_path: str = "momo.db"
    # Railway tự đặt hai biến này khi chạy trên Railway / khi service có gắn volume
    railway_volume_mount_path: str = ""
    railway_project_id: str = ""
    tmp_dir: str = "tmp"
    # DNS dùng cho tải video (yt-dlp qua curl_cffi). Để trống = theo hệ thống. Cần đặt (vd "8.8.8.8,1.1.1.1") trên máy Windows
    # có card mạng ảo (VirtualBox, OpenVPN, WSL...) vì libcurl (c-ares) đọc cả các DNS "fec0:0:0:ffff::1" không tồn tại
    # của chúng và báo "Resolving timed out" ngẫu nhiên, dù trình duyệt và `requests` vẫn vào mạng bình thường.
    curl_dns_servers: str = ""

    # Ngưỡng dừng sớm
    min_confidence: float = 0.8
    min_match: float = 0.75
    # Sau tầng 2: mọi quán có tên và confidence ≥ ngưỡng này thì dừng luôn (đánh dấu needs_review
    # nếu < min_confidence) thay vì chạy tầng 3 đắt nhất. Đặt = min_confidence để tắt.
    tier2_accept_confidence: float = 0.6
    # Quán chưa có địa chỉ thì chưa coi là xong (không dừng ở tầng 1/2, và tầng 3 xong vẫn thiếu thì needs_review):
    # địa chỉ hay chỉ hiện trên hình ở cuối video nên chỉ tầng 3 đọc được. Tắt (false) nếu chi phí trung bình
    # vượt mục tiêu; đổi lại sẽ dừng sớm với quán chỉ có tên. Chỉ áp khi không dùng place_id của resolver.
    require_address: bool = True
    # Gộp tầng 2 vào tầng 3: không gọi LLM chữ lần hai (hầu như luôn bị bỏ phí vì vẫn phải lên tầng 3). Whisper và
    # shrink_video chạy SONG SONG, rồi MỘT lời gọi có đủ caption + transcript + khung hình. Tắt = thang 3 tầng cũ.
    merge_tier2: bool = True
    # Đọc lại tên / địa chỉ / giờ từ vài ảnh độ phân giải cao quanh lúc chúng hiện trên hình (một lời gọi cho cả video),
    # chỉ với quán có địa chỉ lấy từ hình. Hai lần đọc khác nhau thì needs_review. Tắt = bỏ bước này.
    verify_address: bool = True
    # Video dài (> chunk_min_s giây): chia thành các đoạn chunk_s giây gối nhau chunk_overlap_s giây, mỗi đoạn có khung
    # hình + Whisper riêng và một lời gọi riêng (chạy SONG SONG), rồi gộp trùng (extraction/segments.py). TẮT mặc định:
    # đọc địa chỉ video nhiều quán tốt hơn (#5: 4/4 thay vì 2-3/4) nhưng đoạn lẻ đôi khi bịa thêm quán (#6 ra 2 quán thay
    # vì 1) và tốn khoảng 1,5-2 lần chi phí; cần đo thêm trên nhiều video trước khi bật. Chỉ áp khi merge_tier2 bật.
    chunk_long_videos: bool = False
    chunk_min_s: float = 45.0
    chunk_s: float = 30.0
    chunk_overlap_s: float = 4.0
    chunk_workers: int = 3
    chunk_max_frames: int = 20     # trần khung MỖI đoạn (không để tổng token của video dài vượt xa một lời gọi 40 khung)
    chunk_frame_gap_s: float = 2.2
    verify_height: int = 1024     # cao hơn khung gửi tầng 3 (video_height) để chữ nhỏ rõ hơn
    verify_max_frames: int = 8
    # Video nhiều quán (>= 2 quán có tên): mỗi quán một ảnh khung hình riêng để phân biệt trên giao diện (không tốn thêm
    # lời gọi model). Lấy LÙI `place_image_back_s` giây so với mốc quán hiện lên (mốc thường rơi vào đúng lúc chữ tên quán
    # che món / cảnh), nhưng không lùi qua mốc của quán trước. Ảnh lưu cạnh DB (trong volume trên Railway).
    place_images: bool = True
    # Ảnh bìa của video (`thumbnail` do yt-dlp trả) là URL KÝ CÓ HẠN của CDN (TikTok: tham số x-expires, vài giờ đến vài
    # ngày) nên ảnh cũ trả 403 và giao diện rơi về ảnh mặc định. Bật: tải ảnh về lưu cạnh DB lúc trích xuất và dùng bản lưu.
    cover_images: bool = True
    place_image_back_s: float = 2.0
    place_image_height: int = 480

    # Chống spam / trần chi phí. Ngày tính theo giờ Việt Nam (UTC+7). 0 = không giới hạn.
    daily_budget_usd: float = 1.0
    budget_warn_ratio: float = 0.8  # chi tới tỷ lệ này của trần ngày thì cảnh báo admin (banner + một email/ngày)
    user_daily_videos: int = 30
    user_daily_searches: int = 100
    tz_offset_hours: int = 7
    # Tài khoản tự đăng ký còn mới (dưới N ngày) có hạn mức thấp hơn; chưa xác minh email thì không dùng AI
    new_account_days: int = 7
    new_user_daily_videos: int = 3
    new_user_daily_searches: int = 10

    @model_validator(mode="after")
    def _db_inside_volume(self):
        """Có volume Railway thì DB luôn nằm trong đó, dù mount path hay DB_PATH đặt lệch nhau."""
        mount = self.railway_volume_mount_path
        if mount and not PurePosixPath(self.db_path).is_relative_to(mount):
            self.db_path = str(PurePosixPath(mount) / "momo.db")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
