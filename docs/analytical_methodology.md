# Analytical methodology and key decisions

Written so that each choice can be defended in an interview: *what* was decided, *why*, and *what it costs*.

## 1. Data source and provenance
* **Intended source:** the public GA4 e-commerce sample (`bigquery-public-data.ga4_obfuscated_sample_ecommerce`, 2020-11-01 to 2021-01-31).
  The query that flattens it is `ingestion/bigquery_export.sql`.
* **What was actually used in this build:** the build environment could not reach BigQuery or the Google documentation site, so the
  shipped demo runs on **synthetic data** (`ingestion/generate_demo_data.py`) in the identical schema. This is declared in the sidecar
  `.meta.json`, in the database (`data_source.is_synthetic`) and in banners on every dashboard page. Nothing was silently substituted.
* The pipeline switches to real data simply by placing the exported CSV in `data/raw/`; no code changes.
* The generator injects data-quality faults (re-fired purchases, missing transaction ids, duplicate rows, missing devices, missing
  timestamps) so the cleaning code is exercised rather than trivially passing.

## 2. Units and time
* **Session** = `(user_pseudo_id, ga_session_id)` because `ga_session_id` is only unique within a user.
* **Day** = UTC calendar day of `event_timestamp`. A user whose session straddles midnight is counted on the day it started.
  GA4's own reports use the property timezone, so small differences from the GA4 UI are expected.
* Timestamps are parsed from microseconds; if missing, `event_date` (midnight) is used and the row is flagged `ts_imputed` so it never
  overrides a real timestamp.

## 3. Orders and revenue (the most error-prone part)
* The export has one row per event x item and purchase tags can re-fire. **Summing purchase rows overstates revenue** by the item count and
  by re-fires. Orders are therefore built from **unique `transaction_id`**.
* Within a transaction, one row is kept per `(transaction_id, item_id)`, preferring real timestamps, then the earliest. De-duplicating per item
  (rather than "keep the earliest timestamp") fixed a bug found during development: a single row with an imputed timestamp had become the order's
  "earliest" event and caused its real item rows to be dropped. `tests/test_cleaning.py` has a regression test.
* Purchase events with no usable `transaction_id` cannot be de-duplicated, so they are **quarantined** (excluded and reported with their revenue)
  rather than guessed at.
* Revenue is reconciled: event-level `purchase_revenue` vs sum of item revenue per order; mismatches > 1% are counted in the quality report.

## 4. Funnel
* **Session-level and cumulative.** A session reaches a stage only if it reached all earlier ones. Without this, tracking gaps (a purchase with no
  `begin_checkout` event) can make a later stage larger than an earlier one and produce "conversion" above 100%.
* Stage 1 is every session even if `session_start` was not captured.
* A user-level view is offered for the question "what share of *people* ever buy"; the session view answers "what share of *visits* convert".
* "Biggest drop-off" uses the highest relative drop-off, and the page also reports the largest absolute loss, because they can point at different
  steps and a PM should see both.
* Segment conversion rates carry Wilson intervals so that small segments are not over-interpreted.

## 5. Retention
* **Exact-day** day-N retention (active on precisely day N) rather than "within N days". It is the convention used by most product teams and does not
  inflate with N. Cost: it is lower and noisier than "N-day rolling" retention.
* **Right-censoring:** users too new to have reached day N are excluded from both numerator and denominator. Counting them as "not retained"
  would bias recent cohorts downwards. Cohort-heatmap cells for periods that have not happened are blank, not 0.
* The retention page analyses users **acquired** in the selected range matching selected first-session attributes, followed to the end of the data,
  so the filters mean "which cohort", not "which days of activity".
* **Churn** needs an explicit inactivity window; 30 days is the default (adjustable). Only users old enough to have had a full window are judged.
  For a retailer with mostly one-time browsers, a very high churn rate is normal; compare *between* channels and over time.

## 6. Marketing
* Two lenses are kept separate on purpose: **session channel** (what traffic converts) and **acquisition channel** (which first-touch channel brings
  valuable users). Mixing them double-counts or mislabels.
* In the *real* GA4 export `traffic_source` is first-touch only, so the two lenses coincide there; this is documented in `bigquery_export.sql`.
* **CAC/ROAS are intentionally not computed**: there is no spend data. A banner explains what file would enable them.
* ARPU by acquisition channel is revenue to date, not fixed-window LTV; channels acquired earlier look better. Stated on the page.

## 7. Experimentation
* H0: p_t = p_c. H1: p_t != p_c (two-sided). alpha = 0.05, fixed before analysis.
* Pooled SE for the test (valid under H0), unpooled SE for the CI (valid under H1). The page shows both the p-value and the CI and the verdict never
  declares a winner from the point estimate: not significant -> "Inconclusive", with a power statement.
* A sample-ratio-mismatch check runs first; a failed SRM marks the experiment invalid.
* The experiment data on the dashboard is **simulated**, labelled as such, and the built-in true effect is shown so that the method (including its
  false-positive rate and power) can be demonstrated honestly. The test suite verifies ~5% false positives under the null and ~80% power at the
  computed sample size.

## 8. Recommendations
* Generated by rules from the filtered data (`analytics/recommendations.py`), not hand-written, so they change with the filters.
* Each separates **measured** evidence, **hypothesised** causes and **estimated** impact. Impact scenarios are simple sensitivities (e.g. +10%
  relative at one step, AOV and downstream steps unchanged), never forecasts.
* Guardrails against over-reading: segments need >= 500 sessions; a device gap needs a >= 1.25x ratio and non-overlapping 95% intervals.

## 9. What this project deliberately does not do
No machine learning, no multi-touch attribution, no LTV model, no causal claims from observational data. The data cannot support them, and
the brief asks for analytical fundamentals.
