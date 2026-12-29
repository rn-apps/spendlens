"""The registry that turns application errors into problem responses."""

from __future__ import annotations

from rn_forge.web import (
    CONFLICT,
    NOT_FOUND,
    VALIDATION_ERROR,
    ProblemRegistry,
    default_registry,
)

from spendlens_api.analytics.savings import InvalidTransition, OpportunityNotFound
from spendlens_api.db.session import HouseholdUnavailable
from spendlens_api.ingest.pipeline import ImportRefused
from spendlens_api.ledger.corrections import (
    InvalidCorrection,
    NotInReview,
    UnknownRule,
    UnknownTag,
    UnknownTransaction,
)
from spendlens_api.ledger.reconcile import (
    ExceptionNotFound,
    ExceptionNotOpen,
    UnknownAccount,
)

__all__ = ["problem_registry"]


def problem_registry() -> ProblemRegistry:
    """Return the kit's rows plus this application's own."""
    return (
        default_registry()
        .register(HouseholdUnavailable, CONFLICT)
        .register(UnknownAccount, NOT_FOUND)
        .register(ImportRefused, VALIDATION_ERROR)
        .register(UnknownTransaction, NOT_FOUND)
        .register(UnknownRule, NOT_FOUND)
        .register(UnknownTag, NOT_FOUND)
        .register(ExceptionNotFound, NOT_FOUND)
        .register(NotInReview, CONFLICT)
        .register(ExceptionNotOpen, CONFLICT)
        .register(InvalidCorrection, VALIDATION_ERROR)
        .register(OpportunityNotFound, NOT_FOUND)
        .register(InvalidTransition, CONFLICT)
    )
