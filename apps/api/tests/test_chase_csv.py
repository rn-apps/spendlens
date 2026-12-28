import csv
import io
import json
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from spendlens_api.ingest.base import ParserKey, get_parser
from spendlens_api.ingest.normalize import normalize_rows
from spendlens_api.ingest.parsers import chase  # noqa: F401 - registers the parsers
from spendlens_api.ingest.parsers.chase.common import classify_checking

FIXTURES = Path(__file__).parent / "fixtures" / "chase"
ACCOUNTS = {"card": "credit_card", "checking": "checking"}


def parser(account: str):
    return get_parser(ParserKey("chase", ACCOUNTS[account], "csv"))


def data(account: str) -> bytes:
    return (FIXTURES / f"{account}-2026-10.csv").read_bytes()


def expected(account: str) -> dict[str, int]:
    text = (FIXTURES / f"{account}-2026-10.expected.json").read_text()
    return json.loads(text)["csv"]


def rows(account: str):
    return parser(account).parse(data(account)).rows


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_csv_row_count_matches_expected(account: str):
    posted = [row for row in rows(account) if not row.pending]

    assert len(posted) == expected(account)["row_count"]


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_csv_sums_match_expected(account: str):
    amounts = [row.amount_minor for row in normalize_rows(rows(account), "USD")[0]]

    assert -sum(a for a in amounts if a < 0) == expected(account)["debit_sum_minor"]
    assert sum(a for a in amounts if a > 0) == expected(account)["credit_sum_minor"]


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_csv_signs_follow_account_point_of_view(account: str):
    for row in rows(account):
        if row.transaction_type == "purchase":
            assert row.amount < 0
        if row.transaction_type in ("refund", "income"):
            assert row.amount > 0
        if row.transaction_type == "card_payment":
            assert (row.amount > 0) is (account == "card")


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_csv_rows_carry_original_columns(account: str):
    records = csv.reader(io.StringIO(data(account).decode()))
    header = next(records)
    source = [
        dict(zip(header, (value.strip() for value in record), strict=False))
        for record in records
    ]

    assert [row.columns for row in rows(account)] == source


def test_chase_csv_skips_pending_rows():
    normalized, skipped = normalize_rows(rows("checking"), "USD")

    assert skipped == 1
    assert len(normalized) == expected("checking")["row_count"]


@pytest.mark.parametrize("balance", ["", "pending"])
def test_chase_csv_balance_that_is_not_a_number_marks_pending(balance: str):
    text = (
        "Details,Posting Date,Description,Amount,Type,Balance,Check or Slip #\n"
        f"DEBIT,10/24/2026,SHOP,-1.00,DEBIT_CARD,{balance},\n"
    )

    assert parser("checking").parse(text.encode()).rows[0].pending


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_csv_bad_header_raises_value_error(account: str):
    broken = data(account).replace(b"Amount", b"Total", 1)

    with pytest.raises(ValueError, match="Amount"):
        parser(account).parse(broken)


@pytest.mark.parametrize("account", ACCOUNTS)
def test_chase_csv_parsers_are_registered(account: str):
    found = parser(account)

    assert found.name == f"chase-{ACCOUNTS[account]}-csv"
    assert found.version == ("1" if account == "card" else "4")


def test_chase_csv_card_rows_have_dates_types_and_hints():
    by_name = {row.description: row for row in rows("card")}
    coffee = by_name["MAPLE COFFEE HOUSE"]

    assert coffee.txn_date == date(2026, 9, 18)
    assert coffee.posting_date == date(2026, 9, 19)
    assert coffee.category_hint == "food/restaurants"
    assert by_name["Payment Thank You-Mobile"].category_hint is None
    assert [row.transaction_type for row in by_name.values()] == [
        *["purchase"] * 4,
        "refund",
        "adjustment",
        "card_payment",
        "fee",
        "interest",
    ]


def test_chase_csv_checking_rows_have_types_and_merchants():
    found = [
        (row.transaction_type, row.merchant_text)
        for row in rows("checking")
        if not row.pending
    ]

    assert all(row.txn_date is None for row in rows("checking"))
    assert found == [
        ("income", "ACME WIDGETS"),
        ("other", "CHECK 1234"),
        ("purchase", "CORNER MARKET SPRINGFIELD CA"),
        ("refund", "PAPER STORE"),
        ("transfer", "ATM withdrawal"),
        ("card_payment", "Chase"),
        ("transfer", "Zelle Person A"),
        ("fee", "Chase fee"),
        ("income", "Interest"),
    ]


