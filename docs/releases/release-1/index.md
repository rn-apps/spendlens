# Release 1 — Verified multi-account ingestion

|  |  |
| -- | -- |
| **Status** | planned |

The first milestone, M0: every account's statements ingested from the command
line into Postgres, reconciled, with transfers paired and a first spending and
savings report. It carries the foundation, ingestion, ledger and analytics
epics. It is core only: itemized purchases and shared bills come later, as
modules ([ADR-0016](../../adr/ADR-0016.md)). Review findings and data quality
before starting the review workflow.

## Entry criteria

- The scaffold builds and `task validate` passes.
- The household inputs listed in
  [F1.5](../../specs/epics/E1-foundation/F1.5-inputs-and-fixtures.md) are
  recorded, before any issuer adapter starts.

## Scope

<!-- BEGIN derived scope -->

| Feature | Epic | State |
| -- | -- | -- |
| [F1.1 — Dependencies, settings and the CLI entry point](../../specs/epics/E1-foundation/F1.1-dependencies-and-settings.md) | E1 | Closed |
| [F1.2 — Postgres for development and tests](../../specs/epics/E1-foundation/F1.2-postgres-and-harness.md) | E1 | New |
| [F1.3 — Schema v1 and migrations](../../specs/epics/E1-foundation/F1.3-schema-v1.md) | E1 | New |
| [F1.4 — Seeded taxonomy and money semantics](../../specs/epics/E1-foundation/F1.4-taxonomy-and-semantics.md) | E1 | New |
| [F1.5 — Household inputs and redacted fixtures](../../specs/epics/E1-foundation/F1.5-inputs-and-fixtures.md) | E1 | New |
| [F1.6 — Adopt pykit Release 12](../../specs/epics/E1-foundation/F1.6-pykit-release-12.md) | E1 | Closed |
| [F2.1 — Parser protocol, shared extraction and normalization](../../specs/epics/E2-ingestion/F2.1-adapter-protocol.md) | E2 | New |
| [F2.2 — Encrypted source-file store](../../specs/epics/E2-ingestion/F2.2-source-file-store.md) | E2 | New |
| [F2.3 — File and row deduplication](../../specs/epics/E2-ingestion/F2.3-deduplication.md) | E2 | New |
| [F2.4 — First issuer end to end](../../specs/epics/E2-ingestion/F2.4-first-issuer.md) | E2 | New |
| [F3.1 — Statement reconciliation](../../specs/epics/E3-ledger/F3.1-reconciliation.md) | E3 | New |
| [F3.2 — Card-payment and transfer matching](../../specs/epics/E3-ledger/F3.2-transfer-matching.md) | E3 | New |
| [F3.3 — Merchant normalization and aliases](../../specs/epics/E3-ledger/F3.3-merchants.md) | E3 | New |
| [F3.4 — Rules and classification](../../specs/epics/E3-ledger/F3.4-classification.md) | E3 | New |
| [F4.1 — Metric definitions](../../specs/epics/E4-analytics-and-reports/F4.1-metrics.md) | E4 | New |
| [F4.2 — Recurring charges, spikes and fees](../../specs/epics/E4-analytics-and-reports/F4.2-detectors.md) | E4 | New |
| [F4.3 — Savings opportunities](../../specs/epics/E4-analytics-and-reports/F4.3-savings-opportunities.md) | E4 | New |
| [F4.4 — Household and savings reports](../../specs/epics/E4-analytics-and-reports/F4.4-reports.md) | E4 | New |

<!-- END derived scope -->

## Decisions

- [ADR-0001](../../adr/ADR-0001.md): the database is the source of truth.
- [ADR-0002](../../adr/ADR-0002.md): one parser per issuer and format, CSV or
  PDF.
- [ADR-0003](../../adr/ADR-0003.md): money is integer minor units.
- [ADR-0004](../../adr/ADR-0004.md): transaction type decides what is spend.
- [ADR-0005](../../adr/ADR-0005.md): every statement is reconciled.
- [ADR-0006](../../adr/ADR-0006.md): imports deduplicate by file and by row.
- [ADR-0007](../../adr/ADR-0007.md): PostgreSQL 17, household-scoped queries.
- [ADR-0008](../../adr/ADR-0008.md): source files are stored encrypted.
- [ADR-0011](../../adr/ADR-0011.md): the LLM is off by default and capped.
- [ADR-0012](../../adr/ADR-0012.md): classification precedence.
- [ADR-0014](../../adr/ADR-0014.md): one pipeline for the CLI and the web app.
- [ADR-0016](../../adr/ADR-0016.md): the ledger is the core; purchases and
  shared bills are later modules.

## Breaking changes

None.

## Progress

F1.1 is closed: settings, the `spendlens` CLI and the database dependencies.
F1.6 is closed: the database driver now comes from the `postgres` extra, and
`CliApp` answers `spendlens --version`. Next are F1.2 to F1.4. The household
inputs and redacted fixtures (F1.5) need the owner's facts, and the issuer
adapters wait on them.

## Commits

```bash
git log --oneline -E --grep='[SF][1-4]\.[0-9]'
```

No commits name a scope ID yet.

## Exit criteria

1. The repo builds, the Compose stack runs, and `task validate` passes.
1. `spendlens import <file>` ingests every issuer's CSV or OFX file and PDF
   statement (summary and rows) into Postgres, and stores the encrypted
   original.
1. Reimporting any file is a no-op, and neither overlapping ranges nor the CSV
   and PDF of one period create duplicates.
1. `spendlens reconcile` shows every statement as reconciled or with a listed
   exception.
1. Card payments are paired with checking debits, or listed for review.
1. `spendlens report --from … --to …` produces the first cross-account spending
   and savings report, with drill-down to source rows.

## Shipped

| Deliverable | Version | Tag | Commit | Verification |
| -- | -- | -- | -- | -- |
