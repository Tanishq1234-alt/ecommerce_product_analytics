-- =============================================================================
-- MARKETING CHANNEL ANALYTICS
-- Two views: SESSION channel (where activity came from) and ACQUISITION channel
-- (a user's first-touch channel). CAC / ROAS are not computed: the dataset has no spend.
-- =============================================================================

-- name: session_channel_performance
-- Purpose: Sessions, users, purchases, conversion and revenue by the channel of the session.
-- Orders are joined to the session they were placed in, so each order is counted once.
WITH s AS (
    SELECT channel, COUNT(*) AS sessions, COUNT(DISTINCT user_id) AS users, SUM(has_purchase) AS purchasing_sessions
    FROM sessions
    GROUP BY channel
), o AS (
    SELECT s.channel, COUNT(*) AS purchases, SUM(o.revenue) AS revenue
    FROM orders o
    JOIN sessions s USING (session_id)
    GROUP BY s.channel
)
SELECT s.channel, s.users, s.sessions,
       COALESCE(o.purchases, 0)                                  AS purchases,
       s.purchasing_sessions,
       ROUND(1.0 * s.purchasing_sessions / s.sessions, 4)        AS conversion_rate,
       ROUND(COALESCE(o.revenue, 0), 2)                          AS revenue,
       ROUND(COALESCE(o.revenue, 0) / s.sessions, 4)             AS revenue_per_session
FROM s
LEFT JOIN o USING (channel)
ORDER BY revenue DESC;

-- name: acquisition_channel_value
-- Purpose: Value of users by first-touch channel: users, purchasers, ARPU and share of revenue
-- (revenue to date, so earlier-acquired channels have had longer to earn).
WITH u AS (
    SELECT acquisition_channel, COUNT(*) AS users FROM users GROUP BY acquisition_channel
), r AS (
    SELECT us.acquisition_channel,
           COUNT(DISTINCT o.user_id) AS purchasers,
           COUNT(*)                  AS orders,
           SUM(o.revenue)            AS revenue
    FROM orders o
    JOIN users us USING (user_id)
    GROUP BY us.acquisition_channel
)
SELECT u.acquisition_channel, u.users,
       COALESCE(r.purchasers, 0)                                   AS purchasers,
       ROUND(1.0 * COALESCE(r.purchasers, 0) / u.users, 4)         AS user_conversion_rate,
       COALESCE(r.orders, 0)                                       AS orders,
       ROUND(COALESCE(r.revenue, 0), 2)                            AS revenue,
       ROUND(COALESCE(r.revenue, 0) / u.users, 4)                  AS arpu,
       ROUND(100.0 * COALESCE(r.revenue, 0) / SUM(COALESCE(r.revenue, 0)) OVER (), 2) AS pct_of_revenue
FROM u
LEFT JOIN r USING (acquisition_channel)
ORDER BY arpu DESC;

-- name: channel_conversion_ranking
-- Purpose: Rank channels by conversion using window functions. Only channels with >= 500 sessions are
-- ranked, so tiny channels cannot top the list on noise. PERCENT_RANK shows relative position.
WITH c AS (
    SELECT channel, COUNT(*) AS sessions, SUM(has_purchase) AS purchasing_sessions,
           1.0 * SUM(has_purchase) / COUNT(*) AS conversion_rate
    FROM sessions
    GROUP BY channel
    HAVING COUNT(*) >= 500
)
SELECT channel, sessions, purchasing_sessions,
       ROUND(conversion_rate, 4)                                AS conversion_rate,
       RANK() OVER (ORDER BY conversion_rate DESC)              AS conversion_rank,
       ROUND(conversion_rate / (SELECT AVG(conversion_rate) FROM c), 2) AS vs_avg_channel_index,
       ROUND(PERCENT_RANK() OVER (ORDER BY conversion_rate), 3) AS percent_rank
FROM c
ORDER BY conversion_rank;

-- name: device_conversion
-- Purpose: Device-wise conversion, with each device's share of traffic and of purchases.
SELECT device_category,
       COUNT(*)                                                         AS sessions,
       SUM(has_purchase)                                                AS purchasing_sessions,
       ROUND(1.0 * SUM(has_purchase) / COUNT(*), 4)                     AS conversion_rate,
       ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2)               AS pct_of_sessions,
       ROUND(100.0 * SUM(has_purchase) / SUM(SUM(has_purchase)) OVER (), 2) AS pct_of_purchasing_sessions
FROM sessions
GROUP BY device_category
ORDER BY conversion_rate DESC;

-- name: weekly_conversion_trend
-- Purpose: Weekly session conversion with week-over-week change in percentage points (LAG).
WITH w AS (
    SELECT date(session_date, '-' || ((CAST(strftime('%w', session_date) AS INTEGER) + 6) % 7) || ' days') AS week_start,
           COUNT(*) AS sessions, SUM(has_purchase) AS purchasing_sessions
    FROM sessions
    GROUP BY week_start
)
SELECT week_start, sessions, purchasing_sessions,
       ROUND(1.0 * purchasing_sessions / sessions, 4) AS conversion_rate,
       ROUND(100.0 * (1.0 * purchasing_sessions / sessions
             - LAG(1.0 * purchasing_sessions / sessions) OVER (ORDER BY week_start)), 3) AS wow_change_pp
FROM w
ORDER BY week_start;
