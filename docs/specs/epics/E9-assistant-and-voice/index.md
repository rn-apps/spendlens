# E9 — Assistant and voice

|  |  |
| -- | -- |
| **State** | New |
| **Tags** | deferred |
| **Entry criteria** | [E8](../E8-dashboards/index.md) closed |

<!-- BEGIN derived features -->

| Feature | State | Iteration | Stories |
| -- | -- | -- | -- |
| [F9.1 — Typed query planner](F9.1-typed-query-planner.md) | New | deferred | — |
| [F9.2 — Cited answers and saved queries](F9.2-cited-answers-and-saved-queries.md) | New | deferred | — |
| [F9.3 — Voice input](F9.3-voice-input.md) | New | deferred | — |

<!-- END derived features -->

Phase 4 of the household plan: grounded, read-only natural-language access. A
question becomes a typed, allowlisted query run by the same `analytics`
functions as the dashboards, and the answer cites transaction IDs and states its
filters and definitions. Voice transcribes into the same path. The phase is done
when the assistant never invents transaction data and every total can be
reproduced from a saved filter definition.

Builds on: [E8](../E8-dashboards/index.md),
[ADR-0013](../../../adr/ADR-0013.md), [ADR-0011](../../../adr/ADR-0011.md).
