import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: os.environ.get("DATABASE_URL", ""))
    static_dir: Path = field(default_factory=lambda: Path(os.environ.get(
        "STATIC_DIR", Path(__file__).resolve().parents[2] / "frontend" / "dist")))
