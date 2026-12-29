"""The analytics endpoints against the golden dataset and seeded findings."""

from calendar import monthrange
from datetime import date

import pytest
import pytest_asyncio
from factories import (
    make_account,
    make_category,
    make_household,
    make_merchant,
    make_transaction,
)
from golden import load_golden, read_golden

pytestmark = [pytest.mark.postgres, pytest.mark.asyncio]

EXPECTED = read_golden("expected")
PERIOD = {
    "from": read_golden("ledger")["period"]["from"],
    "to": read_golden("ledger")["period"]["to"],
}


@pytest_asyncio.fixture
async def golden(session):
    (household,) = await load_golden(session, only=1)
    await session.commit()
    return household


def _totals(metrics) -> dict[str, int]:
    return {
        "gross": metrics["grossSpendMinor"],
        "refunds": metrics["refundsMinor"],
        "net": metrics["netSpendMinor"],
        "income": metrics["incomeMinor"],
        "non_spend": metrics["nonSpendActivityMinor"],
        "financing_cost": metrics["financingCostMinor"],
    }


async def _breakdown(api, dimension, measure, **params) -> dict[str, int]:
    response = await api.get(
        "/v1/analytics/breakdown",
        params=PERIOD | params | {"dimension": dimension, "measure": measure},
    )
    assert response.status_code == 200
    return {row["label"]: row["amountMinor"] for row in response.json()["items"]}


async def test_summary_has_every_metric_and_the_previous_period(api, golden):
    body = (await api.get("/v1/analytics/summary", params=PERIOD)).json()

    assert body["currency"] == "USD"
    assert _totals(body["current"]) == EXPECTED["period_totals"]
    assert body["current"]["reviewCount"] == 0
    assert body["current"]["otherCount"] == 1
    assert body["current"]["otherOutflowMinor"] == 120000

    february = (
        await api.get(
            "/v1/analytics/summary",
            params={"from": "2026-02-01", "to": "2026-02-28"},
        )
    ).json()
    monthly = EXPECTED["monthly_gross_posting"]
    assert february["current"]["grossSpendMinor"] == monthly["2026-02"]
    assert february["previous"]["grossSpendMinor"] == monthly["2026-01"]
    assert february["previousPeriod"] == {"from": "2026-01-01", "to": "2026-01-31"}
    january = (
        await api.get(
            "/v1/analytics/summary",
            params={"from": "2026-01-01", "to": "2026-01-31"},
        )
    ).json()
    assert february["previous"] == january["current"]


async def test_the_previous_period_follows_the_calendar(api, golden):
    body = (
        await api.get(
            "/v1/analytics/summary",
            params={"from": "2026-02-01", "to": "2026-02-06"},
        )
    ).json()

    assert body["previousPeriod"] == {"from": "2026-01-01", "to": "2026-01-06"}
    assert body["previous"]["grossSpendMinor"] == 10000


@pytest.mark.parametrize("params", [{}, {"from": "2026-01-01"}, {"to": "2026-02-28"}])
async def test_summary_of_an_open_range_has_no_previous_period(api, golden, params):
    body = (await api.get("/v1/analytics/summary", params=params)).json()

    assert body["previous"] is None
    assert body["previousPeriod"] is None


async def test_breakdowns_match_the_golden_dataset(api, golden):
    gross = EXPECTED["gross_by_category"]
    assert await _breakdown(api, "category", "gross") == gross
    assert await _breakdown(api, "category", "net") == EXPECTED["net_by_category"]
    assert await _breakdown(api, "person", "gross") == EXPECTED["gross_by_person"]
    assert await _breakdown(api, "person", "net") == EXPECTED["net_by_person"]
    assert await _breakdown(api, "month", "gross") == EXPECTED["monthly_gross_posting"]
    assert (
        await _breakdown(api, "month", "gross", dateBasis="transaction")
        == EXPECTED["monthly_gross_transaction"]
    )
    accounts = await _breakdown(api, "account", "gross")
    assert {name: accounts.get(name, 0) for name in golden.accounts} == EXPECTED[
        "gross_by_account"
    ]


