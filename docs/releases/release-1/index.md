# Release 1 — Verified multi-account ingestion

|  |  |
| -- | -- |
| **Status** | in progress |

The first milestone, M0: every account's statements ingested from the command
line into Postgres, reconciled, with transfers paired and a first spending and
savings report. It carries the foundation, ingestion, ledger and analytics
epics. The owner added the web app over the same ledger on 2026-12-27: import,
overview, spending, transactions, review, rules, statements, recurring and
savings screens, without login and on one machine only. It is core only:
itemized purchases and shared bills come later, as modules
([ADR-0016](../../adr/ADR-0016.md)). Review findings and data quality before
starting the review workflow.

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
| [F1.2 — Postgres for development and tests](../../specs/epics/E1-foundation/F1.2-postgres-and-harness.md) | E1 | Closed |
| [F1.3 — Schema v1 and migrations](../../specs/epics/E1-foundation/F1.3-schema-v1.md) | E1 | Closed |
| [F1.4 — Seeded taxonomy and money semantics](../../specs/epics/E1-foundation/F1.4-taxonomy-and-semantics.md) | E1 | Closed |
| [F1.5 — Household inputs and redacted fixtures](../../specs/epics/E1-foundation/F1.5-inputs-and-fixtures.md) | E1 | New |
| [F1.6 — Adopt pykit Release 12](../../specs/epics/E1-foundation/F1.6-pykit-release-12.md) | E1 | Closed |
| [F1.9 — Household and accounts setup](../../specs/epics/E1-foundation/F1.9-household-and-accounts.md) | E1 | Closed |
| [F2.1 — Parser protocol, shared extraction and normalization](../../specs/epics/E2-ingestion/F2.1-adapter-protocol.md) | E2 | Closed |
| [F2.2 — Encrypted source-file store](../../specs/epics/E2-ingestion/F2.2-source-file-store.md) | E2 | Closed |
| [F2.3 — File and row deduplication](../../specs/epics/E2-ingestion/F2.3-deduplication.md) | E2 | Closed |
| [F2.4 — First issuer end to end](../../specs/epics/E2-ingestion/F2.4-first-issuer.md) | E2 | Closed |
| [F3.1 — Statement reconciliation](../../specs/epics/E3-ledger/F3.1-reconciliation.md) | E3 | Closed |
| [F3.2 — Card-payment and transfer matching](../../specs/epics/E3-ledger/F3.2-transfer-matching.md) | E3 | Closed |
| [F3.3 — Merchant normalization and aliases](../../specs/epics/E3-ledger/F3.3-merchants.md) | E3 | Closed |
| [F3.4 — Rules and classification](../../specs/epics/E3-ledger/F3.4-classification.md) | E3 | Closed |
| [F3.6 — Matching text in a data file](../../specs/epics/E3-ledger/F3.6-matching-text-in-a-data-file.md) | E3 | New |
| [F3.7 — Classification regression](../../specs/epics/E3-ledger/F3.7-classification-regression.md) | E3 | New |
| [F4.1 — Metric definitions](../../specs/epics/E4-analytics-and-reports/F4.1-metrics.md) | E4 | Closed |
| [F4.2 — Recurring charges, spikes and fees](../../specs/epics/E4-analytics-and-reports/F4.2-detectors.md) | E4 | Closed |
| [F4.3 — Savings opportunities](../../specs/epics/E4-analytics-and-reports/F4.3-savings-opportunities.md) | E4 | Closed |
| [F4.4 — Household and savings reports](../../specs/epics/E4-analytics-and-reports/F4.4-reports.md) | E4 | Closed |
| [F6.2 — Import API](../../specs/epics/E6-review-workflow/F6.2-import-api.md) | E6 | Closed |
| [F6.3 — Review queue](../../specs/epics/E6-review-workflow/F6.3-review-queue.md) | E6 | Closed |
| [F6.4 — Corrections and rules](../../specs/epics/E6-review-workflow/F6.4-corrections-and-rules.md) | E6 | Closed |
| [F6.5 — Split a transaction](../../specs/epics/E6-review-workflow/F6.5-splits-notes-tags.md) | E6 | Closed |
| [F6.8 — Seed files and rebuild](../../specs/epics/E6-review-workflow/F6.8-seed-files-and-rebuild.md) | E6 | New |
| [F6.9 — Correct a merchant match](../../specs/epics/E6-review-workflow/F6.9-merchant-aliases.md) | E6 | New |
| [F6.10 — Transaction tags](../../specs/epics/E6-review-workflow/F6.10-transaction-tags.md) | E6 | Closed |
| [F7.1 — App shell](../../specs/epics/E7-frontend-foundation/F7.1-app-shell.md) | E7 | Closed |
| [F7.4 — Filters](../../specs/epics/E7-frontend-foundation/F7.4-filters.md) | E7 | Closed |
| [F7.5 — Charts and cards](../../specs/epics/E7-frontend-foundation/F7.5-charts-and-cards.md) | E7 | Closed |
| [F7.8 — The web app uses the generated client](../../specs/epics/E7-frontend-foundation/F7.8-generated-client-in-the-app.md) | E7 | Closed |
| [F7.9 — Palettes in one file](../../specs/epics/E7-frontend-foundation/F7.9-palettes-in-one-file.md) | E7 | Closed |
| [F7.10 — Navigation rail and phone drawer](../../specs/epics/E7-frontend-foundation/F7.10-navigation-rail-and-drawer.md) | E7 | Closed |
| [F8.1 — Overview](../../specs/epics/E8-dashboards/F8.1-overview.md) | E8 | Closed |
| [F8.2 — Trends and categories](../../specs/epics/E8-dashboards/F8.2-trends-and-categories.md) | E8 | Closed |
| [F8.3 — Recurring and savings](../../specs/epics/E8-dashboards/F8.3-merchants-and-recurring.md) | E8 | Closed |
| [F8.4 — Reconciliation view](../../specs/epics/E8-dashboards/F8.4-reconciliation-view.md) | E8 | Closed |
| [F8.5 — Transaction explorer](../../specs/epics/E8-dashboards/F8.5-transaction-explorer.md) | E8 | Closed |
| [F8.7 — Import screen](../../specs/epics/E8-dashboards/F8.7-import-screen.md) | E8 | Closed |
| [F8.8 — Overview that explains the period](../../specs/epics/E8-dashboards/F8.8-overview-explains-the-period.md) | E8 | Closed |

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
- [ADR-0017](../../adr/ADR-0017.md): the ledger can be rebuilt from source files
  and seed files.

