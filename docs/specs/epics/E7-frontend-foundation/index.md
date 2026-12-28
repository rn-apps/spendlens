# E7 — Frontend foundation and shared UI

|  |  |
| -- | -- |
| **State** | Active |
| **Start Date** | 2026-12-28 |

<!-- BEGIN derived features -->

| Feature | State | Iteration | Stories |
| -- | -- | -- | -- |
| [F7.1 — App shell](F7.1-app-shell.md) | Closed | release-1 | 1 Closed |
| [F7.2 — Data table](F7.2-data-table.md) | New | — | — |
| [F7.3 — Dialog and forms](F7.3-dialog-and-forms.md) | New | — | — |
| [F7.4 — Filters](F7.4-filters.md) | Closed | release-1 | 1 Closed |
| [F7.5 — Charts and cards](F7.5-charts-and-cards.md) | Closed | release-1 | 1 Closed |
| [F7.6 — Feedback primitives](F7.6-feedback-primitives.md) | New | — | — |
| [F7.7 — Upstream to ng-tailwind](F7.7-upstream-to-ngkit.md) | New | — | — |
| [F7.8 — The web app uses the generated client](F7.8-generated-client-in-the-app.md) | Closed | release-1 | 2 Closed |
| [F7.9 — Palettes in one file](F7.9-palettes-in-one-file.md) | Closed | release-1 | 1 Closed |
| [F7.10 — Navigation rail and phone drawer](F7.10-navigation-rail-and-drawer.md) | Active | release-1 | 1 Active · 1 Closed |

<!-- END derived features -->

The Angular app's shell and the generic components the dashboards need. Each
component is built in the app against the design tokens, with no SpendLens types
in its inputs, so that it can be proposed to the shared component library once
two screens use it.

Builds on: [E6](../E6-review-workflow/index.md),
[ADR-0015](../../../adr/ADR-0015.md).
