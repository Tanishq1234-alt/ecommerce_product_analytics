# Metric definitions

All day boundaries are **UTC calendar days**. "Active" means at least one session started that day.

## User behaviour
| Metric | Definition |
|---|---|
| DAU / WAU / MAU | Distinct users with a session on a day / ISO week (Mon-Sun) / calendar month. MAU is *not* the sum of DAU. |
| DAU / MAU (stickiness) | Average DAU over the last 30 days of data / distinct users active in those 30 days. Days with no activity count as 0. |
| New vs returning (daily) | A user is **new** on their first-ever active day (global, so date filters never relabel users) and **returning** on every later active day. Shown daily only: summing daily counts into weeks would double-count people. |
| Sessions per user | Sessions / distinct users in scope. |
| Events per session | Mean `n_events` per session (distinct de-duplicated events). |
| Product views | Count of `view_item` events. |
| Cart-per-view (product) | `add_to_cart` events / `view_item` events for that product. An engagement ratio, not a conversion rate. |

## Funnel
Session-level and **cumulative**: a session counts at stage *k* only if it also reached stages 1..k-1.
| Metric | Definition |
|---|---|
| Stage count | Sessions reaching the stage (stage 1 = every session). |
| Step conversion | count(k) / count(k-1). |
| Drop-off | 1 - step conversion. |
| Overall conversion | purchasing sessions / all sessions (cumulative definition). |
| Biggest drop-off | The transition with the highest *relative* drop-off; the largest *absolute* loss is reported alongside because they can differ. |
| User-level funnel | Same, with a user reaching a stage if **any** of their sessions did. |
| Confidence interval | Wilson score interval, 95%. |

## Retention
| Metric | Definition |
|---|---|
| Cohort | Period (day / ISO week / month) of a user's first-ever active day. |
| Day-N retention | Among users with `first day + N <= last day of data`, share with a session on **exactly** `first day + N`. Too-young users are excluded from numerator and denominator. |
| Period cohort retention | Share of a cohort active in period offset *k*. Unobservable offsets are blank (NaN), never 0. |
| Repeat purchase rate | Customers with >= 2 orders / customers with >= 1 order. |
| Returning customer % | Buyers in scope with at least one order that is not their first-ever order / buyers in scope. Equals repeat purchase rate on the full date range. |
| Churn (users) | No session in the last **30 days** of data (adjustable 7-60 on the page), among users first seen at least that long before the end of data. |
| Churn (customers) | Buyers whose last order is >= window days before the end of data, among buyers whose first order is at least a window old. |

## Revenue
| Metric | Definition |
|---|---|
| Order | One unique `transaction_id`. |
| Order revenue | `purchase_revenue` of the purchase event taken **once per order**; falls back to sum(price x quantity) of its items if missing. |
| Total revenue / Total orders | Sum of order revenue / count of orders. |
| AOV | Total revenue / total orders. |
| Revenue per user | Total revenue / all active users in scope (not only buyers). |
| Revenue per purchasing customer | Total revenue / distinct buyers. |
| Repeat-purchase revenue | Revenue of orders with `order_number > 1` (counted over the customer's whole history). |
| Category / product revenue | Sum of price x quantity of order items; reconciles to order revenue (checked in the data-quality report). |

## Marketing
| Metric | Definition |
|---|---|
| Session channel metrics | Sessions, users, purchases, conversion and revenue grouped by the channel of the session (the order is attributed to the session it was placed in). |
| Acquisition channel metrics | Users grouped by the channel of their **first** session; revenue is *to date* (all their orders), so earlier-acquired channels have had longer to earn. |
| ARPU by channel | Acquisition-channel revenue / users acquired through it. |
| CAC, ROAS | CAC = spend / acquired users; ROAS = revenue / spend. **Only computed when spend data is supplied** (`data/raw/marketing_spend.csv` or upload). The GA4 sample has none. |

## Experimentation
| Metric | Definition |
|---|---|
| Absolute lift | p_treatment - p_control (shown in percentage points). |
| Relative lift | (p_t - p_c) / p_c. |
| Test | Two-proportion z-test, **pooled** SE, two-sided, alpha = 0.05. |
| Confidence interval | For the absolute difference, **unpooled** SE, 95%. |
| SRM check | Chi-square goodness of fit of arm sizes vs the planned split; flagged at p < 0.001. |
| Sample size / MDE | Standard normal-approximation formulas, two-sided, power 80%. |
