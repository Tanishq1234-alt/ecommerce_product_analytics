-- =============================================================================
-- RETENTION, COHORTS, REPEAT PURCHASE, CHURN
-- Cohort = period of a user's first-ever active day (users.first_seen_date).
-- Day-N retention is "exact day": active on cohort day + N. Users too new to be observed
-- (cohort day + N after the last day of data) are excluded from numerator AND denominator.
-- =============================================================================

-- name: day_n_retention
-- Purpose: Day 1 / Day 7 / Day 30 retention in one query. CROSS JOIN against a VALUES list
-- replicates every user for each N; a LEFT JOIN to the activity set finds who came back.
WITH activity AS (
    SELECT DISTINCT user_id, session_date AS d FROM sessions
), bounds AS (
    SELECT MAX(session_date) AS as_of FROM sessions
), n_days(n) AS (
    VALUES (1), (7), (30)
), eligible AS (
    SELECT u.user_id, nd.n, date(u.first_seen_date, '+' || nd.n || ' days') AS target_day
    FROM users u
    CROSS JOIN n_days nd
    CROSS JOIN bounds b
    WHERE date(u.first_seen_date, '+' || nd.n || ' days') <= b.as_of
)
SELECT e.n                                              AS day_n,
       COUNT(*)                                         AS eligible_users,
       COUNT(a.user_id)                                 AS retained_users,
       ROUND(1.0 * COUNT(a.user_id) / COUNT(*), 4)      AS retention
FROM eligible e
LEFT JOIN activity a ON a.user_id = e.user_id AND a.d = e.target_day
GROUP BY e.n
ORDER BY e.n;

-- name: weekly_cohort_retention
-- Purpose: Weekly cohort x week-offset retention (long format; pivot in BI / pandas for the heatmap).
-- cohort_size uses a window SUM so each row carries its denominator.
WITH user_cohort AS (
    SELECT user_id,
           date(first_seen_date, '-' || ((CAST(strftime('%w', first_seen_date) AS INTEGER) + 6) % 7) || ' days') AS cohort_week
    FROM users
), activity AS (
    SELECT DISTINCT user_id,
           date(session_date, '-' || ((CAST(strftime('%w', session_date) AS INTEGER) + 6) % 7) || ' days') AS active_week
    FROM sessions
), cohort_sizes AS (
    SELECT cohort_week, COUNT(*) AS cohort_size FROM user_cohort GROUP BY cohort_week
), retained AS (
    SELECT c.cohort_week,
           CAST((julianday(a.active_week) - julianday(c.cohort_week)) / 7 AS INTEGER) AS week_offset,
           COUNT(DISTINCT a.user_id) AS active_users
    FROM user_cohort c
    JOIN activity a ON a.user_id = c.user_id AND a.active_week >= c.cohort_week
    GROUP BY c.cohort_week, week_offset
)
SELECT r.cohort_week, s.cohort_size, r.week_offset, r.active_users,
       ROUND(1.0 * r.active_users / s.cohort_size, 4) AS retention
FROM retained r
JOIN cohort_sizes s USING (cohort_week)
ORDER BY r.cohort_week, r.week_offset;

-- name: monthly_cohort_retention
-- Purpose: Monthly cohort x month-offset retention.
WITH user_cohort AS (
    SELECT user_id, date(first_seen_date, 'start of month') AS cohort_month FROM users
), activity AS (
    SELECT DISTINCT user_id, date(session_date, 'start of month') AS active_month FROM sessions
), cohort_sizes AS (
    SELECT cohort_month, COUNT(*) AS cohort_size FROM user_cohort GROUP BY cohort_month
), retained AS (
    SELECT c.cohort_month,
           (CAST(strftime('%Y', a.active_month) AS INTEGER) - CAST(strftime('%Y', c.cohort_month) AS INTEGER)) * 12
         + (CAST(strftime('%m', a.active_month) AS INTEGER) - CAST(strftime('%m', c.cohort_month) AS INTEGER)) AS month_offset,
           COUNT(DISTINCT a.user_id) AS active_users
    FROM user_cohort c
    JOIN activity a ON a.user_id = c.user_id AND a.active_month >= c.cohort_month
    GROUP BY c.cohort_month, month_offset
)
SELECT r.cohort_month, s.cohort_size, r.month_offset, r.active_users,
       ROUND(1.0 * r.active_users / s.cohort_size, 4) AS retention
FROM retained r
JOIN cohort_sizes s USING (cohort_month)
ORDER BY r.cohort_month, r.month_offset;

-- name: repeat_purchase_rate
-- Purpose: Share of purchasing customers with 2+ orders. orders is already one row per unique
-- transaction_id, so COUNT(*) per customer is a true order count (not purchase-event rows).
WITH per_customer AS (
    SELECT user_id, COUNT(*) AS n_orders FROM orders GROUP BY user_id
)
SELECT COUNT(*)                                                     AS customers,
       SUM(CASE WHEN n_orders >= 2 THEN 1 ELSE 0 END)               AS repeat_customers,
       ROUND(1.0 * SUM(CASE WHEN n_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 4) AS repeat_purchase_rate
FROM per_customer;

-- name: purchase_frequency
-- Purpose: Distribution of customers by number of orders, with running (cumulative) share.
WITH per_customer AS (
    SELECT user_id, COUNT(*) AS n_orders FROM orders GROUP BY user_id
)
SELECT n_orders AS orders_placed,
       COUNT(*) AS customers,
       ROUND(1.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 4)                                   AS share,
       ROUND(1.0 * SUM(COUNT(*)) OVER (ORDER BY n_orders) / SUM(COUNT(*)) OVER (), 4)     AS cumulative_share
FROM per_customer
GROUP BY n_orders
ORDER BY n_orders;

-- name: days_between_orders
-- Purpose: Time between a customer's consecutive orders (LAG over each customer's order history).
WITH gaps AS (
    SELECT user_id, order_number,
           julianday(order_ts) - julianday(LAG(order_ts) OVER (PARTITION BY user_id ORDER BY order_ts)) AS days_since_prev
    FROM orders
)
SELECT order_number          AS order_n,
       COUNT(*)              AS orders,
       ROUND(AVG(days_since_prev), 2) AS avg_days_since_previous_order
FROM gaps
WHERE days_since_prev IS NOT NULL
GROUP BY order_number
ORDER BY order_number;

-- name: user_churn_30d
-- Purpose: Churn = no session in the last 30 days of data. Only users first seen >= 30 days before
-- the end of data are eligible (younger users have not had a full window yet).
WITH bounds AS (
    SELECT MAX(session_date) AS as_of FROM sessions
)
SELECT COUNT(*)                                                                    AS eligible_users,
       SUM(CASE WHEN u.last_seen_date <= date(b.as_of, '-30 days') THEN 1 ELSE 0 END) AS churned_users,
       ROUND(1.0 * SUM(CASE WHEN u.last_seen_date <= date(b.as_of, '-30 days') THEN 1 ELSE 0 END) / COUNT(*), 4) AS churn_rate
FROM users u, bounds b
WHERE u.first_seen_date <= date(b.as_of, '-30 days');
