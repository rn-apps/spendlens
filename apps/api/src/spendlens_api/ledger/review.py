"""The exceptions the ledger leaves for a person to look at.

They are values computed on demand from the ledger, never stored.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

__all__ = ["ReviewItem", "ReviewKind", "TransferReview"]

ReviewKind = Literal[
    "unclassified",
    "ambiguous_transfer",
    "unmatched_card_payment",
    "import_collision",
    "reconciliation_exception",
]


@dataclass(frozen=True)
class ReviewItem:
    """One thing to look at, with every transaction it involves."""

    kind: ReviewKind
    transaction_ids: tuple[int, ...]
    reason: str

    @property
    def key(self) -> str:
        """A name the item keeps for as long as it involves the same rows."""
        return f"{self.kind}:{'-'.join(map(str, self.transaction_ids))}"


@dataclass(frozen=True)
class TransferReview:
    """What matching could not pair.

    `uncovered_payments` counts the card payments with no candidate that are not
    listed, because no checking account has records for their date.
    """

    items: tuple[ReviewItem, ...]
    uncovered_payments: int
