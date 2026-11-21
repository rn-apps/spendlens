"""The ``spendlens`` command-line entry point."""

from collections.abc import Sequence
from importlib.metadata import version as package_version

from rn_forge.cli import CliApp
from rn_forge.commons.runtime.console import console

app = CliApp("spendlens", "SpendLens command-line tools.")


@app.command("version")
def version() -> None:
    """Print the installed spendlens-api version."""
    current = package_version("spendlens-api")
    console.emit(current, quiet_text=current)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the spendlens CLI and return its exit code."""
    return app.run(argv, prog_name="spendlens")