async def test_every_filter_parameter_narrows_the_totals(api, golden):
    january = {"from": "2026-01-01", "to": "2026-01-31"}
    card_one = {"accountId": golden.accounts["card 1"]}

    body = (await api.get("/v1/analytics/summary", params=january | card_one)).json()

    wanted = EXPECTED["filtered_card_one_january"]
    assert body["current"]["grossSpendMinor"] == wanted
    people = (await api.get("/v1/people")).json()["items"]
    a = next(person["id"] for person in people if person["name"] == "A")
    by_person = await _breakdown(api, "person", "gross", personId=a)
    assert by_person == {"A": EXPECTED["gross_by_person"]["A"]}
    categories = await api.get(
        "/v1/analytics/breakdown",
        params=PERIOD | {"dimension": "category", "measure": "gross"},
    )
    ids = {row["label"]: row["key"] for row in categories.json()["items"]}
    both = await _breakdown(
        api, "category", "gross", categoryId=[ids["groceries"], ids["dining"]]
    )
    assert set(both) == {"groceries", "dining"}
    merchants = await api.get(
        "/v1/analytics/breakdown",
        params=PERIOD | {"dimension": "merchant", "measure": "gross"},
    )
    mart = next(
        row["key"] for row in merchants.json()["items"] if row["label"] == "Mart"
    )
    assert list(await _breakdown(api, "merchant", "gross", merchantId=mart)) == ["Mart"]


@pytest.mark.parametrize("dimension", ["category", "person", "account"])
async def test_trend_adds_up_to_the_monthly_totals(api, golden, dimension):
    response = await api.get(
        "/v1/analytics/trend",
        params=PERIOD | {"dimension": dimension, "measure": "gross"},
    )

    body = response.json()
    assert body["currency"] == "USD"
    months: dict[str, int] = {}
    for row in body["items"]:
        month = row["month"][:7]
        months[month] = months.get(month, 0) + row["amountMinor"]
    assert months == EXPECTED["monthly_gross_posting"]


FEBRUARY = {"from": "2026-02-01", "to": "2026-02-28"}


async def _changes(api, **params):
    response = await api.get(
        "/v1/analytics/changes",
        params={"dimension": "category", "measure": "net"} | params,
    )
    assert response.status_code == 200
    return response.json()


def _amounts(rows) -> list[tuple[str, int, int | None, int | None]]:
    return [
        (
            row["label"],
            row["amountMinor"],
            row["previousMinor"],
            row["differenceMinor"],
        )
        for row in rows
    ]


async def _categories_in(session, months: dict[str, tuple[int, int]]) -> None:
    """Seed each category with a January and a February spend."""
    household = await make_household(session)
    account = await make_account(session, household)
    for name, spent in months.items():
        category = await make_category(session, household.id, name=name)
        for month, amount in enumerate(spent, start=1):
            if amount:
                await make_transaction(
                    session,
                    account,
                    txn_date=date(2026, month, 10),
                    amount_minor=-amount,
                    category_id=category.id,
                )
    await session.commit()


async def test_changes_compare_each_category_with_the_previous_period(api, golden):
    body = await _changes(api, **FEBRUARY)

    assert body["currency"] == "USD"
    assert body["previousPeriod"] == {"from": "2026-01-01", "to": "2026-01-31"}
    assert _amounts(body["items"]) == [
        ("utilities", 3500, 0, 3500),
        ("groceries", 2500, 10000, -7500),
        ("Uncategorized", 1600, 2000, -400),
        ("dining", 0, 8500, -8500),
    ]
    assert body["movers"] == []
    assert body["restDifferenceMinor"] is None


async def test_movers_and_the_rest_add_up_to_the_change_in_net_spend(api, golden):
    body = await _changes(api, movers=2, **FEBRUARY)

    assert [row["label"] for row in body["movers"]] == ["dining", "groceries"]
    assert body["restDifferenceMinor"] == 3100
    summary = (await api.get("/v1/analytics/summary", params=FEBRUARY)).json()
    change = summary["current"]["netSpendMinor"] - summary["previous"]["netSpendMinor"]
    for dimension in ("category", "top_category", "merchant", "person", "account"):
        body = await _changes(api, dimension=dimension, movers=2, **FEBRUARY)
        moved = sum(row["differenceMinor"] for row in body["movers"])
        assert moved + body["restDifferenceMinor"] == change, dimension
        assert sum(row["differenceMinor"] for row in body["items"]) == change


@pytest.mark.parametrize("params", [{"from": "2026-01-01"}, {"to": "2026-02-28"}, {}])
async def test_changes_of_an_open_range_have_no_previous_amounts(api, golden, params):
    body = await _changes(api, movers=3, **params)

    assert body["previousPeriod"] is None
    assert body["items"]
    for row in body["items"]:
        assert (row["previousMinor"], row["differenceMinor"]) == (None, None)
    assert body["movers"] == []
    assert body["restDifferenceMinor"] is None


async def test_movers_leave_out_keys_that_did_not_change(api, session):
    await _categories_in(session, {"same": (500, 500), "changed": (100, 300)})

    body = await _changes(api, movers=3, **FEBRUARY)

    assert [row["label"] for row in body["movers"]] == ["changed"]
    assert body["restDifferenceMinor"] == 0


