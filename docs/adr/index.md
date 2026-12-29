# Decisions

Each decision is one page: what was chosen, what follows, and what was rejected.
Scope and work belong in [specs](../specs/index.md).

| # | Decision | Scope |
| -- | -- | -- |
| [0001](ADR-0001.md) | SpendLens is a private single-household ledger where the database, not an LLM, is the source of truth | the product's boundary and its source of truth |
| [0002](ADR-0002.md) | Transactions come from CSV, OFX or PDF, through one parser per issuer and format | how data enters the ledger |
| [0003](ADR-0003.md) | Money is integer minor units in one home currency, signed from the account's point of view, and never a float | every stored and computed amount |
| [0004](ADR-0004.md) | Transaction type decides what counts as spend, and every metric is defined once in `analytics` | metric definitions and the spend rule |
| [0005](ADR-0005.md) | Every statement is reconciled against its PDF summary and a difference is never silent | statement reconciliation |
| [0006](ADR-0006.md) | Imports deduplicate by file hash and by row identity within a format, match across formats, and an ambiguous match goes to review | reimports, overlapping exports and the same transaction from two formats |
| [0007](ADR-0007.md) | The ledger is PostgreSQL 17 on rn-forge-sqlalchemy and asyncpg, household-scoped in every query | the ledger database, its access layer and tenancy |
| [0008](ADR-0008.md) | Source files are stored encrypted with Fernet and content-addressed by SHA-256, keyed outside the repo and the database | the source-file store and its key |
| [0009](ADR-0009.md) | Login is local password accounts, hashed with argon2 by the app, with sessions stored in Postgres | authentication and session storage |
| [0010](ADR-0010.md) | SpendLens runs in Docker Compose on a home host, reachable only over Tailscale, with encrypted off-host backups | deployment, network exposure and backups |
| [0011](ADR-0011.md) | The LLM sits behind a provider interface, off by default, sees only an allowlisted payload, under a monthly cost cap | every use of a hosted language model |
| [0012](ADR-0012.md) | Classification follows one precedence and a suggestion never overwrites an approved category | how a transaction gets its category |
| [0013](ADR-0013.md) | The assistant turns a question into a typed, allowlisted query run by `analytics`, never SQL | the natural-language query path |
| [0014](ADR-0014.md) | One pipeline in the API package serves the CLI and the web app, and imports run synchronously | where import and report logic lives and how imports run |
| [0015](ADR-0015.md) | The web app is Angular on ng-tailwind and ECharts, and generic components are built in the app then upstreamed | the web app's UI kit and component policy |
| [0016](ADR-0016.md) | The ledger is the core, and merchant purchases and shared bills are internal modules that depend on it | module boundaries in the API package |
| [0017](ADR-0017.md) | The ledger can be rebuilt from source files and seed files, and each fact a person supplies has one owner | where setup, tagging and decisions are kept, and what a rebuild may rely on |

<!-- BEGIN rn-forge kiln -->

## kiln's architecture baseline

kiln's canon decides part of this repository's product design, in
[kiln's architecture baseline](kiln/index.md). A decision here that departs from
one of those records names it, and says which part it supersedes.

<!-- END rn-forge kiln -->
