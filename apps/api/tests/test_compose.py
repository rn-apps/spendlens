"""The development Postgres service is defined as the harness expects."""

import re
from pathlib import Path

_DEPLOY = Path(__file__).parents[3] / "deploy"


def _service(name: str) -> str:
    """Return the compose block of one service, by indentation."""
    text = (_DEPLOY / "compose.yaml").read_text()
    match = re.search(rf"^  {name}:\n((?:    .*\n|\n)+)", text, re.MULTILINE)
    assert match, f"no service {name!r} in compose.yaml"
    return match.group(1)


def test_compose_defines_postgres_17_service() -> None:
    block = _service("postgres")
    assert re.search(r"^    image: postgres:17$", block, re.MULTILINE)
    assert re.search(r"^    healthcheck:$", block, re.MULTILINE)
    assert "pg_isready" in block


def test_compose_enables_pg_trgm() -> None:
    script = _DEPLOY / "postgres-init" / "01-extensions.sql"
    assert "pg_trgm" in script.read_text()
