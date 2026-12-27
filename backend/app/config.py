import os
from dataclasses import dataclass, field
from pathlib import Path

SANDBOX_URL = "https://d2fx6o52qv8n2b.cloudfront.net"


def _env(name: str, default: str = ""):
    return field(default_factory=lambda: os.environ.get(name, "") or default, repr=False)


@dataclass(frozen=True)
class Settings:
    database_url: str = _env("DATABASE_URL")
    app_secret: str = _env("APP_SECRET")
    encryption_key: str = _env("ENCRYPTION_KEY")
    tms_base_url: str = _env("TMS_BASE_URL", SANDBOX_URL)
    demo_tms_api_key: str = _env("DEMO_TMS_API_KEY")
    # Render sets RENDER_EXTERNAL_URL itself.
    public_base_url: str = field(
        default_factory=lambda: (
            os.environ.get("PUBLIC_BASE_URL") or os.environ.get("RENDER_EXTERNAL_URL", "")
        )
    )
    worker_enabled: bool = field(
        default_factory=lambda: os.environ.get("WORKER_ENABLED", "true").lower() == "true"
    )
    poll_interval_seconds: int = field(
        default_factory=lambda: int(os.environ.get("POLL_INTERVAL_SECONDS") or 900)
    )
    enable_eval_hooks: bool = field(
        default_factory=lambda: os.environ.get("ENABLE_EVAL_HOOKS", "").lower() == "true"
    )
    console_user: str = _env("CONSOLE_USER", "ops")
    console_password: str = _env("CONSOLE_PASSWORD")
    outreach_limit: int = field(default_factory=lambda: int(os.environ.get("OUTREACH_LIMIT") or 20))
    reminder_minutes: int = field(
        default_factory=lambda: int(os.environ.get("REMINDER_MINUTES") or 60)
    )
    llm_base_url: str = _env("LLM_BASE_URL")
    llm_api_key: str = _env("LLM_API_KEY")
    llm_model: str = _env("LLM_MODEL")
    static_dir: Path = field(
        default_factory=lambda: Path(
            os.environ.get("STATIC_DIR", Path(__file__).resolve().parents[2] / "frontend" / "dist")
        )
    )
