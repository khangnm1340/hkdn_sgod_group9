from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    ai_service_host: str = "0.0.0.0"
    ai_service_port: int = 8100
    backend_base_url: str = "http://127.0.0.1:8000"
    backend_auth_token: str = ""
    easyocr_langs: str = "en,vi"
    cors_origins: str = (
        "http://localhost:5173,http://127.0.0.1:5173,http://127.0.0.1:8100"
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def easyocr_lang_list(self) -> list[str]:
        return [p.strip() for p in self.easyocr_langs.split(",") if p.strip()] or ["en"]


@lru_cache
def get_settings() -> Settings:
    return Settings()
