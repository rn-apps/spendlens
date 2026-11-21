# E5 — Deployment and operations

|  |  |
| -- | -- |
| **State** | New |

<!-- BEGIN derived features -->

| Feature | State | Iteration | Stories |
| -- | -- | -- | -- |
| [F5.1 — Compose stack](F5.1-compose-stack.md) | New | — | — |
| [F5.2 — Backup and restore](F5.2-backup-and-restore.md) | New | — | — |
| [F5.3 — Export and delete](F5.3-export-and-delete.md) | New | — | — |

<!-- END derived features -->

Phase 2 of the household plan, part one: running SpendLens for the household. A
Docker Compose stack on an always-on home host, reachable only over Tailscale,
with encrypted off-host backups, a restore drill and a full export and delete.

Builds on: [E1](../E1-foundation/index.md),
[ADR-0010](../../../adr/ADR-0010.md), [ADR-0008](../../../adr/ADR-0008.md).

## Open questions

- Which home host runs the stack, and where the backup copy goes. Both are
  household inputs that F1.5 records; no feature here starts until they are
  known.
