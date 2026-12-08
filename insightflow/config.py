"""Settings from environment variables / .env (no hard-coded secrets)."""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://insightflow:insightflow@localhost:5434/insightflow"
    ai_provider: str = "lmstudio"
    lmstudio_url: str = "http://localhost:1234"
    local_model: str = "google/gemma-3-12b"
    leadflow_url: str = "http://localhost:8010"
    company_name: str = "Great Lakes Comfort HVAC"  # simulated business
    log_level: str = "INFO"


settings = Settings()
