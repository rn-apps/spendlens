import json
from pathlib import Path

FIXTURES = Path(__file__).parent / "fixtures"
ISSUERS_PAGE = Path(__file__).parents[3] / "docs" / "reference" / "issuers.md"


def recorded_issuers() -> list[str]:
    rows = [
        line.strip("|").split("|")
        for line in ISSUERS_PAGE.read_text().splitlines()
        if line.startswith("|")
    ]
    return sorted({row[0].strip().lower().replace(" ", "-") for row in rows[2:]})


def test_fixtures_exist_for_every_issuer():
    for issuer in {*recorded_issuers(), "chase"}:
        directory = FIXTURES / issuer

        assert [*directory.glob("*.csv"), *directory.glob("*.ofx")], issuer
        assert list(directory.glob("*.expected.json")), issuer


def test_fixtures_expected_json_has_required_keys():
    paths = list(FIXTURES.glob("*/*.expected.json"))
    assert paths
    for path in paths:
        expected = json.loads(path.read_text())
        stem = path.name.removesuffix(".expected.json")

        assert "summary" in expected, path.name
        for row_format, suffix in (("csv", "csv"), ("ofx", "ofx"), ("pdf", "pdf.txt")):
            if (path.parent / f"{stem}.{suffix}").exists():
                for key in ("row_count", "debit_sum_minor", "credit_sum_minor"):
                    assert isinstance(expected[row_format][key], int), path.name
