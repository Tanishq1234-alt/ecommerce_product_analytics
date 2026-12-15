# Data dictionary

## 1. Raw input (flattened GA4 export)

One row per **event x item**. Event-level columns repeat on every item row of the same event, which is why raw rows
are *not* events and *not* orders. Produced by `ingestion/bigquery_export.sql` (or by the synthetic generator).

| Column | Type | Required | Meaning |
|---|---|---|---|
| `event_date` | text `YYYYMMDD` | yes | Date of the event (property timezone in real GA4 exports). Used only as a fallback for a missing timestamp. |
| `event_timestamp` | int (microseconds since epoch, UTC) | yes | Exact event time. **The analysis day is the UTC calendar day of this value.** |
| `event_name` | text | yes | `session_start`, `page_view`, `view_item`, `add_to_cart`, `begin_checkout`, `purchase`, ... Lower-cased. |
| `user_pseudo_id` | text | yes | Pseudonymous browser / device id. It is a *cookie-level* id, so one person on two devices is two users. |
| `ga_session_id` | int | yes | Session start time in seconds; unique only **within** a user. |
| `device_category` | text | no | desktop / mobile / tablet. Missing -> `unknown`. |
| `country` | text | no | Missing -> `unknown`. |
| `source`, `medium` | text | no | Traffic source / medium. In the real GA4 export these are the user's *first-touch* values. |
| `transaction_id` | text | no | Order id on purchase events. |
| `purchase_revenue` | number | no | Order revenue, repeated on every item row of the purchase event. |
| `item_id`, `item_name`, `item_category` | text | no | Product attributes. Missing category -> `Uncategorized`. |
| `price`, `quantity` | number | no | Unit price and units. Missing quantity on an item row -> 1 (documented default). |

Strings `""`, `nan`, `none`, `null`, `(not set)`, `(not provided)` are treated as missing.

## 2. Analytical tables (SQLite, `database/schema.sql`)

| Table | Grain | Key columns |
|---|---|---|
| `events` | one row per distinct event | `event_id`, `event_ts`, `event_date`, `event_name`, `user_id`, `session_id`, `transaction_id` |
| `event_items` | one row per event x item | `event_id`, `event_name`, `item_id`, `item_category`, `price`, `quantity`, `item_revenue` (= price x quantity) |
| `sessions` | one row per session (`user_pseudo_id.ga_session_id`) | `session_date`, `device_category`, `country`, `source`, `medium`, `channel`, `n_events`, `session_number`, `has_session_start`, `has_view_item`, `has_add_to_cart`, `has_begin_checkout`, `has_purchase` |
| `users` | one row per user | `first_seen_date`, `last_seen_date`, `acquisition_channel`, `first_device`, `first_country`, `n_sessions` (attributes come from the user's **first** session) |
| `orders` | one row per **unique `transaction_id`** | `user_id`, `session_id`, `order_ts`, `revenue`, `n_items`, `order_number`, `is_repeat_order` |
| `order_items` | one row per order x item | `transaction_id`, `item_id`, `item_category`, `quantity`, `item_revenue` |
| `data_source` | key / value | provenance, `is_synthetic` flag, data-quality summary |

### Channel grouping (`ingestion/clean_data.py::map_channel`)

Direct, Organic Search, Paid Search, Paid Social, Organic Social, Email, Display, Affiliates, Referral, Other, Unassigned.
Rules are ordered and documented in the function; unit-tested in `tests/test_cleaning.py`.

## 3. Data-quality report

`data/processed/data_quality_report.json` records every row dropped, imputed or quarantined, e.g.
`rows_dropped_exact_duplicates`, `timestamps_imputed_from_event_date`, `duplicate_purchase_events_removed`,
`purchase_events_quarantined_no_transaction_id`, `orders_revenue_vs_items_mismatch_over_1pct`. The dashboard shows it in the
"Data source and data-quality checks" expander on the overview page.
