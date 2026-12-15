-- =============================================================================
-- CONVERSION FUNNEL  (session level, cumulative)
-- A session counts at a stage only if it also reached every earlier stage. The product of
-- the 0/1 flags (has_view_item * has_add_to_cart * ...) implements that "cumulative AND".
-- Stage 1 = every session (has_session_start is always 1).
-- =============================================================================

-- name: session_funnel
-- Purpose: Stage counts, step conversion, drop-off and share of the top of the funnel.
-- LAG() gives the previous stage's count; FIRST_VALUE() gives the top-of-funnel count.
WITH stage_counts AS (
    SELECT 1 AS stage_no, 'Session start'  AS stage, SUM(has_session_start)                                                        AS n FROM sessions
    UNION ALL
    SELECT 2, 'Product view',   SUM(has_session_start * has_view_item)                                                               FROM sessions
    UNION ALL
    SELECT 3, 'Add to cart',    SUM(has_session_start * has_view_item * has_add_to_cart)                                             FROM sessions
    UNION ALL
    SELECT 4, 'Begin checkout', SUM(has_session_start * has_view_item * has_add_to_cart * has_begin_checkout)                        FROM sessions
    UNION ALL
    SELECT 5, 'Purchase',       SUM(has_session_start * has_view_item * has_add_to_cart * has_begin_checkout * has_purchase)         FROM sessions
)
SELECT stage_no, stage, n AS sessions,
       ROUND(1.0 * n / LAG(n)  OVER (ORDER BY stage_no), 4)          AS step_conversion,
       ROUND(1.0 - 1.0 * n / LAG(n) OVER (ORDER BY stage_no), 4)     AS step_dropoff,
       ROUND(1.0 * n / FIRST_VALUE(n) OVER (ORDER BY stage_no), 4)   AS pct_of_start
FROM stage_counts
ORDER BY stage_no;

-- name: biggest_funnel_dropoff
-- Purpose: Rank the transitions by relative drop-off to find the biggest leak.
WITH stage_counts AS (
    SELECT 1 AS stage_no, 'Session start'  AS stage, SUM(has_session_start) AS n FROM sessions
    UNION ALL SELECT 2, 'Product view',   SUM(has_session_start * has_view_item) FROM sessions
    UNION ALL SELECT 3, 'Add to cart',    SUM(has_session_start * has_view_item * has_add_to_cart) FROM sessions
    UNION ALL SELECT 4, 'Begin checkout', SUM(has_session_start * has_view_item * has_add_to_cart * has_begin_checkout) FROM sessions
    UNION ALL SELECT 5, 'Purchase',       SUM(has_session_start * has_view_item * has_add_to_cart * has_begin_checkout * has_purchase) FROM sessions
), steps AS (
    SELECT stage_no,
           LAG(stage) OVER (ORDER BY stage_no) AS from_stage,
           stage                               AS to_stage,
           LAG(n) OVER (ORDER BY stage_no)     AS from_n,
           n                                   AS to_n
    FROM stage_counts
)
SELECT from_stage, to_stage, from_n AS sessions_in, from_n - to_n AS sessions_lost,
       ROUND(1.0 * (from_n - to_n) / from_n, 4)                      AS dropoff_rate,
       RANK() OVER (ORDER BY 1.0 * (from_n - to_n) / from_n DESC)    AS dropoff_rank
FROM steps
WHERE from_stage IS NOT NULL
ORDER BY dropoff_rank;

-- name: funnel_by_device
-- Purpose: Device-wise funnel in wide form (one row per device), cumulative stages.
SELECT device_category,
       COUNT(*)                                                                                             AS sessions,
       SUM(has_view_item)                                                                                   AS product_view,
       SUM(has_view_item * has_add_to_cart)                                                                 AS add_to_cart,
       SUM(has_view_item * has_add_to_cart * has_begin_checkout)                                            AS begin_checkout,
       SUM(has_view_item * has_add_to_cart * has_begin_checkout * has_purchase)                             AS purchase,
       ROUND(1.0 * SUM(has_view_item * has_add_to_cart * has_begin_checkout * has_purchase) / COUNT(*), 4)  AS overall_conversion,
       ROUND(1.0 * SUM(has_view_item * has_add_to_cart) / NULLIF(SUM(has_view_item), 0), 4)                 AS view_to_cart,
       ROUND(1.0 * SUM(has_view_item * has_add_to_cart * has_begin_checkout) / NULLIF(SUM(has_view_item * has_add_to_cart), 0), 4) AS cart_to_checkout
FROM sessions
GROUP BY device_category
ORDER BY overall_conversion DESC;

-- name: funnel_by_channel
-- Purpose: Traffic-source-wise funnel. The 3-column conversion output makes channels comparable at a glance.
SELECT channel,
       COUNT(*)                                                                                             AS sessions,
       SUM(has_view_item)                                                                                   AS product_view,
       SUM(has_view_item * has_add_to_cart)                                                                 AS add_to_cart,
       SUM(has_view_item * has_add_to_cart * has_begin_checkout)                                            AS begin_checkout,
       SUM(has_view_item * has_add_to_cart * has_begin_checkout * has_purchase)                             AS purchase,
       ROUND(1.0 * SUM(has_view_item * has_add_to_cart * has_begin_checkout * has_purchase) / COUNT(*), 4)  AS overall_conversion
FROM sessions
GROUP BY channel
ORDER BY overall_conversion DESC;
