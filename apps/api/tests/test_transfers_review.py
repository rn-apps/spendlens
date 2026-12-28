"""Review items for what matching could not pair."""

from datetime import date

import pytest
import pytest_asyncio
from factories import make_statement
from sqlalchemy.ext.asyncio import AsyncSession
from test_transfers_run import Books

from spendlens_api.ledger.review import ReviewItem, TransferReview
from spendlens_api.ledger.transfers import transfer_review_items

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]


@pytest_asyncio.fixture
async def books(session: AsyncSession) -> Books:
    return await Books(session).setup()


async def review(books: Books) -> TransferReview:
    return await transfer_review_items(books.session, books.household.id)


def found(result: TransferReview) -> list[tuple[str, tuple[int, ...]]]:
    return [(item.kind, item.transaction_ids) for item in result.items]


async def cover(books: Books) -> None:
    """Give the checking account a January statement."""
    await make_statement(books.session, books.checking)


async def test_ambiguous_candidates_become_one_review_item_with_all_rows(
    books: Books,
):
    first, second = await books.debit(), await books.debit()
    credit = await books.payment()
    await books.run()

    result = await review(books)

    assert found(result) == [("ambiguous_transfer", (first.id, second.id, credit.id))]
    (item,) = result.items
    assert isinstance(item, ReviewItem)
    assert item.reason


async def test_card_payment_without_checking_debit_is_unmatched_review_item(
    books: Books,
):
    await cover(books)
    credit = await books.payment()
    await books.run()

    assert found(await review(books)) == [("unmatched_card_payment", (credit.id,))]


async def test_card_payment_within_checking_rows_is_unmatched_review_item(
    books: Books,
):
    await books.debit(-1, day=date(2026, 1, 1))
    await books.debit(-2, day=date(2026, 1, 31))
    credit = await books.payment()

    result = await review(books)

    assert found(result) == [("unmatched_card_payment", (credit.id,))]
    assert result.uncovered_payments == 0


async def test_card_payment_outside_checking_records_is_counted_not_listed(
    books: Books,
):
    await cover(books)
    await books.payment(day=date(2026, 2, 15))

    result = await review(books)

    assert (result.items, result.uncovered_payments) == ((), 1)


async def test_unpaired_checking_debit_keeps_type_other_and_is_not_a_review_item(
    books: Books,
):
    debit = await books.debit()
    await books.run()

    assert (await review(books)).items == ()
    await books.session.refresh(debit)
    assert debit.transaction_type == "other"


async def test_review_items_are_empty_once_everything_is_paired(books: Books):
    await cover(books)
    await books.debit()
    await books.payment()
    await books.run()

    result = await review(books)

    assert (result.items, result.uncovered_payments) == ((), 0)


async def test_review_items_are_household_scoped(books: Books, session: AsyncSession):
    other = await Books(session).setup()
    await cover(other)
    await other.payment()
    await books.debit()

    assert (await review(books)).items == ()
    assert len((await review(other)).items) == 1
