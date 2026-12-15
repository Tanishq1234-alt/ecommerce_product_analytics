-- =============================================================================
-- Flatten the public GA4 e-commerce sample into the CSV this project ingests.
--
-- STATUS: written against the documented schema of
--   bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*
-- but NOT executed by the author (the build environment could not reach BigQuery).
-- Run it once in the BigQuery console, check the row count and column names, then export the
-- result to CSV (Save results -> CSV, or EXPORT DATA) into data/raw/.
--
-- Output grain: one row per EVENT x ITEM (events without items yield one row with NULL item_*).
--
-- IMPORTANT LIMITATION: `traffic_source.*` in the GA4 export is the user's FIRST-TOUCH source
-- (where the user was originally acquired), not the source of each session. With this export,
-- "session channel" and "acquisition channel" therefore coincide for a given user. Per-session
-- attribution would need session-scoped source/medium, which this dataset does not expose.
--
-- Dataset date range: 2020-11-01 to 2021-01-31.
-- =============================================================================
SELECT
  event_date,
  event_timestamp,                                            -- microseconds since epoch, UTC
  event_name,
  user_pseudo_id,
  (SELECT ep.value.int_value
     FROM UNNEST(event_params) AS ep
    WHERE ep.key = 'ga_session_id')                AS ga_session_id,
  device.category                                  AS device_category,
  geo.country                                      AS country,
  traffic_source.source                            AS source,
  traffic_source.medium                            AS medium,
  ecommerce.transaction_id                         AS transaction_id,
  ecommerce.purchase_revenue                       AS purchase_revenue,
  item.item_id                                     AS item_id,
  item.item_name                                   AS item_name,
  item.item_category                               AS item_category,
  item.price                                       AS price,
  item.quantity                                    AS quantity
FROM `bigquery-public-data.ga4_obfuscated_sample_ecommerce.events_*`
LEFT JOIN UNNEST(items) AS item
WHERE _TABLE_SUFFIX BETWEEN '20201101' AND '20210131'
  AND event_name IN ('session_start', 'page_view', 'user_engagement', 'scroll',
                     'view_item', 'view_item_list', 'select_item', 'add_to_cart',
                     'begin_checkout', 'add_shipping_info', 'add_payment_info', 'purchase');
