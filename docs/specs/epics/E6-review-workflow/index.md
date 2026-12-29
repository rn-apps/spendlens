# E6 — Review workflow

|  |  |
| -- | -- |
| **State** | Active |
| **Start Date** | 2026-12-28 |

<!-- BEGIN derived features -->

| Feature | State | Iteration | Stories |
| -- | -- | -- | -- |
| [F6.1 — Auth and users](F6.1-auth-and-users.md) | New | — | — |
| [F6.2 — Import API](F6.2-import-api.md) | Closed | release-1 | 1 Closed |
| [F6.3 — Review queue](F6.3-review-queue.md) | Closed | release-1 | 2 Closed |
| [F6.4 — Corrections and rules](F6.4-corrections-and-rules.md) | Closed | release-1 | 2 Closed |
| [F6.5 — Split a transaction](F6.5-splits-notes-tags.md) | Active | release-1 | 1 Active · 1 New · 3 Closed |
| [F6.6 — Audit log](F6.6-audit-log.md) | New | — | — |
| [F6.7 — Re-processing](F6.7-reprocessing.md) | New | — | — |
| [F6.8 — Seed files and rebuild](F6.8-seed-files-and-rebuild.md) | New | release-1 | 5 New |
| [F6.9 — Correct a merchant match](F6.9-merchant-aliases.md) | New | release-1 | 2 New |
| [F6.10 — Transaction tags](F6.10-transaction-tags.md) | Closed | release-1 | 2 Closed |
| [F6.11 — Money for others](F6.11-money-for-others.md) | New | — | — |

<!-- END derived features -->

Phase 2 of the household plan, part two: the API and the corrections that make
the ledger trustworthy. Password login for two users, an upload endpoint over
the same pipeline as the CLI, a review queue, durable corrections and rules,
splits, notes, tags, attachments, an audit log and re-processing of stored
files. The phase is done when reimporting cannot double-count, and corrections
are durable, audited and survive re-processing. After Release 1, review findings
and data quality before starting this epic.

Builds on: [E2](../E2-ingestion/index.md), [E3](../E3-ledger/index.md),
[E5](../E5-deployment-and-operations/index.md),
[ADR-0009](../../../adr/ADR-0009.md), [ADR-0012](../../../adr/ADR-0012.md),
[ADR-0014](../../../adr/ADR-0014.md), [ADR-0017](../../../adr/ADR-0017.md).
