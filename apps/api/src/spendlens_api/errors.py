"""The registry that turns application errors into problem responses."""

from __future__ import annotations

from rn_forge.web import (
    CONFLICT,
    NOT_FOUND,
    VALIDATION_ERROR,
    ProblemRegistry,
    default_registry,
)

from spendlens_api.db.session import HouseholdUnavailable
from spendlens_api.ingest.pipeline import ImportRefused
from spendlens_api.ledger.reconcile import UnknownAccount

__all__ = ["problem_registry"]


def problem_registry() -> ProblemRegistry:
    """Return the kit's rows plus this application's own."""
    return (
        default_registry()
        .register(HouseholdUnavailable, CONFLICT)
        .register(UnknownAccount, NOT_FOUND)
        .register(ImportRefused, VALIDATION_ERROR)
    )
