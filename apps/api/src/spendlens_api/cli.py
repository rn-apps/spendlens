"""The ``spendlens`` command-line entry point."""

from collections.abc import Sequence
from importlib.metadata import version as package_version

from rn_forge.cli import CliApp

app = CliApp(
    "spendlens",
    "SpendLens command-line tools.",
    version=package_version("spendlens-api"),
)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the spendlens CLI and return its exit code."""
    return app.run(argv, prog_name="spendlens")
