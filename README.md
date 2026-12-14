# Delivery Performance Analyzer

**English** · [Türkçe](README.tr.md)

**Upload an order export (CSV or Excel), and get an on-time delivery dashboard, plain-English findings and a PDF report in under a minute.**

**Live app:** [delivery-performance-analyzer.streamlit.app](https://delivery-performance-analyzer.streamlit.app/) · **Sample report:** [docs/sample_report_olist.pdf](docs/sample_report_olist.pdf)

![Findings and KPIs](docs/dashboard_findings.png)

Most stores know their on-time rate. Few know **what a late order costs them**, **where** their promises break, or **why**. This tool answers those three questions from any order export with four date and ID columns, and explains the answer in sentences, not just charts.

## What it does

1. **Reads messy real-world exports.** It takes CSV or Excel (.xlsx) files and picks the sheet that holds the orders. For CSV it detects comma, semicolon or tab separators and UTF-8 or Windows-Turkish encodings. It reads dates as `2024-03-15`, `15.03.2024 14:30`, `03/15/2024`, `12 Temmuz 2024` or Excel serial numbers, and accepts comma decimals such as `4,5`.
2. **Matches your columns automatically.** It recognises English and Turkish headers (`Order Date`, `Sipariş Tarihi`, `Tahmini Teslim Tarihi`, `Kargo Firması`, …) and Olist's raw names, and you can correct any match.
3. **Cleans and explains.** Undelivered orders, duplicates and impossible dates are left out and counted, each with its reason.
4. **Writes the story.** It generates findings with numbers and a suggested action, using only the findings your data actually supports.
5. **Shows where and when.** You get the delay distribution, the review cost, a weekly or monthly trend, and breakdowns by region, seller/carrier and category.
6. **Exports.** You can download a 3-page PDF for managers and the cleaned data as a CSV.

| Charts | Breakdown |
| --- | --- |
| ![Charts](docs/dashboard_charts.png) | ![Breakdown](docs/dashboard_breakdown.png) |

## Use it with your own data

One row per order. Only the first four columns are required; each optional column unlocks another section of the dashboard and the report.

| Column | Required | Meaning | Unlocks |
| --- | --- | --- | --- |
| `order_id` | yes | Unique order number | |
| `order_date` | yes | When the order was placed | |
| `promised_date` | yes | Delivery date promised to the customer | |
| `delivered_date` | yes | When it actually arrived (blank = not delivered yet) | |
| `region` | no | State, province or city | Region breakdown and filter |
| `review_score` | no | Customer rating, 1-5 | What lateness costs in reviews |
| `category` | no | Product category | Category breakdown |
| `seller_id` | no | Seller, warehouse or carrier | Seller/carrier breakdown |

Your columns don't need these names: the app suggests a match for each field. Excel workbooks work as they are: real Excel date cells are read directly, and you can switch sheets in the sidebar. Start from the [empty template](data/sample/template.csv) if you build the file by hand. The file is processed in memory for your session only and is not stored.

![Column matching with a Turkish Excel export](docs/upload_column_matching.png)
<sub>Column matching on a Turkish Excel export with two sheets (synthetic test file).</sub>

## Case study: what the Olist data shows

The demo uses about 96,000 delivered orders from [Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), a Brazilian marketplace (2016-2018). The full analysis is in [notebooks/02_olist_case_study.ipynb](notebooks/02_olist_case_study.ipynb).

**1. A late order costs about 2 review stars.** Late orders average **2.27** stars against **4.29** for on-time orders. Late orders are only **6.8%** of deliveries but produce **32.5%** of all 1-2 star reviews.

**2. The promise, not the distance, explains the late rate.** State late rates range from **2.8%** to **21.4%**. They follow the *promise buffer* (promised lead time minus actual delivery time; r = **−0.68**) far more than delivery time itself (r = **+0.32**). Alagoas and Amazonas take about the same time to deliver to, yet Alagoas is late **nearly 8x** as often, because its customers were promised 33 days instead of 46.

**3. Lateness comes in waves, because promises do not adapt.** The weekly late rate ranged from **0.4%** to **26.3%**. In Feb-Mar 2018 deliveries slowed by about 5 days while promises stayed where they were.

![Review score by delay](notebooks/figures/01_review_by_delay.png)

## The PDF report

| Page 1: KPIs and findings | Page 2: delay, reviews, trend | Page 3: where lateness happens |
| --- | --- | --- |
| ![](docs/report_page1.png) | ![](docs/report_page2.png) | ![](docs/report_page3.png) |

## How the numbers are calculated

- **Late:** delivered after the promised date, in calendar days. Arriving on the promised day counts as on time.
- **Promise buffer:** promised lead time minus actual delivery time. A small buffer leaves no room for a slow week.
- **Trend:** weekly when the typical week has 30 or more orders, otherwise monthly. Trailing periods that look cut off by the export, and isolated early periods, are left out.
- **Rankings:** groups with fewer than 30 orders are listed but not ranked.
- **"Where lateness concentrates":** the group with the most late orders above what the overall rate would predict. It is shown only when that group is at least 1.3x the overall rate and accounts for at least 2% of all late orders.

## Run it locally

```bash
git clone https://github.com/deniz-atabey/delivery-performance-analyzer.git
cd delivery-performance-analyzer
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

For the tests and notebooks, run `pip install -r requirements-dev.txt` and then `pytest` (83 tests). To rebuild the demo file, download the Olist CSVs into `data/raw/` and run `notebooks/01_prepare_olist.ipynb`.

## Project structure

```
app.py                 Streamlit app
core/schema.py         standard columns + English/Turkish header aliases
core/loader.py         CSV/Excel reading, column matching, date parsing, cleaning
core/metrics.py        all calculations (pure functions)
core/insights.py       plain-English findings (shared by app and PDF)
core/charts.py         Plotly charts
core/report.py         PDF report (fpdf2 + matplotlib)
notebooks/             Olist preparation and case study
tests/                 pytest suite (metrics, loader, report, app smoke test)
```

## Built with

Python 3.11 · pandas · Streamlit · Plotly · matplotlib · fpdf2 · openpyxl · pytest

## Data and license

Code: MIT ([LICENSE](LICENSE)). The demo file `data/sample/olist_demo.csv` is derived from the [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce), licensed [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). It is reshaped to one row per order and is shared under the same license.