async def test_movers_that_tie_are_ordered_by_amount_then_label(api, session):
    await _categories_in(
        session,
        {"beta": (2000, 1000), "alpha": (0, 1000), "gamma": (2000, 3000)},
    )

    body = await _changes(api, movers=3, **FEBRUARY)

    assert _amounts(body["movers"]) == [
        ("gamma", 3000, 2000, 1000),
        ("alpha", 1000, 0, 1000),
        ("beta", 1000, 2000, -1000),
    ]


@pytest.mark.parametrize("movers", [0, 51])
async def test_the_number_of_movers_is_bounded(api, golden, movers):
    response = await api.get(
        "/v1/analytics/changes",
        params=FEBRUARY | {"dimension": "category", "measure": "net", "movers": movers},
    )

    assert response.status_code == 422


async def test_fees_returns_totals_with_transaction_ids(api, golden):
    body = (await api.get("/v1/analytics/fees", params=PERIOD)).json()

    assert (body["interestMinor"], body["feeMinor"], body["currency"]) == (
        800,
        800,
        "USD",
    )
    assert len(body["transactionIds"]) == 3
    assert sum(row["amountMinor"] for row in body["byAccount"]) == 1600
    assert sum(row["amountMinor"] for row in body["byMonth"]) == 1600
    assert all(row["transactionIds"] for row in body["byMonth"])


async def test_recurring_and_spikes_return_findings_with_ids(api, session):
    household = await make_household(session)
    account = await make_account(session, household)
    merchant = await make_merchant(session, household.id, canonical_name="STREAM")
    category = await make_category(session, household.id)
    charges = [
        (
            await make_transaction(
                session,
                account,
                txn_date=date(2026, month, 5),
                amount_minor=-1000,
                merchant_id=merchant.id,
                category_id=category.id,
            )
        ).id
        for month in range(1, 7)
    ]
    big = await make_transaction(
        session,
        account,
        txn_date=date(2026, 7, 9),
        amount_minor=-20000,
        category_id=category.id,
    )
    await session.commit()

    recurring = (await api.get("/v1/analytics/recurring")).json()
    spikes = (await api.get("/v1/analytics/spikes")).json()

    (series,) = recurring["items"]
    assert recurring["currency"] == "USD"
    assert (series["merchantName"], series["cadence"]) == ("STREAM", "monthly")
    assert series["transactionIds"] == charges
    assert (series["typicalAmountMinor"], series["annualCostMinor"]) == (1000, 12000)
    assert (series["lastBilled"], series["stepUp"]) == ("2026-06-05", None)
    (spike,) = spikes["items"]
    assert spikes["currency"] == "USD"
    assert (spike["categoryId"], spike["month"]) == (category.id, "2026-07-01")
    assert (spike["currentMinor"], spike["baselineMinor"]) == (20000, 1000)
    assert spike["transactionIds"] == [big.id]


async def _get(api, path, **params):
    response = await api.get(f"/v1/analytics/{path}", params=params)
    assert response.status_code == 200
    return response.json()


def _points(series) -> list[tuple[str, int]]:
    return [(point["date"], point["amountMinor"]) for point in series]


def _ends(series) -> tuple[str, str]:
    return series[0]["date"], series[-1]["date"]


async def test_pace_adds_up_day_by_day(api, golden):
    body = await _get(api, "pace", **{"from": "2026-02-01", "to": "2026-02-06"})

    assert body["currency"] == "USD"
    assert _points(body["current"]) == [
        (f"2026-02-0{day}", amount)
        for day, amount in enumerate([4000, 4000, 2500, 2500, 2500, 2500], start=1)
    ]
    assert len(body["previous"]) == 31
    assert body["previous"][0]["date"] == "2026-01-01"
    assert _points(body["previous"])[-1] == ("2026-01-31", 20500)


async def test_the_last_point_of_the_pace_is_net_spend(api, golden):
    for params in (PERIOD, FEBRUARY):
        body = await _get(api, "pace", **params)
        summary = await _get(api, "summary", **params)
        assert body["current"][-1]["amountMinor"] == summary["current"]["netSpendMinor"]
        if params == PERIOD:
            assert (
                body["previous"][-1]["amountMinor"]
                == summary["previous"]["netSpendMinor"]
            )
            assert (len(body["current"]), len(body["previous"])) == (59, 61)


