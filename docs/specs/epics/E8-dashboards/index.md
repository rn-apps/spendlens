# E8 — Dashboards

|  |  |
| -- | -- |
| **State** | Active |
| **Start Date** | 2026-12-28 |

<!-- BEGIN derived features -->

| Feature | State | Iteration | Stories |
| -- | -- | -- | -- |
| [F8.1 — Overview](F8.1-overview.md) | Closed | release-1 | 2 Closed |
| [F8.2 — Trends and categories](F8.2-trends-and-categories.md) | Closed | release-1 | 1 Closed |
| [F8.3 — Recurring and savings](F8.3-merchants-and-recurring.md) | Closed | release-1 | 2 Closed |
| [F8.4 — Reconciliation view](F8.4-reconciliation-view.md) | Closed | release-1 | 1 Closed |
| [F8.5 — Transaction explorer](F8.5-transaction-explorer.md) | Closed | release-1 | 2 Closed |
| [F8.6 — Budgets and targets](F8.6-budgets-and-targets.md) | New | — | — |
| [F8.7 — Import screen](F8.7-import-screen.md) | Closed | release-1 | 1 Closed |
| [F8.8 — Overview that explains the period](F8.8-overview-explains-the-period.md) | Active | release-1 | 1 Active · 3 New · 2 Closed |

<!-- END derived features -->

Phase 3 of the household plan: the Angular views over the ledger. Overview,
trends, categories, merchants, recurring charges and reconciliation, with global
filters, drill-down to transactions and CSV export. The phase is done when both
users can find, understand and correct transactions in the UI. Dashboard, export
and assistant return the same totals for one filter, because every figure comes
from `analytics`.

Builds on: [E4](../E4-analytics-and-reports/index.md), \[E6\](../E6-review-
workflow/index.md), [E7](../E7-frontend-foundation/index.md),
[ADR-0004](../../../adr/ADR-0004.md).

## Open questions

- Which view carries anomalies against a personal baseline and the savings
  opportunities. The plan lists them on the dashboard without naming a page.
