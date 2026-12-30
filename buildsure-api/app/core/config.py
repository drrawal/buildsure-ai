import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# LangChain can send every step to an outside service when these are set. Project documents must never leave this way.
for _name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING", "LANGCHAIN_TRACING_V2"):
    os.environ[_name] = "false"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BUILDSURE_", env_file=".env", extra="ignore")

    env: Literal["development", "test", "production"] = "development"
    database_url: str = "sqlite:///./var/buildsure.db"
    storage_dir: Path = Path("./var/files")
    allowed_origins: list[str] = ["http://localhost:5173"]
    public_ui_url: str = "http://localhost:5173"

    cookie_secure: bool = False
    session_hours: int = 12
    session_idle_minutes: int = 120
    max_failed_logins: int = 5
    lockout_minutes: int = 15

    max_upload_mb: int = 100
    max_pages: int = 1000

    run_worker_in_api: bool = True
    job_poll_seconds: float = 1.0
    job_lease_minutes: int = 2  # a running job renews its claim, so this only delays recovery after a crash

    require_image_verification: bool = True
    ocr_threads: int = -1  # -1 uses every core

    ollama_url: str = ""
    ollama_model: str = "qwen3.5:9b"
    ollama_timeout_seconds: int = 120
    embedding_model: str = ""  # an Ollama embedding model turns on search by meaning, e.g. nomic-embed-text
    deep_agent: bool = False  # lets the local model choose read-only tools when no fixed skill fits a question

    storage: Literal["local", "s3"] = "local"  # "s3" works with MinIO and other S3-compatible servers
    s3_endpoint: str = ""  # host:port
    s3_access_key: str = ""
    s3_secret_key: str = ""
    s3_bucket: str = "buildsure"
    s3_secure: bool = True

    clamav_host: str = ""  # a ClamAV server that checks every upload before it is stored
    clamav_port: int = 3310
    clamav_timeout_seconds: int = 60

    redis_url: str = ""  # wakes workers at once; without it they look for work every second
    mcp_enabled: bool = False  # read-only tools for other AI programs, at /mcp, with personal access tokens

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""

    @model_validator(mode="after")
    def production_guards(self) -> "Settings":
        if self.env == "production":
            self.cookie_secure = True
            if self.database_url.startswith("sqlite"):
                raise ValueError("Production requires PostgreSQL; SQLite is for development only")
        if self.storage == "s3" and not (self.s3_endpoint and self.s3_access_key and self.s3_secret_key):
            raise ValueError("S3 storage needs an endpoint, an access key and a secret key")
        if (self.embedding_model or self.deep_agent) and not self.ollama_url:
            raise ValueError("Search by meaning and the deep agent need BUILDSURE_OLLAMA_URL")
        return self

    @property
    def allow_unapproved_rules(self) -> bool:
        """Outside production, unapproved rules run but every finding is marked provisional."""
        return self.env != "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()
