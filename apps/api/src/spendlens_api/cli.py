"""The ``spendlens`` command-line entry point."""

import asyncio
from collections.abc import Sequence
from datetime import date
from decimal import Decimal, InvalidOperation
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Annotated, get_args

from rn_forge.cli import Argument, CliApp, CliGroup, Option, UsageError
from rn_forge.commons.exceptions import AppException
from rn_forge.commons.runtime.console import console
from rn_forge.sqlalchemy.migrate import run_migrations
from sqlalchemy.ext.asyncio import async_sessionmaker

from spendlens_api.analytics.filters import DateBasis, MetricFilter
from spendlens_api.analytics.savings import detect_savings
from spendlens_api.config import load_settings
from spendlens_api.db.session import current_household, session_scope
from spendlens_api.ingest.pipeline import ImportResult, import_file
from spendlens_api.ingest.storage import (
    FileStore,
    StorageError,
    delete_source_file,
    init_key,
)
from spendlens_api.ledger.classify import (
    classify_household,
    merchant_names,
    unclassified_review_items,
)
from spendlens_api.ledger.household import (
    AccountSummary,
    add_account,
    init_household,
    list_accounts,
)
from spendlens_api.ledger.merchants import assign_merchants
from spendlens_api.ledger.pipeline import process_household
from spendlens_api.ledger.reconcile import (
    open_exceptions,
    reconcile_account,
    reconcile_household,
    unassigned_count,
)
from spendlens_api.ledger.taxonomy import load_taxonomy
from spendlens_api.ledger.transfers import (
    row_details,
    run_matching,
    transfer_review_items,
)
from spendlens_api.money import format_minor
from spendlens_api.reports.household import build_household_report
from spendlens_api.reports.render import to_html, to_markdown
from spendlens_api.reports.savings import build_savings_report

app = CliApp(
    "spendlens",
    "SpendLens command-line tools.",
    version=package_version("spendlens-api"),
)
db = CliGroup(help="Manage the ledger database.")
app.add_typer(db, name="db")
household = CliGroup(help="Set up the household.")
app.add_typer(household, name="household")
account = CliGroup(help="Manage accounts.")
app.add_typer(account, name="account")
taxonomy = CliGroup(help="Manage the category taxonomy.")
app.add_typer(taxonomy, name="taxonomy")
key = CliGroup(help="Manage the file encryption key.")
app.add_typer(key, name="key")
file = CliGroup(help="Manage stored source files.")
app.add_typer(file, name="file")


@db.command("upgrade")
def db_upgrade() -> None:
    """Upgrade the database to the latest schema."""
    run_migrations("spendlens_api:migrations", load_settings().database_url)


def _parse_date(option: str, text: str | None) -> date | None:
    if text is None:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise UsageError(f"{option}: {text!r} is not a YYYY-MM-DD date") from None


def _parse_amount(option: str, text: str | None) -> Decimal | None:
    if text is None:
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        raise UsageError(f"{option}: {text!r} is not a number") from None


@household.command("init")
def household_init(
    name: Annotated[str, Option("--name", help="The household's name.")],
    member: Annotated[list[str], Option("--member", help="A member; repeatable.")],
    currency: Annotated[str, Option("--currency", help="Home currency.")] = "USD",
) -> None:
    """Create the household and its members, then load the taxonomy."""

    async def run() -> None:
        async with session_scope(load_settings()) as session:
            await init_household(session, name=name, members=member, currency=currency)

    asyncio.run(run())


