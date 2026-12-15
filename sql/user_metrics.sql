-- =============================================================================
-- USER BEHAVIOUR METRICS  (SQLite dialect; tables defined in database/schema.sql)
-- Every query is preceded by a "-- name:" marker so Python can load it by name
-- (database/connection.py -> run_named_query).
-- An "active user" on a day = a user with >= 1 session starting that UTC day.
-- =============================================================================

-- name: dau
-- Purpose: Daily Active Users - the basic heartbeat of the product.
SELECT session_date            AS date,
       COUNT(DISTINCT user_id) AS dau
FROM sessions
GROUP BY session_date
ORDER BY session_date;

-- name: wau
-- Purpose: Weekly Active Users, with weeks starting on Monday (matches the Python module).
-- The expression maps any date to the Monday of its week.
SELECT date(session_date, '-' || ((CAST(strftime('%w', session_date) AS INTEGER) + 6) % 7) || ' days') AS week_start,
       COUNT(DISTINCT user_id) AS wau
FROM sessions
GROUP BY week_start
ORDER BY week_start;

-- name: mau
-- Purpose: Monthly Active Users. Note MAU != sum of DAU: the same user is counted once per month.
SELECT date(session_date, 'start of month') AS month_start,
       COUNT(DISTINCT user_id)              AS mau
FROM sessions
GROUP BY month_start
ORDER BY month_start;

-- name: dau_mau_stickiness
-- Purpose: Stickiness over the last 30 days = average DAU / MAU. A CTE pins the window to the
-- latest date in the data; days with no activity would count as 0 (the divisor is fixed at 30).
WITH bounds AS (
    SELECT MAX(session_date) AS as_of FROM sessions
), win AS (
    SELECT s.user_id, s.session_date
    FROM sessions s, bounds b
    WHERE s.session_date > date(b.as_of, '-30 days')
), daily AS (
    SELECT session_date, COUNT(DISTINCT user_id) AS dau FROM win GROUP BY session_date
)
SELECT ROUND(SUM(dau) / 30.0, 2)                                   AS avg_dau,
       (SELECT COUNT(DISTINCT user_id) FROM win)                   AS mau,
       ROUND((SUM(dau) / 30.0) / (SELECT COUNT(DISTINCT user_id) FROM win), 4) AS stickiness
FROM daily;

-- name: new_vs_returning_daily
-- Purpose: Split each day's active users into NEW (first-ever active day is today) and RETURNING.
-- Uses the global first_seen_date from the users table, so filtering dates never relabels users.
WITH daily_users AS (
    SELECT DISTINCT session_date AS date, user_id FROM sessions
)
SELECT d.date,
       SUM(CASE WHEN d.date  = u.first_seen_date THEN 1 ELSE 0 END) AS new_users,
       SUM(CASE WHEN d.date  > u.first_seen_date THEN 1 ELSE 0 END) AS returning_users,
       COUNT(*)                                                      AS total
FROM daily_users d
JOIN users u USING (user_id)
GROUP BY d.date
ORDER BY d.date;

-- name: sessions_per_user_distribution
-- Purpose: How many users had 1, 2, 3... sessions. Window SUM() OVER () turns counts into shares.
WITH per_user AS (
    SELECT user_id, COUNT(*) AS n_sessions FROM sessions GROUP BY user_id
)
SELECT n_sessions                                                    AS sessions,
       COUNT(*)                                                      AS users,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)            AS pct_of_users
FROM per_user
GROUP BY n_sessions
ORDER BY n_sessions;

-- name: engagement_by_device
-- Purpose: Sessions per user and events per session by device (device-wise behaviour).
SELECT device_category,
       COUNT(*)                                         AS sessions,
       COUNT(DISTINCT user_id)                          AS users,
       ROUND(1.0 * COUNT(*) / COUNT(DISTINCT user_id), 3) AS sessions_per_user,
       ROUND(AVG(n_events), 3)                          AS events_per_session,
       ROUND(100.0 * SUM(has_view_item) / COUNT(*), 2)  AS pct_sessions_with_product_view
FROM sessions
GROUP BY device_category
ORDER BY sessions DESC;

-- name: top_viewed_products
-- Purpose: Most viewed products, ranked with a window function (ties share a rank).
SELECT item_id, item_name, item_category,
       COUNT(*)                                       AS views,
       COUNT(DISTINCT user_id)                        AS unique_viewers,
       RANK() OVER (ORDER BY COUNT(*) DESC)           AS view_rank
FROM event_items
WHERE event_name = 'view_item'
GROUP BY item_id, item_name, item_category
ORDER BY views DESC, item_id
LIMIT 20;

-- name: top_viewed_product_per_category
-- Purpose: Window-function ranking inside groups - the 3 most viewed products in every category.
WITH v AS (
    SELECT item_category, item_id, item_name, COUNT(*) AS views
    FROM event_items
    WHERE event_name = 'view_item'
    GROUP BY item_category, item_id, item_name
), ranked AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY item_category ORDER BY views DESC, item_id) AS rn
    FROM v
)
SELECT item_category, rn AS rank_in_category, item_id, item_name, views
FROM ranked
WHERE rn <= 3
ORDER BY item_category, rn;
