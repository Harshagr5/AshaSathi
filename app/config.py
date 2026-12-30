from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ASHA_", env_file=".env", extra="ignore")
    database: Path = Path("work/ashasathi.sqlite3")
    llm_mode: Literal["fixture", "openai", "evon"] = "fixture"
    llm_base_url: str = "http://127.0.0.1:8001/v1"
    llm_model: str = "ashasathi-qwen"
    llm_api_key: str = ""
    evon_base_url: str = "https://api.vachana.ai/v1"
    evon_model: str = "evon-v3.5"
    gnani_api_key: str = ""
    gnani_base_url: str = "https://api.vachana.ai"
    stt_model: Literal["prisma-v3.0", "prisma-v2.5"] = "prisma-v3.0"
    stt_language_mode: Literal["multilingual", "auto", "fixed"] = "multilingual"
    tts_model: Literal["timbre-v2.5", "timbre-v3.0"] = "timbre-v2.5"
    tts_voice_v3: str = "Chetana"
    worker_pin: str = "1234"
    anm_pin: str = "5678"
