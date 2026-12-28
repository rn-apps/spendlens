"""Reset the end-to-end database, fill it with made-up data and serve the API.

The database is recreated on every run. Its name is a constant here, and every
`SPENDLENS_*` setting is overwritten, so nothing can reach another database.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import os
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

import asyncpg

from spendlens_api.cli import main

_DATABASE = "spendlens_e2e"
_SERVER = "spendlens:spendlens@localhost:5432"
_DATA = Path(__file__).resolve().parents[3] / "dist" / "e2e" / "data"
_MONTHS = 8

_CHECKING, _CARD = "1", "2"

# Day of the month, merchant, the export's category (empty for none), cents.
# Only the fixed prices recur, so only they become subscriptions; the others
# move by more than the price tolerance from one month to the next.
_FIXED = (
    (5, "STREAMVIEW PLUS", "Entertainment", 1599),
    (9, "PEDALWORKS CLUB", "Health & Wellness", 2900),
)
_VARYING = (
    (3, "ZORBLAT", "", 2140),
    (4, "PINEWOOD BISTRO", "Food & Drink", 3825),
    (6, "HARBORLIGHT", "Home", 4410),
    (8, "GREEN BASKET GROCERS", "Groceries", 11230),
    (11, "QUIBBEX", "", 1775),
    (13, "VANTRILLO", "", 960),
)
_FACTORS = (100, 140, 70)


def _on(months_back: int, day: int) -> date:
    today = date.today()
    index = today.year * 12 + today.month - 1 - months_back
    return date(index // 12, index % 12 + 1, day)


def _us(day: date) -> str:
    return day.strftime("%m/%d/%Y")


def _card_rows() -> list[tuple[date, str, str, str, str]]:
    today = date.today()
    rows: list[tuple[date, str, str, str, str]] = []
    for back in range(_MONTHS, -1, -1):
        charges = [*_FIXED]
        charges += [
            (day, name, category, cents * _FACTORS[back % 3] // 100)
            for day, name, category, cents in _VARYING
        ]
        for day, name, category, cents in charges:
            amount = f"{-cents / 100:.2f}"
            rows.append((_on(back, day), name, category, "Sale", amount))
        rows.append((_on(back, 18), "Payment Thank You-Mobile", "", "Payment", "200.00"))
    rows.append((_on(2, 14), "GREEN BASKET GROCERS", "Groceries", "Return", "23.50"))
    fees = "Fees & Adjustments"
    rows.append((_on(3, 10), "ANNUAL MEMBERSHIP FEE", fees, "Fee", "-95.00"))
    rows.append((_on(1, 16), "PURCHASE INTEREST CHARGE", fees, "Interest", "-12.34"))
    return [row for row in rows if row[0] <= today]


def _checking_rows() -> list[tuple[date, str, str, str]]:
    today = date.today()
    rows: list[tuple[date, str, str, str]] = []
    for back in range(_MONTHS, -1, -1):
        rows.append(
            (_on(back, 1), "NORTHWIND TRADING PAYROLL PPD ID: 5555", "2500.00",
             "ACH_CREDIT")
        )
        rows.append(
            (_on(back, 18), "Chase Credit Crd Autopay PPD ID: 4760", "-200.00",
             "ACH_DEBIT")
        )
        cents = 850 * _FACTORS[back % 3] // 100
        rows.append(
            (_on(back, 12), "Card Purchase NIGHT BAKERY Card 1111",
             f"{-cents / 100:.2f}", "DEBIT_CARD")
        )
    return [row for row in rows if row[0] <= today]


def _write(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def _exports() -> tuple[Path, Path]:
    card = _write(
        _DATA / "card.csv",
        ["Transaction Date", "Post Date", "Description", "Category", "Type",
         "Amount", "Memo"],
        [
            [_us(day), _us(day), description, category, kind, amount, ""]
            for day, description, category, kind, amount in sorted(_card_rows())
        ],
    )
    balance = 5000.0
    lines: list[list[str]] = []
    for day, description, amount, kind in sorted(_checking_rows()):
        balance += float(amount)
        details = "DEBIT" if amount.startswith("-") else "CREDIT"
        lines.append(
            [details, _us(day), description, amount, kind, f"{balance:.2f}", ""]
        )
    checking = _write(
        _DATA / "checking.csv",
        ["Details", "Posting Date", "Description", "Amount", "Type", "Balance",
         "Check or Slip #"],
        lines,
    )
    return checking, card


async def _recreate() -> None:
    connection = await asyncpg.connect(f"postgresql://{_SERVER}/postgres")
    try:
        await connection.execute(f"DROP DATABASE IF EXISTS {_DATABASE} WITH (FORCE)")
        await connection.execute(f"CREATE DATABASE {_DATABASE}")
    finally:
        await connection.close()


def _cli(*arguments: str) -> None:
    if code := main(list(arguments)):
        raise SystemExit(f"spendlens {arguments[0]} failed with {code}")


def seed() -> None:
    """Point the settings at the end-to-end database, recreate it and fill it."""
    os.environ.update(
        SPENDLENS_DATABASE_URL=f"postgresql+asyncpg://{_SERVER}/{_DATABASE}",
        SPENDLENS_STORAGE_DIR=str(_DATA / "files"),
        SPENDLENS_KEY_FILE=str(_DATA / "key"),
        SPENDLENS_LLM_ENABLED="false",
    )
    shutil.rmtree(_DATA, ignore_errors=True)
    _DATA.mkdir(parents=True)
    asyncio.run(_recreate())

    _cli("db", "upgrade")
    _cli("household", "init", "--name", "Example", "--member", "Alex",
         "--member", "Sam")
    for kind, last4, name, owner in (
        ("checking", "1111", "Everyday Checking", "Alex"),
        ("credit_card", "2222", "Sky Card", "Sam"),
    ):
        _cli("account", "add", "--institution", "chase", "--type", kind,
             "--last4", last4, "--name", name, "--owner", owner)
    _cli("key", "init")
    checking, card = _exports()
    _cli("import", "--account", _CHECKING, str(checking))
    _cli("import", "--account", _CARD, str(card))
    # The CLI detects savings opportunities only as part of a report.
    today = date.today()
    _cli("report", "--from", str(today - timedelta(days=364)), "--to", str(today),
         "--out", str(_DATA / "reports"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, type=int)
    port = parser.parse_args().port
    seed()
    sys.stdout.flush()
    os.execv(
        sys.executable,
        [sys.executable, "-m", "uvicorn", "spendlens_api.app:app", "--port", str(port)],
    )
