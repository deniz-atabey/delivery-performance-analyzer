"""Delivery Performance Analyzer: Streamlit app.

Upload an order export (or use the Olist demo), confirm the column mapping,
and get an on-time delivery dashboard with plain-English findings.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from core import charts, insights, loader, metrics, report, schema

ROOT = Path(__file__).parent
DEMO_PATH = ROOT / "data" / "sample" / "olist_demo.csv"
TEMPLATE_PATH = ROOT / "data" / "sample" / "template.csv"
NONE = "(not in my file)"
DEMO, UPLOAD = "Demo data (Olist, Brazil)", "Upload my own file"
DIM_LABELS = {"region": "Region", "seller_id": "Seller", "category": "Category"}

st.set_page_config(page_title="Delivery Performance Analyzer", page_icon="📦", layout="wide")

st.markdown(
    """
    <style>
    .block-container {padding-top: 2rem; max-width: 1200px;}
    h1 {font-size: 2.1rem !important; margin-bottom: 0 !important;}
    .subtitle {color: #666; font-size: 1.05rem; margin: 0.2rem 0 1.4rem 0;}
    .insight {border: 1px solid #e6e8eb; border-left: 4px solid #257de0; border-radius: 8px;
              padding: 0.9rem 1.1rem; height: 100%; background: #fff;}
    .insight.late {border-left-color: #f47230;}
    .insight h4 {margin: 0 0 0.4rem 0; font-size: 1.05rem; color: #191919;}
    .insight p {margin: 0 0 0.4rem 0; color: #333; font-size: 0.93rem; line-height: 1.45;}
    .insight .action {color: #257de0; font-weight: 600; font-size: 0.9rem; margin: 0;}
    div[data-testid="stMetric"] {background: #f5f7fa; border-radius: 8px; padding: 0.8rem 1rem;}
    div[data-testid="stMetricLabel"] p {color: #666; font-size: 0.85rem;}
    .section-note {color: #666; font-size: 0.92rem; margin-top: -0.6rem;}
    </style>
    """,
    unsafe_allow_html=True,
)


# --- data loading (cached) -----------------------------------------------------

@st.cache_data(show_spinner="Loading demo data…")
def load_demo() -> loader.LoadResult:
    raw = loader.read_csv(str(DEMO_PATH))
    return loader.load(raw, loader.suggest_mapping(list(raw.columns)))


@st.cache_data(show_spinner="Reading workbook…")
def read_sheets(data: bytes) -> dict[str, pd.DataFrame]:
    return loader.read_workbook(data)


@st.cache_data(show_spinner="Reading file…")
def read_upload(data: bytes, sheet: str | None = None) -> pd.DataFrame:
    if sheet is None:
        return loader.read_csv(data)
    return loader.sheet_table(read_sheets(data), sheet)


@st.cache_data(show_spinner="Cleaning and checking your data…")
def load_upload(data: bytes, sheet: str | None, mapping_items: tuple) -> loader.LoadResult:
    return loader.load(read_upload(data, sheet), dict(mapping_items))


@st.cache_data
def enrich(df: pd.DataFrame) -> pd.DataFrame:
    return metrics.add_delivery_columns(df)


# --- small formatting helpers --------------------------------------------------

def pct(x: float, d: int = 1) -> str:
    return "–" if pd.isna(x) else f"{x * 100:.{d}f}%"


def days(x: float) -> str:
    return "–" if pd.isna(x) else f"{x:.1f} days"


def mapping_form(columns: list[str], key: str) -> dict[str, str | None]:
    """Selectboxes for every standard column, pre-filled with suggestions."""
    suggested = loader.suggest_mapping(columns)
    options = [NONE] + columns
    mapping: dict[str, str | None] = {}
    cols = st.columns(4)
    for i, col in enumerate(schema.COLUMNS):
        default = suggested.get(col.name)
        label = f"{col.name} {'(required)' if col.required else '(optional)'}"
        with cols[i % 4]:
            choice = st.selectbox(
                label, options, index=options.index(default) if default in options else 0,
                help=col.description, key=f"map_{key}_{col.name}",
            )
        mapping[col.name] = None if choice == NONE else choice
    return mapping


def show_data_check(res: loader.LoadResult) -> None:
    rng = res.date_range
    st.caption(
        f"**{res.kept_rows:,}** delivered orders analyzed out of {res.total_rows:,} rows · "
        f"orders from {rng[0]:%d %b %Y} to {rng[1]:%d %b %Y}"
        + (f" · optional data: {', '.join(res.optional_present)}" if res.optional_present else "")
    )
    with st.expander("Data check: what was read and what was left out", expanded=bool(res.warnings)):
        c1, c2 = st.columns(2)
        with c1:
            st.markdown("**Rows left out of the analysis**")
            if res.dropped:
                st.dataframe(
                    pd.DataFrame({"Reason": list(res.dropped), "Rows": list(res.dropped.values())}),
                    hide_index=True, width="stretch",
                )
            else:
                st.write("None. Every row was used.")
        with c2:
            st.markdown("**Date formats detected**")
            for col, fmt in res.date_formats.items():
                st.write(f"`{col}`: {fmt}")
        for w in res.warnings:
            st.warning(w)


def insight_card(item: insights.Insight) -> str:
    css = "insight late" if item.key in ("reviews", "segment", "trend") else "insight"
    action = f'<p class="action">→ {item.action}</p>' if item.action else ""
    return f'<div class="{css}"><h4>{item.headline}</h4><p>{item.detail}</p>{action}</div>'


# --- sidebar: data source --------------------------------------------------------

with st.sidebar:
    st.header("📦 Your data")
    source = st.radio("Data source", [DEMO, UPLOAD], label_visibility="collapsed")
    uploaded = None
    sheet: str | None = None
    if source == UPLOAD:
        uploaded = st.file_uploader("Order export (CSV or Excel)", type=["csv", "txt", "xlsx", "xlsm"])
        st.caption("CSV (comma, semicolon or tab) or Excel .xlsx. "
                   "English or Turkish headers and date formats are fine.")
    st.download_button("Download empty template", TEMPLATE_PATH.read_bytes(),
                       file_name="delivery_template.csv", mime="text/csv", width="stretch")
    with st.expander("Which columns do I need?"):
        st.markdown(
            "\n".join(
                f"- **{c.name}**{' (required)' if c.required else ''}: {c.description}"
                for c in schema.COLUMNS
            )
            + "\n\nOne row per order. Undelivered orders can stay in: they are counted and left out."
        )

st.title("Delivery Performance Analyzer")
st.markdown(
    '<p class="subtitle">How often do you keep your delivery promise, what does it cost you, '
    "and where does it break?</p>",
    unsafe_allow_html=True,
)

# --- load ------------------------------------------------------------------------

try:
    if source == DEMO:
        result = load_demo()
        st.info(
            "You are looking at **demo data**: about 100k real orders from Olist, a Brazilian marketplace "
            "(2016-2018). Choose **Upload my own file** in the sidebar to analyze your own orders.",
            icon="💡",
        )
    else:
        if uploaded is None:
            st.markdown("### Analyze your own orders in three steps")
            s1, s2, s3 = st.columns(3)
            s1.markdown("**1. Export**\n\nOne row per order with the order date, promised delivery date "
                        "and actual delivery date. Region, review score, category and seller are optional.")
            s2.markdown("**2. Upload**\n\nUse the sidebar. Column names are matched automatically, "
                        "in English or Turkish, and you can correct the matches.")
            s3.markdown("**3. Read the story**\n\nFindings, charts and breakdowns appear at once. "
                        "Your file stays in this session and is not stored.")
            st.stop()
        data = uploaded.getvalue()
        if loader.is_excel(data):
            sheets = read_sheets(data)
            names = list(sheets)
            sheet = loader.best_sheet(sheets)
            if len(names) > 1:
                sheet = st.sidebar.selectbox("Sheet", names, index=names.index(sheet),
                                             help="The sheet that looks most like an order list is chosen for you.")
        raw = read_upload(data, sheet)
        with st.expander("Column matching: check that each field points to the right column", expanded=True):
            st.dataframe(raw.head(5), hide_index=True, width="stretch")
            mapping = mapping_form(list(raw.columns), key=f"{hash(data)}-{sheet}")
        if sheet is not None and all(mapping.get(c) is None for c in schema.REQUIRED):
            st.warning(f"Sheet **{sheet}** does not look like an order list: none of its columns matched "
                       "the required fields. Pick another sheet in the sidebar, or match the columns above.",
                       icon="📄")
            st.stop()
        result = load_upload(data, sheet, tuple(sorted(mapping.items(), key=lambda kv: kv[0])))
except loader.LoaderError as e:
    st.error(str(e), icon="⚠️")
    st.stop()

full = enrich(result.data)

# --- sidebar filters ---------------------------------------------------------------

with st.sidebar:
    st.header("Filters")
    dmin, dmax = full["order_date"].min().date(), full["order_date"].max().date()
    picked = st.date_input("Order date", value=(dmin, dmax), min_value=dmin, max_value=dmax)
    start, end = (picked if isinstance(picked, tuple) and len(picked) == 2 else (dmin, dmax))
    regions: list[str] = []
    if metrics.has_data(full, "region"):
        regions = st.multiselect("Region", sorted(full["region"].dropna().unique()),
                                 placeholder="All regions")

df = full[full["order_date"].dt.date.between(start, end)]
if regions:
    df = df[df["region"].isin(regions)]

show_data_check(result)

if df.empty:
    st.warning("No orders match the filters.")
    st.stop()

# --- story -------------------------------------------------------------------------

st.subheader("What your data says")
items = insights.generate(df)
for row_start in range(0, len(items), 2):
    cols = st.columns(2)
    for col, item in zip(cols, items[row_start:row_start + 2]):
        col.markdown(insight_card(item), unsafe_allow_html=True)
    st.write("")
if note := insights.missing_columns_note(df):
    st.caption(note)

# --- KPIs --------------------------------------------------------------------------

k = metrics.kpis(df)
c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Delivered orders", f"{k['orders']:,}")
c2.metric("On-time rate", pct(k["on_time_rate"]), help="Delivered on or before the promised date.")
c3.metric("Avg delay when late", days(k["avg_delay_late"]))
c4.metric("Avg delivery time", days(k["avg_delivery_time"]), help="Order date to delivery.")
c5.metric("Promise buffer", days(k["avg_buffer"]),
          help="Promised lead time minus actual delivery time: how much slack the promise had.")

# --- distribution + reviews ----------------------------------------------------------

has_reviews = metrics.has_data(df, "review_score")
left, right = st.columns(2) if has_reviews else (st.container(), None)
with left:
    st.subheader("How late are late orders?")
    st.markdown('<p class="section-note">Share of orders by days early or late against the promise.</p>',
                unsafe_allow_html=True)
    st.plotly_chart(charts.delay_distribution(metrics.delay_distribution(df)), width="stretch")
if right is not None:
    with right:
        st.subheader("What lateness costs in reviews")
        st.markdown('<p class="section-note">Average review score by delay. Hover for the share of 1-2 star reviews.</p>',
                    unsafe_allow_html=True)
        st.plotly_chart(charts.review_by_delay(metrics.review_impact(df)), width="stretch")

# --- trend -----------------------------------------------------------------------------

trend = metrics.trend(df)
if len(trend) >= 3:
    unit = "week" if trend.attrs["freq"] == "W" else "month"
    st.subheader(f"Late rate by {unit}")
    full_trend = metrics.trend(df, drop_incomplete=False)
    cut = int(full_trend["incomplete"].sum())
    note = f"Orders grouped by the {unit} they were placed."
    if cut:
        what = f"The last {cut} {unit}s look" if cut > 1 else f"The last {unit} looks"
        note += (f" {what} incomplete (the export stops mid-{unit} or volume drops sharply), "
                 f"so {'they are' if cut > 1 else 'it is'} left out.")
    st.markdown(f'<p class="section-note">{note}</p>', unsafe_allow_html=True)
    t1, t2 = st.columns(2)
    with t1:
        st.plotly_chart(charts.trend_late_rate(trend), width="stretch")
    with t2:
        st.plotly_chart(charts.trend_promise_vs_delivery(trend), width="stretch")
else:
    st.caption("Not enough periods for a trend yet (needs at least 3 weeks or months with orders).")

# --- breakdowns ------------------------------------------------------------------------

dims = [d for d in DIM_LABELS if metrics.has_data(df, d)]
if dims:
    st.subheader("Where lateness happens")
    st.markdown(
        f'<p class="section-note">Groups with fewer than {metrics.MIN_ORDERS} orders are not ranked. '
        "Orange = later than overall. The scatter shows whether late groups have slower deliveries "
        "or tighter promises.</p>", unsafe_allow_html=True)
    tabs = st.tabs([DIM_LABELS[d] for d in dims])
    overall_late = df["is_late"].mean()
    for tab, dim in zip(tabs, dims):
        with tab:
            table = metrics.breakdown(df, dim)
            ranked = metrics.ranked(table)
            if ranked.empty:
                st.info(f"No {DIM_LABELS[dim].lower()} has {metrics.MIN_ORDERS}+ orders yet.")
                continue
            b1, b2 = st.columns([1.1, 1])
            with b1:
                st.markdown(f"**Late rate, worst {min(12, len(ranked))} of {len(ranked)}**")
                st.plotly_chart(charts.breakdown_bars(table, overall_late), width="stretch")
            with b2:
                corr = metrics.driver_correlations(table)
                if corr["groups"] >= 5:
                    st.markdown(f"**Late rate vs promise buffer** (r = {corr['buffer']:+.2f}; "
                                f"vs delivery time r = {corr['delivery_time']:+.2f})")
                    st.plotly_chart(charts.buffer_scatter(table), width="stretch")
                else:
                    st.caption("The buffer comparison needs at least 5 ranked groups.")
            low = table[table["low_sample"]]
            if len(low):
                st.caption(f"{len(low):,} {DIM_LABELS[dim].lower()} "
                           f"{'group has' if len(low) == 1 else 'groups have'} fewer than "
                           f"{metrics.MIN_ORDERS} orders: listed in the full table, not ranked.")
            with st.expander("Full table"):
                show = table.rename(columns={
                    "orders": "Orders", "late_rate": "Late rate", "on_time_rate": "On-time rate",
                    "avg_delay_late": "Avg delay when late (d)", "delivery_time": "Delivery time (d)",
                    "promised_lead": "Promised (d)", "buffer": "Buffer (d)", "low_sample": "Low sample"})
                st.dataframe(
                    show.style.format({"Orders": "{:,}", "Late rate": "{:.1%}", "On-time rate": "{:.1%}",
                                       "Avg delay when late (d)": "{:.1f}", "Delivery time (d)": "{:.1f}",
                                       "Promised (d)": "{:.1f}", "Buffer (d)": "{:.1f}"}, na_rep="–"),
                    width="stretch",
                )

# --- export --------------------------------------------------------------------------

st.subheader("Export")
source_label = "Demo data: Olist (Brazil)" if source == DEMO else (uploaded.name if uploaded else "Uploaded file")
if source == UPLOAD and sheet is not None and len(read_sheets(data)) > 1:
    source_label += f" ({sheet})"
filter_parts = []
if (start, end) != (dmin, dmax):
    filter_parts.append(f"order dates {start:%d %b %Y} to {end:%d %b %Y}")
if regions:
    filter_parts.append("regions " + ", ".join(regions[:6]) + ("…" if len(regions) > 6 else ""))
filters_note = ("Filtered to " + "; ".join(filter_parts) + ".") if filter_parts else ""


def make_pdf() -> bytes:
    return report.build_report(df, source_label, result.total_rows, result.dropped, filters_note)


export = df.drop(columns=["delay_bucket"]).assign(delay_bucket=df["delay_bucket"].astype(str))
e1, e2, _ = st.columns([1, 1, 2])
e1.download_button("Download PDF report", make_pdf, file_name="delivery_performance_report.pdf",
                   mime="application/pdf", type="primary", width="stretch",
                   help="A 2-3 page summary with the findings and charts, for the current filters.")
e2.download_button("Download cleaned data (CSV)", export.to_csv(index=False).encode("utf-8"),
                   file_name="delivery_performance_clean.csv", mime="text/csv", width="stretch")

with st.expander("How the numbers are calculated"):
    st.markdown(
        """
- **Late**: delivered after the promised date (calendar days). Arriving on the promised day counts as on time.
- **Avg delay when late**: average days late, counting late orders only.
- **Delivery time**: order timestamp to delivery timestamp.
- **Promise buffer**: promised lead time (order date to promised date) minus actual delivery time.
  A small buffer means the promise leaves little room for a slow week.
- **Trend**: weekly when the typical week has 30+ orders, otherwise monthly. Trailing periods that look
  cut off are left out.
- **Rankings**: groups with fewer than 30 orders are not ranked.
        """
    )
