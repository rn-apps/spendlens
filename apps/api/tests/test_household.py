"""`spendlens household` and `spendlens account`."""

import asyncio
from datetime import date

import pytest
from rn_forge.sqlalchemy.testing import PostgresSchema
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from spendlens_api.cli import main
from spendlens_api.db.models import Account, Base, Category, Household, Person
from spendlens_api.ledger.taxonomy import read_taxonomy

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]

_INIT = ("household", "init", "--name", "Example", "--member", "Ada")


async def _run(*args: str) -> int:
    return await asyncio.to_thread(main, list(args))


def _account(**overrides: str) -> list[str]:
    options = {
        "institution": "chase",
        "type": "credit_card",
        "last4": "1234",
        "name": "Sapphire",
        "owner": "Ada",
    } | overrides
    args = ["account", "add"]
    for name, value in options.items():
        args += [f"--{name.replace('_', '-')}", value]
    return args


async def _count(session: AsyncSession, model: type[Base]) -> int | None:
    return await session.scalar(select(func.count()).select_from(model))


async def test_household_init_creates_household_people_and_taxonomy(
    cli_database: PostgresSchema, session: AsyncSession
) -> None:
    assert await _run(*_INIT, "--member", "Grace") == 0

    household = (await session.scalars(select(Household))).one()
    assert (household.name, household.home_currency) == ("Example", "USD")
    people = await session.scalars(select(Person).order_by(Person.id))
    assert [(p.display_name, p.kind) for p in people] == [
        ("Ada", "member"),
        ("Grace", "member"),
    ]
    assert await _count(session, Category) == len(read_taxonomy())


async def test_household_init_takes_a_currency(
    cli_database: PostgresSchema, session: AsyncSession
) -> None:
    assert await _run(*_INIT, "--currency", "JPY") == 0

    assert (await session.scalars(select(Household))).one().home_currency == "JPY"


async def test_household_init_twice_fails_and_changes_nothing(
    cli_database: PostgresSchema,
    session: AsyncSession,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert await _run(*_INIT) == 0

    assert await _run("household", "init", "--name", "B", "--member", "Bo") != 0

    assert "household exists" in capsys.readouterr().err
    assert await _count(session, Household) == 1
    assert await _count(session, Person) == 1


@pytest.mark.parametrize(
    ("extra", "option"),
    [(("--member", "Ada"), "--member"), (("--currency", "XXQ"), "--currency")],
)
async def test_household_init_rejects_bad_option(
    cli_database: PostgresSchema,
    session: AsyncSession,
    capsys: pytest.CaptureFixture[str],
    extra: tuple[str, str],
    option: str,
) -> None:
    assert await _run(*_INIT, *extra) != 0

    assert option in capsys.readouterr().err
    assert await _count(session, Household) == 0


async def test_account_add_creates_account(
    cli_database: PostgresSchema, session: AsyncSession
) -> None:
    assert await _run(*_INIT) == 0

    assert await _run(*_account()) == 0

    account = (await session.scalars(select(Account))).one()
    owner = (await session.scalars(select(Person))).one()
    assert (
        account.institution,
        account.adapter_name,
        account.account_type,
        account.last4,
        account.display_name,
        account.owner_person_id,
        account.currency,
        account.annual_fee_minor,
        account.opened_on,
        account.closed_on,
    ) == (
        "chase",
        "chase",
        "credit_card",
        "1234",
        "Sapphire",
        owner.id,
        "USD",
        0,
        None,
        None,
    )


async def test_account_add_takes_optional_details(
    cli_database: PostgresSchema, session: AsyncSession
) -> None:
    assert await _run(*_INIT) == 0

    args = _account(
        opened="2020-01-31",
        closed="2026-02-01",
        annual_fee="95.50",
        currency="EUR",
    )
    assert await _run(*args) == 0

    account = (await session.scalars(select(Account))).one()
    assert (
        account.opened_on,
        account.closed_on,
        account.annual_fee_minor,
        account.currency,
    ) == (date(2020, 1, 31), date(2026, 2, 1), 9550, "EUR")


async def test_account_list_prints_each_account(
    cli_database: PostgresSchema,
    session: AsyncSession,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert await _run(*_INIT) == 0
    assert await _run(*_account()) == 0
    account_id = (await session.scalars(select(Account.id))).one()
    capsys.readouterr()

    assert await _run("account", "list") == 0

    out = capsys.readouterr().out
    for value in (str(account_id), "Sapphire", "credit_card", "1234", "Ada"):
        assert value in out


@pytest.mark.parametrize(
    ("overrides", "option"),
    [
        ({"last4": "123"}, "--last4"),
        ({"last4": "12a4"}, "--last4"),
        ({"owner": "Nobody"}, "--owner"),
        ({"type": "loan"}, "--type"),
        ({"currency": "XXQ"}, "--currency"),
        ({"opened": "31/01/2020"}, "--opened"),
        ({"closed": "soon"}, "--closed"),
        ({"annual_fee": "ten"}, "--annual-fee"),
        ({"annual_fee": "1.005"}, "--annual-fee"),
    ],
)
async def test_account_add_rejects_bad_option(
    cli_database: PostgresSchema,
    session: AsyncSession,
    capsys: pytest.CaptureFixture[str],
    overrides: dict[str, str],
    option: str,
) -> None:
    assert await _run(*_INIT) == 0

    assert await _run(*_account(**overrides)) != 0

    assert option in capsys.readouterr().err
    assert await _count(session, Account) == 0


async def test_account_add_rejects_repeated_name(
    cli_database: PostgresSchema,
    session: AsyncSession,
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert await _run(*_INIT) == 0
    assert await _run(*_account()) == 0

    assert await _run(*_account(last4="9999")) != 0

    assert "--name" in capsys.readouterr().err
    assert await _count(session, Account) == 1


@pytest.mark.parametrize("args", [_account(), ["account", "list"]])
async def test_account_commands_without_household_say_to_init(
    cli_database: PostgresSchema,
    capsys: pytest.CaptureFixture[str],
    args: list[str],
) -> None:
    assert await _run(*args) == 1

    assert "run spendlens household init first" in capsys.readouterr().err
