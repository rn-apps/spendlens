"""The ``spendlens`` command-line entry point."""

from collections.abc import Sequence
from importlib.metadata import version as package_version

from rn_forge.cli import CliApp, CliGroup
from rn_forge.sqlalchemy.migrate import run_migrations

from spendlens_api.config import load_settings

app = CliApp(
    "spendlens",
    "SpendLens command-line tools.",
    version=package_version("spendlens-api"),
)
db = CliGroup(help="Manage the ledger database.")
app.add_typer(db, name="db")


@db.command("upgrade")
def db_upgrade() -> None:
    """Upgrade the database to the latest schema."""
    run_migrations("spendlens_api:migrations", load_settings().database_url)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the spendlens CLI and return its exit code."""
    return app.run(argv, prog_name="spendlens")
