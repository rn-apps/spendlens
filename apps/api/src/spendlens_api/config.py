"""Settings read from `SPENDLENS_*` environment variables."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path

_TRUE = {"true", "1"}
_FALSE = {"false", "0"}


@dataclass(frozen=True)
class Settings:
    """Typed configuration shared by the database, file store and LLM features."""

    database_url: str = (
        "postgresql+asyncpg://spendlens:spendlens@localhost:5432/spendlens"
    )
    storage_dir: Path = Path(".spendlens/files")
    key_file: Path = Path(".spendlens/key")
    llm_enabled: bool = False
    llm_monthly_cap: Decimal = Decimal("5.00")


def _parse_bool(name: str, text: str) -> bool:
    lowered = text.lower()
    if lowered in _TRUE:
        return True
    if lowered in _FALSE:
        return False
    raise ValueError(f"{name} must be true, false, 1 or 0, got {text!r}")


def _parse_decimal(name: str, text: str) -> Decimal:
    try:
        return Decimal(text)
    except InvalidOperation as exc:
        raise ValueError(f"{name} must be a decimal number, got {text!r}") from exc


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    """Build `Settings` from `env`, using defaults for absent variables."""
    defaults = Settings()
    return Settings(
        database_url=env.get("SPENDLENS_DATABASE_URL", defaults.database_url),
        storage_dir=Path(env.get("SPENDLENS_STORAGE_DIR", str(defaults.storage_dir))),
        key_file=Path(env.get("SPENDLENS_KEY_FILE", str(defaults.key_file))),
        llm_enabled=(
            _parse_bool("SPENDLENS_LLM_ENABLED", env["SPENDLENS_LLM_ENABLED"])
            if "SPENDLENS_LLM_ENABLED" in env
            else defaults.llm_enabled
        ),
        llm_monthly_cap=(
            _parse_decimal(
                "SPENDLENS_LLM_MONTHLY_CAP", env["SPENDLENS_LLM_MONTHLY_CAP"]
            )
            if "SPENDLENS_LLM_MONTHLY_CAP" in env
            else defaults.llm_monthly_cap
        ),
    )
