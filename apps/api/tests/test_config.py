import dataclasses
from decimal import Decimal
from pathlib import Path

import pytest

from spendlens_api.config import Settings, load_settings

DEFAULT_URL = "postgresql+asyncpg://spendlens:spendlens@localhost:5432/spendlens"


def test_settings_defaults_hold_with_empty_env():
    settings = load_settings({})

    assert settings == Settings(
        database_url=DEFAULT_URL,
        storage_dir=Path(".spendlens/files"),
        key_file=Path(".spendlens/key"),
        llm_enabled=False,
        llm_monthly_cap=Decimal("5.00"),
    )
    assert isinstance(settings.storage_dir, Path)
    assert isinstance(settings.key_file, Path)
    assert isinstance(settings.llm_monthly_cap, Decimal)
    assert settings.llm_monthly_cap == Decimal("5.00")


def test_settings_env_overrides_defaults():
    settings = load_settings(
        {
            "SPENDLENS_DATABASE_URL": "postgresql+asyncpg://u:p@db:5432/x",
            "SPENDLENS_STORAGE_DIR": "/data/files",
            "SPENDLENS_KEY_FILE": "/data/key",
            "SPENDLENS_LLM_ENABLED": "TRUE",
            "SPENDLENS_LLM_MONTHLY_CAP": "12.50",
        }
    )

    assert settings.database_url == "postgresql+asyncpg://u:p@db:5432/x"
    assert settings.storage_dir == Path("/data/files")
    assert settings.key_file == Path("/data/key")
    assert settings.llm_enabled is True
    assert settings.llm_monthly_cap == Decimal("12.50")
    assert isinstance(settings.llm_monthly_cap, Decimal)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("true", True),
        ("TRUE", True),
        ("1", True),
        ("false", False),
        ("False", False),
        ("0", False),
    ],
)
def test_settings_bool_accepts_true_false_one_zero_any_case(text: str, expected: bool):
    assert load_settings({"SPENDLENS_LLM_ENABLED": text}).llm_enabled is expected


def test_settings_bool_rejects_unknown_value():
    with pytest.raises(ValueError, match="SPENDLENS_LLM_ENABLED"):
        load_settings({"SPENDLENS_LLM_ENABLED": "maybe"})


def test_settings_llm_cap_rejects_float_text():
    with pytest.raises(ValueError, match="SPENDLENS_LLM_MONTHLY_CAP"):
        load_settings({"SPENDLENS_LLM_MONTHLY_CAP": "abc"})


def test_settings_is_frozen():
    settings = load_settings({})

    with pytest.raises(dataclasses.FrozenInstanceError):
        settings.llm_enabled = True  # type: ignore[misc]
