# Development

Everything goes through `task`. Nobody — human, agent or CI — invokes `uv`,
`pytest`, `ruff`, `pyright`, `mkdocs` or `kiln` directly; `kiln doctor`'s
`ci-entrypoint` check fails the build if a workflow step does.

```bash
task setup       # sync the venv with the dev and docs groups
task validate    # the whole gate: lint, typecheck, test, docs build
task format      # ruff format + fix, in place
task docs:serve  # live docs on http://127.0.0.1:8080
```

## End-to-end tests

Playwright tests in `apps/web/e2e/` drive the web app in Chromium: correcting a
category in Review and Transactions, adding and deleting a rule, rejecting a
saving, every Overview and Spending figure against the transactions it links to,
and every screen in light and dark at desktop and phone width for errors and
sideways scroll.

```bash
task dev:e2e:setup   # once: install Chromium
task dev:e2e         # seed, serve and test
```

They need Postgres on `localhost:5432`. Each run drops and recreates the
database `spendlens_e2e`, fills it with made-up data and serves it on ports 8021
and 4221. They never touch the `spendlens` ledger. They are not part of
`task validate`.

## The ten root verbs

`setup`, `validate`, `lint`, `format`, `typecheck`, `test`, `test:coverage`,
`build`, `clean`, `version` — plus the public `docs:build`, `docs:serve`,
`docs:generate`. Every other task is `internal: true` and exists to be composed
by a wrapper. That list is fixed by kiln ADR-0007, and `kiln doctor`'s
`task-layout` check fails if a gate stops being reachable from `validate`.

## After changing a generated file

Don't. Change `.rn-forge/kiln/config.toml` and run `kiln apply`. If you edited
one anyway, `task lint` will tell you which file drifted and from what.

## After adding a docs page

Run `task docs:generate` — `task lint` fails on a stale nav.