@account.command("add")
def account_add(
    institution: Annotated[str, Option("--institution", help="Issuer, e.g. chase.")],
    account_type: Annotated[
        str,
        Option("--type", help="credit_card, checking, savings or brokerage."),
    ],
    last4: Annotated[str, Option("--last4", help="Last four digits.")],
    name: Annotated[str, Option("--name", help="A unique name for the account.")],
    owner: Annotated[str, Option("--owner", help="The owning person's name.")],
    opened: Annotated[
        str | None, Option("--opened", help="Date opened, YYYY-MM-DD.")
    ] = None,
    closed: Annotated[
        str | None, Option("--closed", help="Date closed, YYYY-MM-DD.")
    ] = None,
    annual_fee: Annotated[
        str | None, Option("--annual-fee", help="Annual fee, e.g. 95.00.")
    ] = None,
    currency: Annotated[
        str | None, Option("--currency", help="Defaults to the home currency.")
    ] = None,
) -> None:
    """Add an account."""
    opened_on = _parse_date("--opened", opened)
    closed_on = _parse_date("--closed", closed)
    fee = _parse_amount("--annual-fee", annual_fee)

    async def run() -> None:
        async with session_scope(load_settings()) as session:
            await add_account(
                session,
                institution=institution,
                account_type=account_type,
                last4=last4,
                name=name,
                owner=owner,
                currency=currency,
                opened=opened_on,
                closed=closed_on,
                annual_fee=fee,
            )

    asyncio.run(run())


@account.command("list")
def account_list() -> None:
    """List the accounts."""

    async def run() -> Sequence[AccountSummary]:
        async with session_scope(load_settings()) as session:
            return await list_accounts(session)

    console.table(
        "id",
        "name",
        "type",
        "last4",
        "owner",
        rows=[
            (row.id, row.name, row.account_type, row.last4, row.owner)
            for row in asyncio.run(run())
        ],
    )


@taxonomy.command("load")
def taxonomy_load() -> None:
    """Add the seeded categories the household lacks."""

    async def run() -> None:
        async with session_scope(load_settings()) as session:
            household_id = (await current_household(session)).id
            await load_taxonomy(session, household_id)

    asyncio.run(run())


@key.command("init")
def key_init() -> None:
    """Create the key that encrypts stored files."""
    try:
        init_key(load_settings().key_file)
    except FileExistsError:
        raise StorageError("key file exists") from None


@file.command("delete")
def file_delete(
    sha256: Annotated[str, Argument(help="The file's SHA-256.")],
    yes: Annotated[bool, Option("--yes", help="Confirm the delete.")] = False,
) -> None:
    """Delete a stored source file. Its ledger rows stay."""
    if not yes:
        raise UsageError("pass --yes to delete the file")

    async def run() -> None:
        settings = load_settings()
        store = FileStore(settings.storage_dir, settings.key_file)
        async with session_scope(settings) as session:
            household_id = (await current_household(session)).id
            await delete_source_file(session, store, household_id, sha256)

    asyncio.run(run())


_COUNTS = (
    "rows_read",
    "rows_new",
    "rows_matched",
    "rows_duplicate",
    "rows_skipped",
    "rows_review",
)


def _print_result(name: str, result: ImportResult, *, alone: bool) -> None:
    outcome = result.outcome.replace("_", " ")
    if alone:
        if result.outcome != "imported":
            console.print(outcome)
            return
        for count in _COUNTS:
            console.print("{}: {}", count, getattr(result, count))
        return
    if result.outcome == "imported":
        outcome += "".join(
            f", {getattr(result, count)} {count.removeprefix('rows_')}"
            for count in _COUNTS[1:]
        )
    console.print("{}: {}", console.escape(name), outcome)


@app.command("import")
def import_files(
    files: Annotated[list[Path], Argument(help="CSV or statement PDF files.")],
    account_id: Annotated[
        int, Option("--account", help="The account's id, from account list.")
    ],
    no_process: Annotated[
        bool, Option("--no-process", help="Only import; run process later.")
    ] = False,
) -> None:
    """Import files into an account, in the order given, then process."""

    async def run() -> bool:
        settings = load_settings()
        store = FileStore(settings.storage_dir, settings.key_file)
        failed = False
        async with session_scope(settings) as session:
            household_id = (await current_household(session)).id
            factory = async_sessionmaker(session.bind)
            for path in files:
                try:
                    result = await import_file(
                        factory,
                        store,
                        household_id,
                        account_id,
                        path.read_bytes(),
                        path.name,
                    )
                except Exception as exc:  # noqa: BLE001 - one bad file must not stop the rest
                    failed = True
                    # Other errors can quote SQL parameters, which hold rows.
                    if isinstance(exc, AppException):
                        reason = exc.message
                    elif isinstance(exc, OSError):
                        reason = exc.strerror or type(exc).__name__
                    else:
                        reason = f"unexpected error ({type(exc).__name__})"
                    console.error(
                        "{}: {}", console.escape(path.name), console.escape(reason)
                    )
                else:
                    _print_result(path.name, result, alone=len(files) == 1)
            if not no_process:
                async with factory() as processing, processing.begin():
                    await process_household(processing, household_id)
        return failed

    if asyncio.run(run()):
        raise SystemExit(1)


