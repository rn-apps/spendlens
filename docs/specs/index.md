# Specs

What this repo is made of and what is left to build. **Start here:** the board
says what is next; the epic says how; its ADRs say why. The Releases and Backlog
sections below are derived from the epic, feature and release pages by
`task docs:generate`; never edit inside their fence.

The work follows the household plan's phases: Phase 0 is
[E1](epics/E1-foundation/index.md), Phase 1 is E2 to E4, Phase 2 is E5 and E6,
Phase 3 is E7 and E8, Phase 4 is E9 and Phase 5 is E10. After Release 1, review
findings and data quality before starting E6.

<!-- BEGIN derived board -->

## Releases

| Release | Status | Features |
| -- | -- | -- |
| [Release 1 — Verified multi-account ingestion](../releases/release-1/index.md) | planned | 16 New · 2 Closed |

## Backlog

Features with no Iteration, by State and epic.

### New

| Epic | Features |
| -- | -- |
| [E1 — Foundation](epics/E1-foundation/index.md) | [F1.7](epics/E1-foundation/F1.7-current-kiln-and-ngkit.md), [F1.8](epics/E1-foundation/F1.8-settings-on-envsettings.md) |
| [E2 — Ingestion](epics/E2-ingestion/index.md) | [F2.5](epics/E2-ingestion/F2.5-remaining-issuers.md), [F2.6](epics/E2-ingestion/F2.6-ofx-adapter.md) |
| [E3 — Ledger: reconciliation, transfers, classification](epics/E3-ledger/index.md) | [F3.5](epics/E3-ledger/F3.5-llm-suggestions.md) |
| [E5 — Deployment and operations](epics/E5-deployment-and-operations/index.md) | [F5.1](epics/E5-deployment-and-operations/F5.1-compose-stack.md), [F5.2](epics/E5-deployment-and-operations/F5.2-backup-and-restore.md), [F5.3](epics/E5-deployment-and-operations/F5.3-export-and-delete.md) |
| [E6 — Review workflow](epics/E6-review-workflow/index.md) | [F6.1](epics/E6-review-workflow/F6.1-auth-and-users.md), [F6.2](epics/E6-review-workflow/F6.2-import-api.md), [F6.3](epics/E6-review-workflow/F6.3-review-queue.md), [F6.4](epics/E6-review-workflow/F6.4-corrections-and-rules.md), [F6.5](epics/E6-review-workflow/F6.5-splits-notes-tags.md), [F6.6](epics/E6-review-workflow/F6.6-audit-log.md), [F6.7](epics/E6-review-workflow/F6.7-reprocessing.md) |
| [E7 — Frontend foundation and shared UI](epics/E7-frontend-foundation/index.md) | [F7.1](epics/E7-frontend-foundation/F7.1-app-shell.md), [F7.2](epics/E7-frontend-foundation/F7.2-data-table.md), [F7.3](epics/E7-frontend-foundation/F7.3-dialog-and-forms.md), [F7.4](epics/E7-frontend-foundation/F7.4-filters.md), [F7.5](epics/E7-frontend-foundation/F7.5-charts-and-cards.md), [F7.6](epics/E7-frontend-foundation/F7.6-feedback-primitives.md), [F7.7](epics/E7-frontend-foundation/F7.7-upstream-to-ngkit.md), [F7.8](epics/E7-frontend-foundation/F7.8-generated-client-in-the-app.md) |
| [E8 — Dashboards](epics/E8-dashboards/index.md) | [F8.1](epics/E8-dashboards/F8.1-overview.md), [F8.2](epics/E8-dashboards/F8.2-trends-and-categories.md), [F8.3](epics/E8-dashboards/F8.3-merchants-and-recurring.md), [F8.4](epics/E8-dashboards/F8.4-reconciliation-view.md), [F8.5](epics/E8-dashboards/F8.5-transaction-explorer.md), [F8.6](epics/E8-dashboards/F8.6-budgets-and-targets.md) |

### Deferred

| Epic | Features | Entry criteria |
| -- | -- | -- |
| [E9 — Assistant and voice](epics/E9-assistant-and-voice/index.md) | [F9.1](epics/E9-assistant-and-voice/F9.1-typed-query-planner.md), [F9.2](epics/E9-assistant-and-voice/F9.2-cited-answers-and-saved-queries.md), [F9.3](epics/E9-assistant-and-voice/F9.3-voice-input.md) | [E8](epics/E8-dashboards/index.md) closed |
| [E10 — Tax and planning](epics/E10-tax-and-planning/index.md) | [F10.1](epics/E10-tax-and-planning/F10.1-tax-year-and-tags.md), [F10.2](epics/E10-tax-and-planning/F10.2-receipts-and-evidence-export.md), [F10.3](epics/E10-tax-and-planning/F10.3-forecasting.md) | [E8](epics/E8-dashboards/index.md) closed |

<!-- END derived board -->

Ideas not yet agreed as work are parked in the [ideas list](ideas/index.md).

Every epic, by number, is on [the epic list](epics/index.md).

## Conventions

- **Taxonomy.** Epic `E<n>` → feature `F<n>.<m>` → story `S<n>.<m>.<k>`. The
  prefix chain locates a bare ID without a lookup. IDs are permanent once a
  commit names them or work starts; a `New` item no commit names takes its new
  parent's next ID when it moves. Gaps are fine.
- **Every piece of work is an epic**, closed work included. There is no build
  log.
- **State lives on the work.** Epics and features carry `State` in a metadata
  table, stories on a `**State:**` line: `New`, `Active`, `Closed` or
  `Removed`. The board above is derived from them, never a second copy.
- **A feature's `Iteration` is its release.** A release page's Scope table is
  derived from it, so moving a feature edits only the feature.
- **A story is closed when its acceptance holds.** Each story carries an
  `**Acceptance:**` list of observable results, and the tests that prove it
  belong in that list.
- **A feature states its predecessors and its acceptance**: a `Predecessors`
  row, and, when it has several stories, a `## Acceptance` block that
  exercises every story and fails loudly.
- **Ideas are a parking lot.** An idea not yet agreed as work is a row in
  `ideas/index.md`, with no ID and no state, and a page beside it when the row
  is not enough. Agreed work that is not ready is tagged `deferred`, with
  entry criteria.
- **Design lives with the work** — a `## Design` section on the feature, or the
  epic's `design.md`. Current behaviour belongs in
  [architecture](../architecture/index.md).
- **Decisions are ADRs**, one file per topic, revised in place with a dated line
  under `## Background` when they change — see [the log](../adr/index.md).
- **Open questions live on the feature or epic they block.** Answered, a
  question becomes an ADR or a rejected option recorded on the feature, and
  leaves the page.
