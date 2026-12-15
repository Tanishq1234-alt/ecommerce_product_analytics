# E-commerce Product Analytics: User Behaviour, Conversion, Retention & Revenue Intelligence

An end-to-end product-analytics platform: a reproducible ingestion pipeline, a SQLite analytical warehouse, six analytics modules,
33 documented SQL queries, a seven-page Streamlit dashboard, and a 95-test pytest suite. It is built to be demonstrated and *defended*
in a Product Analyst interview: every metric is defined, every analytical decision is explained, and measured facts are kept separate from
hypotheses and estimates.

> ### Data provenance: read this
> The intended dataset is the **Google Analytics 4 BigQuery e-commerce sample**. The environment this project was built in could not reach
> BigQuery, so the **bundled demo runs on clearly labelled synthetic data** in the identical schema (`data/sample/`). Every dashboard page
> shows a banner while synthetic data is loaded. **All numbers in this README, in the screenshots and in `docs/business_findings.md` come from
> that synthetic data; they are illustrative, not real-world findings.** To use the real dataset, see [Use the real GA4 data](#use-the-real-ga4-data).

## Business problem
An e-commerce team needs to know how users behave, where shoppers abandon, which products and channels earn money, whether customers come back,
and whether product changes actually improve conversion, and it needs those answers in a form it can act on.

## Objectives
1. Engagement: DAU/WAU/MAU, new vs returning users, sessions per user, events per session, most-viewed products.
2. Funnel: session start -> product view -> add to cart -> begin checkout -> purchase, with drop-offs by device and channel.
3. Retention: day 1/7/30, weekly and monthly cohorts, repeat purchase, churn with a defined inactivity window.
4. Revenue: de-duplicated orders, AOV, revenue per user / per buyer, category and product revenue, repeat revenue.
5. Marketing: users, sessions, purchases, conversion, revenue and ARPU by channel; CAC/ROAS only when spend exists.
6. Experimentation: a correctly interpreted two-proportion test for a checkout experiment.
7. Recommendations: findings turned into actions, each with problem, evidence, cause, fix, impact and KPI.

## Screenshots (synthetic demo data)
| | |
|---|---|
| ![Overview](screenshots/01_executive_overview.png) | ![Behaviour](screenshots/02_user_behaviour.png) |
| ![Funnel](screenshots/03_conversion_funnel.png) | ![Retention](screenshots/04_customer_retention.png) |
| ![Revenue](screenshots/05_revenue_marketing.png) | ![A/B](screenshots/06_ab_testing.png) |
| ![Recommendations](screenshots/07_recommendations.png) | |

## Technology stack
Python 3, pandas, NumPy, SciPy, Matplotlib, Seaborn (dependency available for notebooks), SQLite (SQL with CTEs and window functions),
Streamlit, Plotly, pytest.

## Architecture
```
app.py                     Streamlit entry point (sidebar nav + global filters)
config.py                  paths, funnel stages, churn window, alpha, palette
requirements.txt
data/{raw,processed,sample}
database/                  schema.sql, connection.py (named-query loader)
ingestion/
  load_data.py             read CSV(.gz), validate schema, source metadata
  clean_data.py            cleaning rules -> events/sessions/users/orders/order_items
  pipeline.py              raw -> clean -> SQLite (+ data-quality report)
  generate_demo_data.py    SYNTHETIC data generator (fault-injecting)
  bigquery_export.sql      query that flattens the real GA4 sample to CSV
analytics/                 user, funnel, retention, revenue, marketing, ab_testing,
                           recommendations (pure pandas/scipy; no Streamlit)
sql/                       user_metrics, funnel_analysis, cohort_analysis,
                           revenue_analysis, marketing_analysis (33 named queries)
dashboard/                 one module per page + theme, components, data layer
tests/                     95 tests
docs/                      data_dictionary, metric_definitions,
                           analytical_methodology, business_findings
```
Design choices: analytics are pure functions over DataFrames (testable without a UI); SQL files mirror the Python modules and a test asserts the
SQL and Python results agree; methodological choices live in `config.py`.

## Installation (Windows PowerShell; the same commands work on macOS/Linux)
```powershell
cd ecommerce_product_analytics
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```
(If script execution is blocked: `Set-ExecutionPolicy -Scope Process Bypass`, or use `.\.venv\Scripts\activate.bat` in cmd.)

## Run
```powershell
# 1. Build the database (uses data/raw/*.csv if present, otherwise the bundled synthetic sample)
python -m ingestion.pipeline

# 2. Launch the dashboard
streamlit run app.py

# 3. Run the tests
python -m pytest
```
Optional: `python -m ingestion.generate_demo_data --users 20000 --seed 42` regenerates the synthetic sample.

## Use the real GA4 data
1. In the BigQuery console run `ingestion/bigquery_export.sql` (read its header first: it was written against the documented schema but not
   executed by the author), and export the result as CSV into `data/raw/`.
2. `python -m ingestion.pipeline` then `streamlit run app.py`. The synthetic banner disappears automatically.
3. Note: in the real export, `traffic_source` is the user's *first-touch* source, so session channel and acquisition channel coincide.
4. Optional CAC/ROAS: add `data/raw/marketing_spend.csv` (`channel,spend`) or upload it on the Revenue and marketing page.

## Dashboard walkthrough
| Page | What it answers |
|---|---|
| Executive overview | KPI cards (users, DAU/MAU, purchases, conversion, revenue, AOV, returning customers), trends, device and channel mix, data-quality panel |
| User behaviour | Active users (day/week/month), new vs returning, engagement trend, top viewed products, device behaviour, distributions |
| Conversion funnel | Session or user funnel, step conversion and drop-off, biggest-leak callout, device and channel comparisons with confidence intervals |
| Customer retention | Day-1/7/30 KPIs, weekly/monthly cohort heatmap, retention curve and trend, repeat purchase, churn with an adjustable window |
| Revenue and marketing | Revenue and AOV trends, order-value histogram, category Pareto, top products, session vs acquisition channel value, CAC/ROAS gate |
| A/B testing | Hypotheses, simulated (labelled) or uploaded experiment, lift, p-value, CI, SRM check, power, verdict, business interpretation |
| Product recommendations | Rule-generated recommendations with measured / hypothesis / estimate badges and priority |

Sidebar filters (date, device, channel, country) apply to every page.

## Key analytical decisions (the interview talking points)
* **Orders = unique `transaction_id`**, not purchase rows (rows are event x item and tags re-fire). Untrackable purchases are quarantined, and order
  revenue reconciles to item revenue.
* **Cumulative session-level funnel**, so counts can never rise down the funnel and conversion never exceeds 100%.
* **Right-censored retention**: users too new to observe day N are excluded, not counted as lost; unobservable cohort cells are blank, not 0.
* **Two channel lenses**: session channel (what converts now) vs acquisition channel (who is valuable), never mixed.
* **No CAC/ROAS without spend**, and the page says exactly what file would enable them.
* **A/B verdicts never rest on the point estimate**: significance, CI, SRM and power are all shown; "not significant" is "inconclusive".
* **Segment findings need volume** (>= 500 sessions) and non-overlapping intervals before becoming a recommendation.
* Full reasoning: [`docs/analytical_methodology.md`](docs/analytical_methodology.md); formulas: [`docs/metric_definitions.md`](docs/metric_definitions.md).

## Key findings (synthetic demo data; illustrative only)
Overall session conversion 4.69%; the biggest funnel leak is product view -> add to cart (79.1% drop-off); mobile converts at 2.38% vs desktop 7.53%;
email and direct traffic convert best, display and organic social worst; 12.3% of buyers purchase again; 80.8% of revenue comes from 20% of products.
The generator *plants* several of these effects, so they demonstrate that the pipeline recovers known truths, **not** discoveries about a real business.
See [`docs/business_findings.md`](docs/business_findings.md) for the full recommendation set.

## Testing
`python -m pytest` runs 95 tests: hand-computed expected values on a small fixture (DAU/WAU/MAU, new vs returning, funnel counts, day-N retention,
cohorts, repeat purchase, churn, revenue and category aggregation), cleaning rules (duplicates, missing values, re-fired purchases, imputed
timestamps and the regression that came out of it), A/B statistics checked against `scipy` and textbook values (including simulated false-positive
rate and power), empty-dataset edge cases, and **SQL-vs-Python consistency** for the key queries.

## Limitations
* Synthetic demo data only in this build; the real-data path is provided but was not run here (BigQuery unreachable).
* Pseudonymous ids are per browser/device: cross-device behaviour, and so true customer counts, are not observable.
* The real GA4 export has first-touch source only; per-session attribution and multi-touch attribution are not possible.
* The 3-month window is short for repeat-purchase and cohort conclusions; ARPU is revenue to date, not LTV.
* No spend, margin or cost data: no CAC/ROAS, no profitability.
* Observational data: findings are associations; only the (simulated) experiment illustrates causal inference.
* UTC days differ slightly from GA4's property-timezone reports; the A/B module analyses simulated or uploaded data, not events from the warehouse.

## Future improvements
Run on the real GA4 export and regenerate findings; session-scoped attribution if the data allows; sequential testing and CUPED variance reduction;
LTV with a longer window; PostgreSQL backend; scheduled pipeline with data-quality alerts; cross-device identity if user ids become available.