@app.command("process")
def process() -> None:
    """Reconcile, match, assign merchants and classify."""

    async def run() -> None:
        async with session_scope(load_settings()) as session:
            household_id = (await current_household(session)).id
            result = await process_household(session, household_id)

        console.print("linked: {}", result.linked_transfers)
        console.print("open exceptions: {}", result.open_exceptions)
        for source in ("manual", "rule", "merchant", "suggestion", "unclassified"):
            console.print("{}: {}", source, getattr(result.classified, source))

    asyncio.run(run())


@app.command("reconcile")
def reconcile(
    last4: Annotated[
        str | None,
        Option("--account", help="Only the account with these last four digits."),
    ] = None,
) -> None:
    """Check every statement against its rows and list the result."""

    async def run() -> None:
        async with session_scope(load_settings()) as session:
            household_id = (await current_household(session)).id
            accounts = {
                account.id: account.last4
                for account in await list_accounts(session)
                if last4 is None or account.last4 == last4
            }
            if last4 is None:
                states = await reconcile_household(session, household_id)
            elif accounts:
                states = [
                    state
                    for account_id in accounts
                    for state in await reconcile_account(
                        session, household_id, account_id
                    )
                ]
            else:
                raise UsageError(f"--account: no account ends in {last4!r}")
            # Read now: the commit expires the rows.
            exceptions = [
                (
                    row.statement_id,
                    row.term,
                    format_minor(row.expected_minor, row.currency),
                    format_minor(row.actual_minor, row.currency),
                    format_minor(row.actual_minor - row.expected_minor, row.currency),
                )
                for row in await open_exceptions(session, household_id)
            ]
            unassigned = await unassigned_count(session, household_id, list(accounts))

        periods = {
            state.statement_id: f"{state.period_start} to {state.period_end}"
            for state in states
        }
        console.table(
            "account",
            "period",
            "state",
            "open",
            rows=[
                (
                    accounts[state.account_id],
                    periods[state.statement_id],
                    state.state,
                    state.open_exceptions,
                )
                for state in states
            ],
        )
        owners = {state.statement_id: accounts[state.account_id] for state in states}
        for statement_id, term, expected, actual, difference in exceptions:
            if statement_id not in periods:
                continue
            console.print(
                "{} {} {}: expected {}, actual {}, difference {}",
                owners[statement_id],
                periods[statement_id],
                term,
                expected,
                actual,
                difference,
            )
        console.print("unassigned rows: {}", unassigned)

    asyncio.run(run())


@app.command("match")
def match() -> None:
    """Pair card payments and transfers, then list what needs review."""

    async def run() -> None:
        async with session_scope(load_settings()) as session:
            household_id = (await current_household(session)).id
            linked = await run_matching(session, household_id)
            review = await transfer_review_items(session, household_id)
            details = await row_details(
                session,
                household_id,
                [i for item in review.items for i in item.transaction_ids],
            )

        console.print("linked: {}", len(linked))
        kinds = [item.kind for item in review.items]
        console.print("ambiguous: {}", kinds.count("ambiguous_transfer"))
        console.print("unmatched: {}", kinds.count("unmatched_card_payment"))
        for item in review.items:
            rows = [details[i] for i in item.transaction_ids]
            console.print(
                "{}: {}",
                item.kind,
                "; ".join(
                    f"{row.ledger_date} "
                    f"{format_minor(row.amount_minor, row.currency)} {row.last4}"
                    for row in rows
                ),
            )
        if review.uncovered_payments:
            console.print(
                "card payments not listed, no checking records for their date: {}",
                review.uncovered_payments,
            )

    asyncio.run(run())


