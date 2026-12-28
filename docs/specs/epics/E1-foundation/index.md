# E1 — Foundation

|  |  |
| -- | -- |
| **State** | Active |
| **Start Date** | 2026-11-21 |

<!-- BEGIN derived features -->

| Feature | State | Iteration | Stories |
| -- | -- | -- | -- |
| [F1.1 — Dependencies, settings and the CLI entry point](F1.1-dependencies-and-settings.md) | Closed | release-1 | 3 Closed |
| [F1.2 — Postgres for development and tests](F1.2-postgres-and-harness.md) | Closed | release-1 | 2 Closed |
| [F1.3 — Schema v1 and migrations](F1.3-schema-v1.md) | Closed | release-1 | 3 Closed |
| [F1.4 — Seeded taxonomy and money semantics](F1.4-taxonomy-and-semantics.md) | Active | release-1 | 1 New · 1 Closed |
| [F1.5 — Household inputs and redacted fixtures](F1.5-inputs-and-fixtures.md) | New | release-1 | 2 New |
| [F1.6 — Adopt pykit Release 12](F1.6-pykit-release-12.md) | Closed | release-1 | 2 Closed |
| [F1.7 — Current kiln and ngkit 0.8](F1.7-current-kiln-and-ngkit.md) | New | — | 3 New |
| [F1.8 — Settings on pykit's `EnvSettings`](F1.8-settings-on-envsettings.md) | New | — | 1 New |
| [F1.9 — Household and accounts setup](F1.9-household-and-accounts.md) | New | release-1 | 1 New |

<!-- END derived features -->

Phase 0 of the household plan: everything the ingestion pipeline stands on, with
no import logic of its own. Database dependencies, the `SPENDLENS_*` settings
and the `spendlens` command line; PostgreSQL 17 for development and tests, with
a test harness that skips without a database; schema v1 and its migrations; the
money semantics and the seeded category taxonomy; and the owner's household
inputs and redacted fixtures. It is on
[Release 1](../../../releases/release-1/index.md).

When E1 closes, `task validate` is green, `spendlens db upgrade` creates schema
v1 on a fresh Postgres 17, the seeded taxonomy is loaded, and a redacted fixture
with expected output exists for every issuer and format the household uses.

Decisions: [ADR-0007](../../../adr/ADR-0007.md) PostgreSQL and household scope,
[ADR-0014](../../../adr/ADR-0014.md) one pipeline for CLI and web.

## Conventions for every E1 story

- Tests are written first. They live in `apps/api/tests/` and are named
  `test_<subject>_<behaviour>`, with no spec ID in the name.
- `task validate` passes when the story closes.
- No file kiln generated is edited. Config changes go through
  `.rn-forge/kiln/config.toml` and `task kiln:apply`.
  `apps/api/pyproject.toml` is seeded and may be edited.
- A test that needs Postgres carries the `postgres` marker and uses the
  `postgres_schema` fixture from `rn-forge-sqlalchemy`'s `testing` extra,
  which skips when `SPENDLENS_TEST_POSTGRES_DSN` is unset
  ([S1.2.2](F1.2-postgres-and-harness.md#s122-test-harness-and-the-postgres-marker)).
- What pykit ships, SpendLens uses rather than re-writing: the engine, the
  migration runner and `env.py`, the test fixture, `upsert` and `AuditMixin`
  from `rn-forge-sqlalchemy`, and `--version` from `rn-forge-cli`. A story
  that needs an unreleased pykit feature says so in a `**Needs:**` line.
- Everything runs through `task`; no page or test runs `uv`, `pytest` or
  `alembic` as a documented command.
- A story that adds a third-party dependency says so in a `**Needs:**` line and
  waits for the owner's approval before it is built.
