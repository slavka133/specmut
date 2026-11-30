from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SPECMUT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = "ollama"
    llm_model: str = "qwen2.5-coder:7b"
    llm_temperature: float = 0.2
    llm_max_retries: int = 2
    http_timeout: float = 15.0
    mutation_timeout: int = 10
    default_workers: int = 4
    default_output_dir: Path = Path("generated_tests")
    default_reports_dir: Path = Path("reports")
    history_db_path: Path = Path("reports/specmut_history.db")


def get_settings() -> Settings:
    return Settings()