@pytest.mark.parametrize(
    ("description", "amount", "kind", "merchant"),
    [
        ("Zelle Payment From Person B 12345", "5.00", "transfer", "Zelle Person B"),
        ("Payment To Chase Card Ending IN 1234", "-5.00", "card_payment", "Chase"),
        ("Online Transfer To Sav ...1234", "-5.00", "transfer", "Sav ...1234"),
        ("Non-Chase ATM Withdraw 01/02", "-5.00", "transfer", "ATM withdrawal"),
        ("Non-Chase ATM Fee-With", "-5.00", "fee", "Chase fee"),
        ("Remote Online Deposit 1", "5.00", "other", "Remote Online Deposit 1"),
        ("CITY POWER Web ID: 99 A1B2", "-5.00", "purchase", "CITY POWER"),
        ("MYSTERY CREDIT", "5.00", "other", "MYSTERY CREDIT"),
    ],
)
def test_chase_csv_checking_description_table(
    description: str, amount: str, kind: str, merchant: str
):
    text = (
        "Details,Posting Date,Description,Amount,Type,Balance,Check or Slip #\n"
        f"DEBIT,10/24/2026,{description},{amount},X,1.00,\n"
    )

    row = parser("checking").parse(text.encode()).rows[0]

    assert (row.transaction_type, row.merchant_text) == (kind, merchant)


def test_chase_checking_autopay_to_chase_is_a_card_payment():
    kind, merchant = classify_checking("Chase Autopay PPD ID: 4760", Decimal(-100))

    assert (kind, merchant) == ("card_payment", "Chase")


@pytest.mark.parametrize(
    ("description", "merchant"),
    [
        ("Discover E-Payment 1234", "Discover"),
        ("Applecard Gsbank Payment", "Applecard Gsbank Payment"),
        ("Gsbank Payment", "Gsbank Payment"),
        ("Amex Epayment ACH Pmt", "Amex"),
        ("American Express ACH Pmt", "American Express ACH Pmt"),
        ("Citi Autopay Payment", "Citi Autopay Payment"),
        ("Citi Card Online Payment", "Citi"),
        ("Capital One Crcardpmt", "Capital One"),
        ("Barclaycard US Creditcard", "Barclaycard US Creditcard"),
        ("Synchrony Bank Payment", "Synchrony Bank Payment"),
        ("Bk Of Amer Visa Online Pmt", "Bk Of Amer Visa Online Pmt"),
        ("Bk Of Amer MC Online Pmt", "Bk Of Amer MC Online Pmt"),
        ("Bk Of Amer Credit Card Bill", "Bk Of Amer Credit Card Bill"),
    ],
)
def test_chase_checking_debits_to_another_issuers_card_are_card_payments(
    description: str, merchant: str
):
    found = classify_checking(description, Decimal(-100))

    assert found == ("card_payment", merchant)


@pytest.mark.parametrize(
    ("description", "amount"),
    [
        ("Synchrony Bank Transfer", "-5.00"),
        ("Bk Of Amer Mortgage", "-5.00"),
        ("Applecard Gsbank Rebate", "5.00"),
    ],
)
def test_chase_checking_other_rows_are_not_card_payments(description: str, amount: str):
    kind, _ = classify_checking(description, Decimal(amount))

    assert kind != "card_payment"


@pytest.mark.parametrize(
    ("description", "kind"),
    [
        ("Robinhood Debits PPD ID: 1234", "transfer"),
        ("Chase Quickpay Electronic Transfer 1234 To Person A", "transfer"),
        ("02/03 Online Realtime Payment To Some Broker", "transfer"),
        ("Remitly Inc Remittance 1234", "transfer"),
        ("Some Bank Ck Webxfr Etransfer", "transfer"),
        ("10/26 Withdrawal", "transfer"),
        ("Wells Fargo Card Ccpymt PPD ID: 1234", "card_payment"),
        ("Card Purchase 10/02 WITHDRAWAL SYMPTOMS CAFE", "purchase"),
    ],
)
def test_chase_checking_money_moved_elsewhere_is_not_a_purchase(
    description: str, kind: str
):
    assert classify_checking(description, Decimal(-100))[0] == kind
