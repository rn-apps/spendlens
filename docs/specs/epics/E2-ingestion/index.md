# E2 — Ingestion

|  |  |
| -- | -- |
| **State** | Active |
| **Start Date** | 2026-12-28 |

<!-- BEGIN derived features -->

| Feature | State | Iteration | Stories |
| -- | -- | -- | -- |
| [F2.1 — Parser protocol, shared extraction and normalization](F2.1-adapter-protocol.md) | Closed | release-1 | 3 Closed |
| [F2.2 — Encrypted source-file store](F2.2-source-file-store.md) | Closed | release-1 | 2 Closed |
| [F2.3 — File and row deduplication](F2.3-deduplication.md) | Closed | release-1 | 4 Closed |
| [F2.4 — First issuer end to end](F2.4-first-issuer.md) | Active | release-1 | 1 New · 2 Closed |
| [F2.5 — Remaining issuer adapters](F2.5-remaining-issuers.md) | New | — | — |
| [F2.6 — OFX/QFX adapter](F2.6-ofx-adapter.md) | New | — | — |

<!-- END derived features -->

The first half of Phase 1: turning a downloaded file into ledger rows. One
parser per issuer, account type and format behind a common protocol, with shared
CSV and PDF extraction in core; normalization of dates, signs, amounts and
merchant strings; an encrypted content-addressed store for the original file;
deduplication by file, by row and across formats; and the first issuer end to
end through `spendlens import <file>`. Transactions come from CSV (or OFX)
exports or from statement PDFs, which also give the statement summary; only
posted rows are imported. The epic is on
[Release 1](../../../releases/release-1/index.md), which proves it with every
issuer's files.

When E2 closes, `spendlens import <file>` ingests the first issuer's CSV and PDF
statements into Postgres and keeps the encrypted original, and importing the
same file, an overlapping range, or both formats of one period creates no
duplicate. Each remaining issuer then gets its own parser stories once
[F1.5](../E1-foundation/F1.5-inputs-and-fixtures.md) names it.

Decisions: [ADR-0002](../../../adr/ADR-0002.md) parsers,
[ADR-0003](../../../adr/ADR-0003.md) money, [ADR-0006](../../../adr/ADR-0006.md)
deduplication, [ADR-0008](../../../adr/ADR-0008.md) encrypted store,
[ADR-0014](../../../adr/ADR-0014.md) one pipeline.

## Conventions for every E2 story

- Tests are written first. They live in `apps/api/tests/` and are named
  `test_<subject>_<behaviour>`, with no spec ID in the name.
- `task validate` passes when the story closes.
- No file kiln generated is edited. Config changes go through
  `.rn-forge/kiln/config.toml` and `task kiln:apply`.
  `apps/api/pyproject.toml` is seeded and may be edited.
- A test that needs Postgres carries the `postgres` marker and uses the
  `postgres_schema` fixture loaded in
  [F1.2](../E1-foundation/F1.2-postgres-and-harness.md).
- Money is `Decimal` until `to_minor` and an integer after; a float anywhere in
  `ingest/` is a defect.
- An account number is never logged, stored beyond its last four digits, or
  printed.
- A story that adds a third-party dependency says so in a `**Needs:**` line and
  waits for the owner's approval before it is built.
- No parser story names an issuer that
  [docs/reference/issuers.md](../../../reference/issuers.md) does not list.

## Open questions

- **Account for an imported file.** `spendlens import` takes `--account <id>` in
  [S2.4.3](F2.4-first-issuer.md#s243-spendlens-import-writes-the-ledger). The
  recommendation is to keep it explicit; guessing the account from a file's
  last-4 can wait until a second issuer shows it is safe.
