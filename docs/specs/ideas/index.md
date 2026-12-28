# Ideas

Ideas not yet agreed as this repository's work. An entry takes no ID and no
state, and does not authorize starting anything. An idea that needs more than
its row has a page in this folder, named after the row and linked from its
**Idea** cell. Promoting one moves its page, or its row's summary, into a new
epic or feature and deletes both; a dropped idea's row and page are deleted too.

[Back to the specs](../index.md)

| Idea | Summary | Source |
| -- | -- | -- |
| [Itemized merchant detail and multi-attribute spend](data-model.md) | Phase 2 of the data model: a `purchases` module for itemized Costco and Amazon orders and returns, and a `shared_bills` module that splits the T-Mobile bill, both on the core ledger ([ADR-0016](../../adr/ADR-0016.md)). Phase 1 (allocations, tags, external people, merchant parents) is in F1.3 and F6.5. | Owner review, 2026-12-02 |
| Automatic account sync | Re-evaluate syncing accounts through an aggregator instead of file exports. Not planned: ingestion is by exported files today, and sync is a non-goal. | Initial plan, P3 backlog |
| Polars for analysis | Add a dataframe library only if a real analysis needs it. Today the pipeline uses `Decimal` and the aggregates run in SQL. | Initial plan, D14 |
