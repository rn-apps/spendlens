"""Tests for the spendlens command-line entry point."""

from importlib.metadata import version

import pytest

from spendlens_api.cli import main


def test_cli_help_lists_version_option(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--help"]) == 0
    assert "--version" in capsys.readouterr().out


def test_cli_version_option_prints_package_version(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"spendlens {version('spendlens-api')}"


def test_cli_unknown_command_exits_nonzero() -> None:
    assert main(["no-such-command"]) != 0
