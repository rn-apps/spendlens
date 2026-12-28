"""The classifiable rows left without a category."""

import asyncio
from datetime import date

import pytest
import pytest_asyncio
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy.ext.asyncio import AsyncSession
from test_classify_run import Books

from spendlens_api.cli import main
from spendlens_api.ledger.classify import unclassified_review_items

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def books(session: AsyncSession) -> Books:
    return await Books(session).setup()


async def listed(books: Books) -> list[tuple[int, ...]]:
    items = await unclassified_review_items(books.session, books.household.id)
    return [item.transaction_ids for item in items]


async def test_unclassified_review_lists_classifiable_rows_without_category(
    books: Books,
):
    types = ("purchase", "refund", "fee", "interest", "cash_advance", "income")
    rows = [await books.row(transaction_type=kind) for kind in types]
    await books.row(category_id=books.groceries.id, category_source="manual")
    other = await Books(books.session).setup()
    await other.row()

    assert await listed(books) == [(row.id,) for row in rows]


async def test_unclassified_review_excludes_non_classifiable_types(books: Books):
    for kind in ("card_payment", "transfer", "adjustment", "other"):
        await books.row(transaction_type=kind)

    assert await listed(books) == []


async def test_unclassified_review_orders_by_absolute_amount_descending(
    books: Books,
):
    small = await books.row(amount_minor=-1)
    large = await books.row(amount_minor=-900)
    middle = await books.row(amount_minor=500, transaction_type="refund")

    assert await listed(books) == [(large.id,), (middle.id,), (small.id,)]


async def test_unclassified_review_item_kind_is_unclassified(books: Books):
    await books.row()

    (item,) = await unclassified_review_items(books.session, books.household.id)

    assert item.kind == "unclassified"


async def test_classify_command_unclassified_flag_prints_the_list(
    cli_database: PostgresSchema,
    books: Books,
    capsys: pytest.CaptureFixture[str],
):
    await books.row(
        merchant_id=None,
        merchant="MADE UP [STORE]",
        amount_minor=-123456,
        txn_date=None,
        posting_date=date(2026, 3, 4),
    )
    await books.session.commit()

    assert await asyncio.to_thread(main, ["classify", "--unclassified"]) == 0

    assert capsys.readouterr().out.splitlines()[-1] == (
        "2026-03-04 -1,234.56 MADE UP [STORE] 0000"
    )