## Breaking changes

None.

## Progress

Every feature in scope is closed except F1.5, F3.6, F3.7, F6.8, F6.9 and F6.10:
the command line, the API and the web app import Chase card and checking files,
reconcile and classify them, and show spending, recurring charges and savings.
F1.5, the household inputs and redacted fixtures, needs the owner's facts. F6.8,
seed files and rebuild, was added by the owner on 2026-12-28 and is not started.
The same day the owner added the work that makes classification safe to keep
changing: matching text in a data file (F3.6), a classification check (F3.7),
merchant corrections (F6.9) and tags (F6.10). None is started. The order is
F3.6, F6.9, F6.10, F3.7, then F6.8.

The owner's review of the web app on 2026-12-28 added F7.9, F7.10 and F8.8: the
Saffron and Sky palettes, the navigation rail, and an Overview that explains the
period. All three are closed. F7.9 was reopened the same day to apply the
palettes as the canvas does.

Not met yet: only Chase has parsers, so exit criterion 2 holds for one issuer.
The release stays open until the owner has tried the app and accepted the
decisions made during the build.

## Commits

```bash
git log --oneline -E --grep='[SF][1-8]\.[0-9]'
```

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
1. The web app imports a file, shows the dashboards, and every figure opens its
   transactions.

## Shipped

| Deliverable | Version | Tag | Commit | Verification |
| -- | -- | -- | -- | -- |
