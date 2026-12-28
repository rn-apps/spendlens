"""Which transaction types and statuses each metric reads."""

from __future__ import annotations

__all__ = [
    "EXCLUDED_STATUSES",
    "INCOME_TYPES",
    "NON_SPEND_TYPES",
    "OUTFLOW_TYPES",
    "REFUND_TYPES",
]

OUTFLOW_TYPES = ("purchase", "fee", "interest", "cash_advance")
REFUND_TYPES = ("refund",)
NON_SPEND_TYPES = ("card_payment", "transfer")
INCOME_TYPES = ("income",)

# A row in review is a suspected duplicate, so no metric or finding reads it.
EXCLUDED_STATUSES = ("review",)