@app.command("classify")
def classify(
    since: Annotated[
        str | None, Option("--from", help="Posted on or after, YYYY-MM-DD.")
    ] = None,
    until: Annotated[
        str | None, Option("--to", help="Posted on or before, YYYY-MM-DD.")
    ] = None,
    dry_run: Annotated[
        bool, Option("--dry-run", help="Count the result and write nothing.")
    ] = False,
    unclassified: Annotated[
        bool, Option("--unclassified", help="List the rows with no category.")
    ] = False,
) -> None:
    """Assign merchants, categorize transactions and count the result."""
    date_from = _parse_date("--from", since)
    date_to = _parse_date("--to", until)

    async def run() -> None:
        async with session_scope(load_settings()) as session:
            household_id = (await current_household(session)).id
            # A dry run still needs merchants, so they are rolled back after.
            savepoint = await session.begin_nested()
            await assign_merchants(session, household_id)
            result = await classify_household(
                session, household_id, date_from, date_to, dry_run
            )
            items = (
                await unclassified_review_items(session, household_id)
                if unclassified
                else []
            )
            ids = [i for item in items for i in item.transaction_ids]
            details = await row_details(session, household_id, ids)
            names = await merchant_names(session, household_id, ids)
            if dry_run:
                await savepoint.rollback()

        for source in ("manual", "rule", "merchant", "suggestion", "unclassified"):
            console.print("{}: {}", source, getattr(result, source))
        for i in ids:
            row = details[i]
            console.print(
                "{} {} {} {}",
                row.ledger_date,
                format_minor(row.amount_minor, row.currency),
                console.escape(names[i]),
                row.last4,
            )

    asyncio.run(run())


@app.command("report")
def report(
    since: Annotated[str, Option("--from", help="First date, YYYY-MM-DD.")],
    until: Annotated[str, Option("--to", help="Last date, YYYY-MM-DD.")],
    out: Annotated[
        Path | None,
        Option("--out", help="Defaults to reports/ under the storage directory."),
    ] = None,
    date_basis: Annotated[
        str, Option("--date-basis", help="posting or transaction.")
    ] = "posting",
) -> None:
    """Write the household and savings reports of a period."""
    date_from = _parse_date("--from", since)
    date_to = _parse_date("--to", until)
    assert date_from is not None
    assert date_to is not None
    if date_from > date_to:
        raise UsageError(f"--from: {since} is after --to {until}")
    basis: DateBasis
    for basis in get_args(DateBasis):
        if basis == date_basis:
            break
    else:
        raise UsageError(f"--date-basis: {date_basis!r} is not posting or transaction")
    settings = load_settings()
    target = out or settings.storage_dir / "reports"
    generated_on = date.today()

    async def run() -> dict[str, str]:
        async with session_scope(settings) as session:
            household_id = (await current_household(session)).id
            period = MetricFilter(
                household_id=household_id,
                date_from=date_from,
                date_to=date_to,
                date_basis=basis,
            )
            # No targets are stored yet, so nothing is over one.
            await detect_savings(session, period, {})
            reports = {
                "household": await build_household_report(
                    session, period, generated_on
                ),
                "savings": await build_savings_report(session, period, generated_on),
            }
        return {
            f"{name}-{date_from}_{date_to}.{suffix}": render(built)
            for name, built in reports.items()
            for suffix, render in (("html", to_html), ("md", to_markdown))
        }

    files = asyncio.run(run())
    resolved = target.resolve()
    if any((each / ".git").exists() for each in (resolved, *resolved.parents)):
        console.warning(
            "{} is inside a git work tree; reports hold the ledger in plain text",
            console.escape(str(target)),
        )
    target.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (target / name).write_text(text, encoding="utf-8")
        console.print("wrote {}", console.escape(str(target / name)))


def main(argv: Sequence[str] | None = None) -> int:
    """Run the spendlens CLI and return its exit code."""
    return app.run(argv, prog_name="spendlens")
