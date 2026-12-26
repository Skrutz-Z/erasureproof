"""Runtime settings, read once from the environment."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _env(name: str, default: str) -> str:
    return os.environ.get(name) or default


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(
        default_factory=lambda: Path(_env("ERASUREPROOF_DATA_DIR", str(REPO_ROOT / "data")))
    )
    frontend_dist: Path = field(
        default_factory=lambda: Path(
            _env("ERASUREPROOF_FRONTEND_DIST", str(REPO_ROOT / "frontend" / "dist"))
        )
    )
    assistant_mode: str = field(default_factory=lambda: _env("ERASUREPROOF_ASSISTANT", "mock"))
    claude_model: str = field(
        default_factory=lambda: _env("ERASUREPROOF_CLAUDE_MODEL", "claude-sonnet-5-6")
    )
    # Pause between plan steps in the dashboard, so a person can follow the run.
    # Certificates report working time separately from this pause.
    pace_ms: int = field(default_factory=lambda: int(_env("ERASUREPROOF_PACE_MS", "180")))

    @property
    def db_path(self) -> Path:
        return self.data_dir / "erasureproof.db"

    @property
    def signing_key_path(self) -> Path:
        return self.data_dir / "certificate_signing_key.pem"
