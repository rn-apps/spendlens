# Data model: itemized merchant detail and multi-attribute spend

How the ledger answers spend questions across several attributes at once ("spend
in November", "on restaurants", "at Olive Garden"), how it splits a payment
between people and settles what friends owe, and how itemized detail from
Costco, Amazon and T-Mobile fits in later without rework.

The owner reviewed this on 2026-12-02. Phase 1 is agreed and written into the
specs it belongs to: [F1.3](../epics/E1-foundation/F1.3-schema-v1.md) (columns
on schema v1 tables),
[F6.5](../epics/E6-review-workflow/F6.5-splits-notes-tags.md) (allocations and
tags) and [ADR-0004](../../adr/ADR-0004.md) (spend for others). This page stays
an idea for phase 2: itemized orders and shared bills, as modules on the core
ledger ([ADR-0016](../../adr/ADR-0016.md)). Release 1 is core only.

[Back to the ideas](index.md)

## Decisions

| Question | Decision |
| -- | -- |
| First sources | Chase credit card and Chase checking. Transactions from the CSV export or the statement PDF; the PDF also gives the statement summary. One parser per issuer, account type and format ([ADR-0002](../../adr/ADR-0002.md)). |
| History older than the CSV window | Read from the statement PDFs by the same parsers, not converted to CSV first. Chase's CSV reaches back two years; its PDFs further. |
| One transaction in two formats | One `transactions` row, with one `raw_transactions` row per format that reported it. Row identity is per format; across formats rows match on date and amount ([ADR-0006](../../adr/ADR-0006.md)). |
| Dates | `posting_date` is nullable (a card PDF prints none). `ledger_date` = posting date, else transaction date, is what periods use. |
| Core and modules | Core is transactions and spend analysis. Itemized purchases and shared bills are internal modules that depend on it ([ADR-0016](../../adr/ADR-0016.md)). |
| Itemized merchant detail | Phase 2, the `purchases` module. A second source that allocates a transaction, never a second ledger. |
| Tax and shipping on itemized orders | Open; parked with phase 2. |
| Tags | On a transaction or on one allocation; a spend line carries both. |
| Costco Gas vs. Costco Warehouse | Child merchants of Costco, each with its own default category; "at Costco" includes both. |
| Returns | A refund links to the purchase it reverses. Item-level refunds come with order data in phase 2. |
| Friends on the family plan | People of kind `external`. Their parts are not household spend; they are a balance settled by repayment ([ADR-0004](../../adr/ADR-0004.md)). |
| T-Mobile split | The plan price is split equally across the 8 paid lines (one of the 9 is free); each line's own device installments go to that line's holder. Phase 2's `shared_bills` module automates it; until then it is a manual split. |

## What the sample statements showed

Read from one month of each, 2026-11:

- **Chase card PDF** prints one date per row, with no year and no posting date;
  the CSV export carries both dates. The PDF parser takes the year from the
  statement period and leaves `posting_date` empty until a CSV row matches.
  Its summary box holds (previous balance − payments and credits + purchases +
  fees + interest = new balance), so it checks the CSV rows as
  [ADR-0005](../../adr/ADR-0005.md) intends. Rewards points and year-to-date
  fees go into `statements.summary`.
- **Chase checking PDF** prints unsigned amounts whose sign comes from the
  section. Its summary holds too. The card autopay posts three days after the
  card shows the payment, inside
  [F3.2](../epics/E3-ledger/F3.2-transfer-matching.md)'s five-day window.
  Zelle rows name the counterparty, which is what a repayment from a friend
  looks like.
- **T-Mobile** bills the plan at account level ("9 voice lines", every line
  "Included") and only device installments per line. The bill prints per-line
  totals that sum to the amount due. It is paid by a checking autopay a month
  later, so the debit on one checking statement pays the previous bill.
- **Amazon** paid an order entirely by gift card: no card charge exists for it.
  A refund ($16.10) included tax, so it did not equal the items' prices.
  Matching orders only to card charges is therefore not enough; phase 2
  records how each order was paid.
- **Costco** paid with a Costco Visa, a different issuer. The receipt prints the
  card's last four digits, the total and a transaction id, enough to match the
  charge once that issuer is imported.

## Attributes a spend question can use

| Question | Attribute | Where it lives |
| -- | -- | -- |
| How much in November? | ledger date (posting date, else transaction date), or transaction date | `transactions.ledger_date`, `txn_date` |
| Which file did this come from? | provenance | `raw_transactions` (one per format) → `import_jobs` → `source_files` |
| How much on restaurants? | category, and its parent | allocation's `category_id`, else the transaction's; `categories.parent_id` |
| How much at Olive Garden? at Costco? | merchant, and its parent | `transactions.merchant_id`; `merchants.parent_merchant_id` |
| My card or checking? | account | `transactions.account_id` |
| How much for each person? | person | allocation's `person_id`, else the account owner |
| What does a friend owe? | external person | allocations to a person of kind `external` |
| Spend, refund, fee or transfer? | transaction type | `transactions.transaction_type` |
| Essential or discretionary? | category kind | `categories.kind` |
| The Hawaii trip? | tag | `transaction_tags` and `allocation_tags` → `tags` |
| What did I buy at Costco? (phase 2) | order line | `order_lines`, through `order_line_allocations` |

The attributes are independent axes. "Restaurants" is a category; "Olive Garden"
is a merchant whose default category is Restaurants. A merchant never stands in
for a category, because Costco sells groceries, fuel and televisions.

## Entity relationships

The first diagram is phase 1 (F1.3's tables plus F6.5's); the second adds phase
2's two modules.

```mermaid
erDiagram
    households ||--o{ people : has
    households ||--o{ accounts : has
    people ||--o{ accounts : owns
    accounts ||--o{ statements : has
    accounts ||--o{ transactions : has
    statements ||--o{ transactions : contains
    source_files ||--o{ import_jobs : "read by"
    import_jobs ||--o{ raw_transactions : reads
    transactions ||--o{ raw_transactions : "reported by (one per format)"
    merchants ||--o{ merchants : "parent of"
    merchants ||--o{ merchant_aliases : "matched by"
    merchants ||--o{ transactions : "paid to"
    categories ||--o{ categories : "parent of"
    categories ||--o{ transactions : classifies
    transactions ||--o{ transactions : "refunded by"
    transactions ||--o{ transaction_allocations : "split into"
    categories ||--o{ transaction_allocations : classifies
    people ||--o{ transaction_allocations : "for"
    tags ||--o{ transaction_tags : labels
    transactions ||--o{ transaction_tags : "labelled by"
    tags ||--o{ allocation_tags : labels
    transaction_allocations ||--o{ allocation_tags : "labelled by"
```

```mermaid
erDiagram
    merchants ||--o{ orders : issues
    source_files ||--o{ orders : "read from"
    orders ||--o{ order_lines : contains
    order_lines ||--o{ order_lines : "returns"
    orders ||--o{ order_payments : "paid by"
    transactions ||--o{ order_payments : "is"
    accounts ||--o{ order_payments : "from"
    order_lines ||--o{ order_line_allocations : becomes
    transaction_allocations ||--o| order_line_allocations : "explained by"
    merchants ||--o{ bills : issues
    source_files ||--o{ bills : "read from"
    bills ||--o{ bill_charges : contains
    transactions ||--o{ bills : pays
    bills ||--o{ bill_allocations : "split into"
    transaction_allocations ||--o| bill_allocations : "explained by"
    merchants ||--o{ line_assignments : "has lines"
    people ||--o{ line_assignments : holds
```

## Phase 1

### Columns added to schema v1 (F1.3)

| Table | Change | Why |
| -- | -- | -- |
| `people` | `kind` (`member`, `external`), default `member` | Friends on the family plan are people the household pays for, not members. An account's owner is always a member. |
| `accounts` | `display_name`, `adapter_name`, `rewards_program`, `annual_fee_minor`, `opened_on`, `closed_on`, `statement_close_day`, `metadata`; `account_type` gains `savings` and `brokerage` | Four Chase cards need names, not just last-4s; rewards and annual fees feed savings opportunities; a closed card keeps its history; a missing statement can be noticed. |
| `merchants` | `parent_merchant_id` (nullable), one level deep | Costco Gas and Costco Warehouse roll up to Costco with their own default categories. |
| `merchants` | `kind` (`business`, `financial`, `person`, `employer`, `government`) | The default transaction type when the issuer's file has none, as checking exports do: `business` → `purchase`, `financial` → `transfer` or `card_payment`, `person` → `transfer`, `employer` → `income`, `government` → `fee`. The issuer's file and rules come first. |
| `transactions` | `merchant_id` (nullable until [F3.3](../epics/E3-ledger/F3.3-merchants.md) resolves it) | "At Olive Garden" is a key, not a text match; F3.3 and [F4.1](../epics/E4-analytics-and-reports/F4.1-metrics.md) already assume it. `merchant` keeps the normalised string. |
| `transactions` | `refund_of_transaction_id` (nullable, same table) | A refund points to the purchase it reverses, set by matching or by a person. |
| `merchant_aliases` | `pattern_type` values `exact`, `prefix`, `contains` | Agrees with F3.3, which has no regular expressions. |

### Rows from two formats (F1.3, F2.3)

A statement period can arrive as a CSV, a PDF, or both, in either order. Each
file is one `import_jobs` row naming its parser and format. Each row read is a
`raw_transactions` row, and the ledger holds one `transactions` row per real
transaction.

| Table | Change | Why |
| -- | -- | -- |
| `import_jobs` | `account_id`, `parser_name` (`chase-card-pdf`), `parser_version`, `source_format` (`csv`, `ofx`, `pdf`), `rows_matched` | A parser is per issuer, account type and format; `rows_matched` counts rows attached to a transaction another format created. |
| `raw_transactions` | `account_id`, `source_format`, `fingerprint`, `transaction_id`; unique (`account_id`, `source_format`, `fingerprint`) and (`transaction_id`, `source_format`) | Row identity is per format, so a reimport dedupes against the same format and a transaction has at most one raw row per format. |
| `transactions` | `posting_date` nullable, `ledger_date` generated; `raw_transaction_id` and `fingerprint` removed | A card PDF has no posting date. Provenance runs from raw rows to the transaction, not the other way. |

How the two Chase card files for November fill the ledger:

| Order | File | Result |
| -- | -- | -- |
| 1 | `chase-card-nov-2026.csv` | 8 raw rows (`csv`), 8 new transactions with both dates, `unassigned` until the statement arrives |
| 2 | `chase-card-nov-2026.pdf` | the statement row, 8 raw rows (`pdf`), each matched to a transaction by `txn_date` and amount; the transactions take the statement and become `posted`; `rows_matched` = 8, `rows_new` = 0 |

In the other order the PDF creates the 8 transactions with `posting_date` empty,
and the CSV matches them and fills it. A statement from 2023, older than the CSV
window, arrives as a PDF only and keeps `posting_date` empty.

### Allocations and tags (F6.5)

`transaction_allocations` splits one transaction into parts. A transaction has
no allocations, or a set whose amounts sum exactly to its own, enforced in the
database by a deferred constraint trigger.

| Column | Type | Notes |
| -- | -- | -- |
| `transaction_id` | `BIGINT NOT NULL` → `transactions` |  |
| `amount_minor` | `BIGINT` | Ledger sign ([ADR-0003](../../adr/ADR-0003.md)): negative for money out. |
| `category_id` | `BIGINT NOT NULL` → `categories` |  |
| `category_source` | `VARCHAR` | As on `transactions`. |
| `person_id` | `BIGINT`, nullable → `people` | Whom this part is for; the account owner when empty. |
| `allocation_source` | `VARCHAR` (`manual`, `rule`, `module`) | `rule` and `module` arrive in phase 2. The module's own link table says which order line or bill. |
| `memo` | `VARCHAR`, nullable |  |

`tags` (`name`, `slug`, unique per household), `transaction_tags`
(`transaction_id`, `tag_id`) and `allocation_tags` (`allocation_id`, `tag_id`),
each pair unique. A tag on an allocation lets one item, or one friend's share,
be grouped by hand now and by rule later.

### Spend lines

Analytics reads one relation, `spend_lines`: one row per allocation, or one row
per transaction that has none.

```sql
SELECT t.id AS transaction_id, a.id AS allocation_id, t.household_id,
       t.account_id, t.merchant_id, m.parent_merchant_id,
       t.transaction_type, t.ledger_date, t.posting_date, t.txn_date,
       COALESCE(a.amount_minor, t.amount_minor)   AS amount_minor,
       COALESCE(a.category_id, t.category_id)     AS category_id,
       COALESCE(a.person_id, acc.owner_person_id) AS person_id,
       p.kind                                     AS person_kind
FROM transactions t
JOIN accounts acc ON acc.id = t.account_id
LEFT JOIN merchants m ON m.id = t.merchant_id
LEFT JOIN transaction_allocations a ON a.transaction_id = t.id
JOIN people p ON p.id = COALESCE(a.person_id, acc.owner_person_id);
```

A line's tags are its transaction's tags together with its allocation's.
Household spend and income take only lines whose `person_kind` is `member`.

| Question | Filter on `spend_lines` |
| -- | -- |
| Spend in November 2026 | `ledger_date` in November, outflow types, `person_kind = 'member'` |
| … on restaurants | and `category_id` is Restaurants or a child of it |
| … at Olive Garden | and `merchant_id` is Olive Garden |
| … at Costco | and Costco is the `merchant_id` or the `parent_merchant_id` |
| What Friend 1 owes | `person_id` is Friend 1, any type, any date: the sum is their balance |

Because the lines partition each transaction, a total equals the sum of its
breakdown, and adding an allocation changes the breakdown, never the total paid.

### Settling with friends

The family-plan bill is one checking debit. Split it so each friend's part is an
allocation to that friend: $41.00 of plan (the $328.00 plan over 8 paid lines)
plus their own line's device installment, if any. When a friend repays by Zelle,
the deposit gets an allocation to the same friend. Their balance is the sum of
their allocations: negative while they owe, zero when settled. The year-end
settlement is that sum per friend for the year, with the lines that make it up.

Those parts never count as household spend, and the repayments never count as
income ([ADR-0004](../../adr/ADR-0004.md)). The household's own lines stay in
the Phone category as spend.

## Phase 2

Two modules on top of core, `purchases` and `shared_bills`
([ADR-0016](../../adr/ADR-0016.md)). Each owns its tables, including the table
that links its rows to core allocations; no core table refers to a module.

```text
core (ledger, allocations, analytics)
  ↑ purchases      parsers: amazon, costco, later sams_club
  ↑ shared_bills   parsers: tmobile
```

### What core gains first

- **Allocations**
  ([F6.5](../epics/E6-review-workflow/F6.5-splits-notes-tags.md)), written
  through a core service that both modules call.
- **Stored-value accounts**, before `purchases`: `account_type` gains
  `stored_value`. A gift-card reload is a transfer into the account and an
  order paid from it is spend there, so nothing counts twice.
- **Imports without an account.** `import_jobs.account_id` becomes nullable,
  because an order export or a bill belongs to a merchant, not an account.

### Purchases: itemized orders

| Table | Columns |
| -- | -- |
| `orders` | `merchant_id`, `source_file_id`, `import_job_id`, `order_kind` (`order`, `receipt`), `external_ref` (order number, receipt transaction id), `order_date`, `currency`, `subtotal_minor`, `tax_minor`, `shipping_minor`, `discount_minor`, `total_minor`, `match_status` (`unmatched`, `matched`, `review`), `metadata JSONB`; unique (`household_id`, `merchant_id`, `external_ref`) |
| `order_lines` | `order_id`, `line_no` (unique per order), `line_kind` (`item`, `discount`, `tax`, `shipping`, `fee`, `credit`, `return`), `description`, `sku` (Costco item number, ASIN), `quantity`, `unit_price_minor`, `amount_minor`, `applies_to_line_no` (an instant-savings line's item), `returns_line_id` (a return's original item), `category_id`, `category_source`, `metadata JSONB` |
| `order_payments` | `order_id`, `method` (`card`, `gift_card`, `points`, `other`), `amount_minor`, `transaction_id` (nullable: the card charge, or the stored-value transaction), `account_id` (nullable: a stored-value account), `match_method`, `confidence` |
| `order_line_allocations` | `order_line_id`, `allocation_id` (unique) |

Order amounts are as the merchant prints them; the ledger sign applies when a
line becomes an allocation. When an order's payments account for a transaction's
whole amount, its item lines become that transaction's allocations.

A return line points to the item it returns. It is settled when a matched refund
transaction covers it, so a return with no refund can be listed.

A merchant's parser produces orders, lines and payments. Matching, allocation
and return tracking are the module's and name no merchant.

### Shared bills

| Table | Columns |
| -- | -- |
| `bills` | `merchant_id`, `source_file_id`, `import_job_id`, `external_ref` (bill number), `period_start`, `period_end`, `currency`, `total_minor`, `transaction_id` (nullable: the debit that paid it), `match_status` (as on `orders`), `metadata JSONB`; unique (`household_id`, `merchant_id`, `external_ref`) |
| `bill_charges` | `bill_id`, `line_no` (unique per bill), `charge_kind` (`plan`, `device`, `tax`, `fee`, `credit`), `line_ref` (nullable: a phone line; empty for an account-level charge), `description`, `amount_minor` |
| `line_assignments` | `merchant_id`, `line_ref`, `person_id`, `pays_plan_share`, `valid_from`, `valid_to` |
| `bill_allocations` | `bill_id`, `allocation_id` (unique) |

`line_assignments` records who holds each line and whether it shares the plan
price (the free line does not). With a T-Mobile bill imported, the split above
is computed from the bill instead of entered by hand, and a line handed to
someone else changes only from that date.

Each person's balance stays in core: it is the sum of their allocations, whether
those came from a bill or from a manual split.

### Order of work

1. Release 1 and F6.5: core only.
1. `shared_bills` with T-Mobile: its source is a PDF already in hand and it has
   one split rule.
1. `purchases` with Amazon, then Costco. The canonical types are stable once
   both fit.

### Getting the data

- **Amazon:** a "Request Your Data" export of order history returns the whole
  history as CSV in one request, instead of one page per order. Its exact
  files and columns are to be confirmed on a real export.
- **Costco:** no bulk export is known. Options are a browser-assisted export of
  the receipts page, or reading the data that page loads with a signed-in
  session; both are unofficial and may break. Costco also needs the Costco
  Visa issuer.
- **T-Mobile:** the bill PDF. Only pages 1 to 3 matter (summary, bill summary
  table, taxes); the rest is usage detail.

## Open questions

- **Tax and shipping on itemized orders.** Spread across items in proportion, or
  their own category? Parked with phase 2.
- **Taxes and fees on a shared bill.** Split like the plan price, or charged to
  the line they are printed against? Blocks `shared_bills`.
- **Rules that split.** "T-Mobile debit → split by line assignments" and "item
  matching X → tag Y" are rules that write allocations and allocation tags.
  Their shape is decided with phase 2.

The companion workbook, `data-model-samples.xlsx` beside this page, has a tab
per table with sample rows for both phases and the queries above.