async def test_pace_of_a_range_inside_a_month_has_equal_series(api, golden):
    body = await _get(api, "pace", **{"from": "2026-02-10", "to": "2026-02-19"})

    assert (len(body["current"]), len(body["previous"])) == (10, 10)
    assert _ends(body["previous"]) == ("2026-01-31", "2026-02-09")


@pytest.mark.parametrize(
    ("params", "ends"),
    [
        ({}, ("2026-01-05", "2026-02-20")),
        ({"from": "2026-01-01"}, ("2026-01-01", "2026-02-20")),
        ({"to": "2026-02-28"}, ("2026-01-05", "2026-02-28")),
    ],
)
async def test_pace_of_an_open_range_runs_between_the_rows(api, golden, params, ends):
    body = await _get(api, "pace", **params)

    assert _ends(body["current"]) == ends
    assert body["previous"] is None

    card = await _get(api, "pace", accountId=golden.accounts["card 1"])
    assert card["current"][-1]["date"] == "2026-02-12"


async def test_pace_and_monthly_leave_out_rows_in_review(api, session):
    household = await make_household(session)
    account = await make_account(session, household)
    for day, amount, kind, status in (
        (1, -100, "purchase", "review"),
        (5, -1000, "purchase", "posted"),
        (8, 5000, "income", "posted"),
        (10, 7000, "income", "review"),
        (20, -900, "purchase", "review"),
    ):
        await make_transaction(
            session,
            account,
            txn_date=date(2026, 1, day),
            amount_minor=amount,
            transaction_type=kind,
            status=status,
        )
    await session.commit()

    pace = await _get(api, "pace")
    monthly = await _get(api, "monthly", to="2026-01-31")

    assert _points(pace["current"]) == [("2026-01-05", 1000)]
    assert monthly["items"][-1] == {
        "month": "2026-01-01",
        "netSpendMinor": 1000,
        "incomeMinor": 5000,
    }


async def test_pace_without_rows(api, session):
    household = await make_household(session)
    account = await make_account(session, household)
    await session.commit()

    opened = await _get(api, "pace", accountId=account.id)
    closed = await _get(
        api, "pace", accountId=account.id, **{"from": "2026-02-01", "to": "2026-02-03"}
    )

    assert (opened["current"], opened["previous"]) == ([], None)
    assert [point["amountMinor"] for point in closed["current"]] == [0, 0, 0]
    assert {point["amountMinor"] for point in closed["previous"]} == {0}


async def _assert_months_match_summary(api, items, **params):
    for row in items:
        first = date.fromisoformat(row["month"])
        last = first.replace(day=monthrange(first.year, first.month)[1])
        summary = await _get(
            api,
            "summary",
            **params,
            **{"from": first.isoformat(), "to": last.isoformat()},
        )
        assert (row["netSpendMinor"], row["incomeMinor"]) == (
            summary["current"]["netSpendMinor"],
            summary["current"]["incomeMinor"],
        ), row["month"]


async def test_monthly_has_twelve_whole_months(api, golden):
    body = await _get(api, "monthly", **{"from": "2026-02-10", "to": "2026-02-15"})

    assert body["currency"] == "USD"
    months = [row["month"] for row in body["items"]]
    assert months == [f"2025-{month:02}-01" for month in range(3, 13)] + [
        "2026-01-01",
        "2026-02-01",
    ]
    assert all(
        (row["netSpendMinor"], row["incomeMinor"]) == (0, 0)
        for row in body["items"][:10]
    )
    await _assert_months_match_summary(api, body["items"])


async def test_monthly_ends_with_the_current_month_when_the_range_is_open(api, golden):
    body = await _get(api, "monthly")

    assert body["items"][-1]["month"] == date.today().replace(day=1).isoformat()
    assert len(body["items"]) == 12


async def test_monthly_follows_the_date_basis_and_the_filter(api, golden):
    params = {"dateBasis": "transaction", "accountId": golden.accounts["card 1"]}

    body = await _get(api, "monthly", to="2026-02-28", **params)

    assert any(row["netSpendMinor"] for row in body["items"])
    await _assert_months_match_summary(api, body["items"], **params)


@pytest.mark.parametrize(
    "path",
    [
        "summary",
        "breakdown",
        "trend",
        "recurring",
        "spikes",
        "fees",
        "changes",
        "pace",
        "monthly",
    ],
)
async def test_every_endpoint_takes_the_same_filter(api, golden, path):
    operation = (await api.get("/openapi.json")).json()["paths"][
        f"/v1/analytics/{path}"
    ]["get"]

    names = {parameter["name"] for parameter in operation["parameters"]}

    assert names >= {
        "from",
        "to",
        "dateBasis",
        "accountId",
        "personId",
        "categoryId",
        "merchantId",
        "tagId",
    }
