from fastapi.testclient import TestClient

from spendlens_api.app import app

client = TestClient(app, raise_server_exceptions=False, base_url="http://localhost")

OPERATIONS = {
    "acceptTransaction",
    "createImport",
    "createRule",
    "createTag",
    "deleteRule",
    "deleteTag",
    "discardTransaction",
    "exportTransactions",
    "getBreakdown",
    "getChanges",
    "getFees",
    "getMonthly",
    "getPace",
    "getReview",
    "getStatementCoverage",
    "getSummary",
    "getTransaction",
    "getTrend",
    "listAccounts",
    "listCategories",
    "listImports",
    "listMerchants",
    "listPeople",
    "listRecurring",
    "listRules",
    "listSavings",
    "listSpikes",
    "listStatements",
    "listTags",
    "listTransactions",
    "refreshSavings",
    "resolveException",
    "splitTransaction",
    "updateRule",
    "updateSaving",
    "updateTag",
    "updateTransaction",
}


def test_liveness_passes():
    assert client.get("/livez").json() == {"status": "pass"}


def test_the_application_starts():
    with TestClient(app, base_url="http://localhost") as started:
        assert started.get("/livez").status_code == 200


def test_the_api_has_short_operation_ids_and_no_starter_routes():
    paths = app.openapi()["paths"]

    found = {
        operation["operationId"]
        for path, item in paths.items()
        if path.startswith("/v1/")
        for operation in item.values()
    }

    assert found == OPERATIONS
    assert not any(path.startswith("/v1/items") for path in paths)
