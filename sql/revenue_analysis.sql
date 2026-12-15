-- =============================================================================
-- REVENUE ANALYTICS
-- Revenue is taken from `orders` (one row per UNIQUE transaction_id) and `order_items`.
-- Never SUM purchase-event rows: GA4 repeats event-level revenue on every item row and
-- purchase tags can re-fire. The de-duplication happens once, in ingestion/clean_data.py.
-- =============================================================================

-- name: revenue_summary
-- Purpose: Headline revenue KPIs - total revenue, orders, AOV, revenue per user, per purchaser.
SELECT ROUND(SUM(o.revenue), 2)                                              AS total_revenue,
       COUNT(*)                                                              AS orders,
       ROUND(SUM(o.revenue) / COUNT(*), 4)                                   AS aov,
       COUNT(DISTINCT o.user_id)                                             AS purchasing_customers,
       ROUND(SUM(o.revenue) / (SELECT COUNT(DISTINCT user_id) FROM sessions), 4) AS revenue_per_user,
       ROUND(SUM(o.revenue) / COUNT(DISTINCT o.user_id), 4)                  AS revenue_per_purchasing_customer,
       ROUND(SUM(CASE WHEN o.is_repeat_order = 1 THEN o.revenue ELSE 0 END), 2) AS repeat_purchase_revenue
FROM orders o;

-- name: revenue_by_category
-- Purpose: Category revenue with share and cumulative share (Pareto view) via window functions.
SELECT item_category,
       ROUND(SUM(item_revenue), 2)                                               AS revenue,
       SUM(quantity)                                                             AS units,
       COUNT(DISTINCT transaction_id)                                            AS orders,
       ROUND(1.0 * SUM(item_revenue) / SUM(SUM(item_revenue)) OVER (), 4)        AS revenue_share,
       ROUND(1.0 * SUM(SUM(item_revenue)) OVER (ORDER BY SUM(item_revenue) DESC) / SUM(SUM(item_revenue)) OVER (), 4) AS cumulative_share
FROM order_items
GROUP BY item_category
ORDER BY revenue DESC;

-- name: top_products_by_revenue
-- Purpose: Top-10 products by revenue with DENSE_RANK (no gaps when products tie).
SELECT item_id, item_name, item_category,
       ROUND(SUM(item_revenue), 2)                          AS revenue,
       SUM(quantity)                                        AS units,
       DENSE_RANK() OVER (ORDER BY SUM(item_revenue) DESC)  AS revenue_rank
FROM order_items
GROUP BY item_id, item_name, item_category
ORDER BY revenue DESC, item_id
LIMIT 10;

-- name: top_product_per_category_by_revenue
-- Purpose: The best product in each category - ROW_NUMBER() partitioned by category.
WITH p AS (
    SELECT item_category, item_id, item_name, SUM(item_revenue) AS revenue
    FROM order_items
    GROUP BY item_category, item_id, item_name
), ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY item_category ORDER BY revenue DESC, item_id) AS rn FROM p
)
SELECT item_category, item_id, item_name, ROUND(revenue, 2) AS revenue
FROM ranked
WHERE rn = 1
ORDER BY revenue DESC;

-- name: monthly_revenue_growth
-- Purpose: Monthly revenue, orders and AOV with month-over-month growth using LAG().
WITH monthly AS (
    SELECT date(order_date, 'start of month') AS month_start,
           SUM(revenue)                       AS revenue,
           COUNT(*)                           AS orders
    FROM orders
    GROUP BY month_start
)
SELECT month_start,
       ROUND(revenue, 2)                                             AS revenue,
       orders,
       ROUND(revenue / orders, 4)                                    AS aov,
       ROUND(1.0 * revenue / LAG(revenue) OVER (ORDER BY month_start) - 1, 4) AS mom_growth
FROM monthly
ORDER BY month_start;

-- name: daily_revenue_7day_average
-- Purpose: Daily revenue with a trailing 7-day moving average (ROWS window frame) to smooth weekly seasonality.
WITH daily AS (
    SELECT order_date AS date, SUM(revenue) AS revenue, COUNT(*) AS orders
    FROM orders
    GROUP BY order_date
)
SELECT date,
       ROUND(revenue, 2) AS revenue,
       orders,
       ROUND(AVG(revenue) OVER (ORDER BY date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 2) AS revenue_7d_avg
FROM daily
ORDER BY date;

-- name: customer_segmentation_rfm
-- Purpose: RFM customer segmentation. NTILE(3) scores Recency, Frequency, Monetary 1 (low) to 3 (high);
-- segments are then assigned with transparent CASE rules. Recency is measured from the last day of data.
WITH bounds AS (
    SELECT MAX(order_date) AS as_of FROM orders
), rfm AS (
    SELECT o.user_id,
           CAST(julianday(b.as_of) - julianday(MAX(o.order_date)) AS INTEGER) AS recency_days,
           COUNT(*)        AS frequency,
           SUM(o.revenue)  AS monetary
    FROM orders o, bounds b
    GROUP BY o.user_id
), scored AS (
    SELECT *,
           NTILE(3) OVER (ORDER BY recency_days DESC) AS r_score,   -- more recent = higher score
           NTILE(3) OVER (ORDER BY frequency ASC, monetary ASC)  AS f_score,
           NTILE(3) OVER (ORDER BY monetary ASC)      AS m_score
    FROM rfm
), labelled AS (
    SELECT *,
           CASE
               WHEN frequency >= 2 AND r_score >= 2                  THEN 'Loyal / repeat'
               WHEN frequency >= 2                                   THEN 'At-risk repeat'
               WHEN r_score = 3 AND m_score >= 2                     THEN 'Recent high-value'
               WHEN r_score = 3                                      THEN 'Recent one-time'
               ELSE 'Lapsed one-time'
           END AS segment
    FROM scored
)
SELECT segment,
       COUNT(*)                          AS customers,
       ROUND(SUM(monetary), 2)           AS revenue,
       ROUND(AVG(monetary), 2)           AS avg_revenue_per_customer,
       ROUND(AVG(recency_days), 1)       AS avg_recency_days,
       ROUND(100.0 * SUM(monetary) / SUM(SUM(monetary)) OVER (), 2) AS pct_of_revenue
FROM labelled
GROUP BY segment
ORDER BY revenue DESC;

-- name: order_value_distribution
-- Purpose: Histogram of order values in fixed bands (useful for free-shipping-threshold decisions).
SELECT CASE
           WHEN revenue < 10  THEN '1) < 10'
           WHEN revenue < 25  THEN '2) 10-24.99'
           WHEN revenue < 50  THEN '3) 25-49.99'
           WHEN revenue < 100 THEN '4) 50-99.99'
           ELSE                    '5) 100+'
       END AS order_value_band,
       COUNT(*)                                          AS orders,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_of_orders,
       ROUND(SUM(revenue), 2)                            AS revenue
FROM orders
GROUP BY order_value_band
ORDER BY order_value_band;
