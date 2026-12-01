from functools import lru_cache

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
    max_video_seconds: int = 300
    max_video_mb: int = 20

    db_path: str = "momo.db"
    tmp_dir: str = "tmp"

    # Ngưỡng dừng sớm
    min_confidence: float = 0.8
    min_match: float = 0.75


@lru_cache
def get_settings() -> Settings:
    return Settings()
