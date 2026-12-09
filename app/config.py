"""Runtime settings from environment / .env (see .env.example)."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://pdpss:pdpss@localhost:5433/pdpss"
    # 127.0.0.1 not "localhost": on some systems localhost resolves to
    # IPv6 ::1 first and httpx does not fall back to IPv4.
    gateway_base_url: str = "http://127.0.0.1:8001"
    gateway_timeout_seconds: float = 10.0
    gateway_max_attempts: int = 5
    gateway_batch_size: int = 50
    # Backoff waits are capped so a misbehaving gateway cannot stall a run.
    gateway_backoff_base_seconds: float = 0.5
    gateway_backoff_cap_seconds: float = 30.0


settings = Settings()
