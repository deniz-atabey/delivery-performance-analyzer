"""Delivery performance metrics.

Pure functions: DataFrame in, number / dict / DataFrame out. No Streamlit,
no I/O. Every function expects a cleaned frame in the standard schema
(see core/schema.py) with only delivered orders, and most expect the derived
columns added by `add_delivery_columns`.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

BUCKET_ORDER: list[str] = ["Early", "On time", "1-3 days late", "4-7 days late", "8+ days late"]
LATE_BUCKETS: list[str] = BUCKET_ORDER[2:]
MIN_ORDERS: int = 30  # groups below this are flagged low-sample and kept out of rankings
LOW_SCORE_MAX: float = 2.0  # review scores at or below this count as "1-2 star"

# Weekly trend: weeks with fewer orders than this make weekly rates too noisy,
# so `trend` falls back to monthly when the typical week is smaller.
WEEKLY_MIN_MEDIAN_ORDERS: int = 30
# A trailing week is treated as incomplete when its volume is below this
# share of the median of the preceding weeks (export cut off mid-period).
INCOMPLETE_VOLUME_RATIO: float = 0.6
INCOMPLETE_LOOKBACK: int = 4  # compare with roughly the last month of weeks


def has_data(df: pd.DataFrame, column: str) -> bool:
    """True when `column` exists and holds at least one non-null value."""
    return column in df.columns and bool(df[column].notna().any())


def add_delivery_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with the derived delivery columns.

    - delay_days: delivered date minus promised date, in calendar days (positive = late)
    - is_late: delay_days > 0 (arriving on the promised day counts as on time)
    - delivery_time_days: delivered minus ordered timestamp, fractional days
    - promised_lead_days: promised date minus order date, calendar days
    - buffer_days: promised_lead_days minus delivery_time_days (slack in the promise)
    - delay_bucket: ordered categorical over BUCKET_ORDER
    """
    out = df.copy()
    delivered = out["delivered_date"].dt.normalize()
    promised = out["promised_date"].dt.normalize()
    ordered = out["order_date"].dt.normalize()
    out["delay_days"] = (delivered - promised).dt.days
    out["is_late"] = out["delay_days"] > 0
    out["delivery_time_days"] = (out["delivered_date"] - out["order_date"]).dt.total_seconds() / 86400
    out["promised_lead_days"] = (promised - ordered).dt.days
    out["buffer_days"] = out["promised_lead_days"] - out["delivery_time_days"]
    out["delay_bucket"] = pd.cut(
        out["delay_days"], [-np.inf, -1, 0, 3, 7, np.inf], labels=BUCKET_ORDER
    )
    return out


def on_time_rate(df: pd.DataFrame) -> float:
    """Share of orders delivered on or before the promised date (NaN if empty)."""
    return float(1 - df["is_late"].mean()) if len(df) else float("nan")


def avg_delay_late(df: pd.DataFrame) -> float:
    """Mean delay in days among late orders only (NaN if none are late)."""
    late = df.loc[df["is_late"], "delay_days"]
    return float(late.mean()) if len(late) else float("nan")


def kpis(df: pd.DataFrame) -> dict[str, float]:
    """Headline numbers for the KPI cards and the report."""
    n = len(df)
    return {
        "orders": n,
        "late_orders": int(df["is_late"].sum()),
        "on_time_rate": on_time_rate(df),
        "avg_delay_late": avg_delay_late(df),
        "avg_delivery_time": float(df["delivery_time_days"].mean()) if n else float("nan"),
        "avg_promised_lead": float(df["promised_lead_days"].mean()) if n else float("nan"),
        "avg_buffer": float(df["buffer_days"].mean()) if n else float("nan"),
    }


def delay_distribution(df: pd.DataFrame) -> pd.DataFrame:
    """Order count and share per delay bucket, all buckets present, in order."""
    counts = df["delay_bucket"].value_counts().reindex(BUCKET_ORDER, fill_value=0)
    out = counts.rename("orders").to_frame()
    out.index.name = "delay_bucket"
    total = out["orders"].sum()
    out["share"] = out["orders"] / total if total else np.nan
    return out


def _late_delay_mean(s: pd.Series) -> float:
    late = s[s > 0]
    return float(late.mean()) if len(late) else float("nan")


def breakdown(df: pd.DataFrame, by: str, min_orders: int = MIN_ORDERS) -> pd.DataFrame:
    """Per-group delivery performance, sorted by late rate (worst first).

    Columns: orders, late_rate, on_time_rate, avg_delay_late, delivery_time,
    promised_lead, buffer, low_sample. Rows with a missing group value are
    ignored. Low-sample groups stay in the frame, flagged, so callers can
    list them separately instead of ranking them.
    """
    g = df.dropna(subset=[by]).groupby(by, observed=True).agg(
        orders=("is_late", "size"),
        late_rate=("is_late", "mean"),
        avg_delay_late=("delay_days", _late_delay_mean),
        delivery_time=("delivery_time_days", "mean"),
        promised_lead=("promised_lead_days", "mean"),
    )
    g["on_time_rate"] = 1 - g["late_rate"]
    g["buffer"] = g["promised_lead"] - g["delivery_time"]
    g["low_sample"] = g["orders"] < min_orders
    cols = ["orders", "late_rate", "on_time_rate", "avg_delay_late",
            "delivery_time", "promised_lead", "buffer", "low_sample"]
    return g[cols].sort_values(["late_rate", "orders"], ascending=[False, False])


def ranked(table: pd.DataFrame) -> pd.DataFrame:
    """Rows of a `breakdown` table with enough orders to be ranked."""
    return table[~table["low_sample"]]


def choose_trend_freq(df: pd.DataFrame, min_median: int = WEEKLY_MIN_MEDIAN_ORDERS) -> str:
    """'W' when the typical week has at least `min_median` orders, else 'M'."""
    if df.empty:
        return "W"
    weekly = df.groupby(df["order_date"].dt.to_period("W-SUN")).size()
    return "W" if weekly.median() >= min_median else "M"


def _period_table(df: pd.DataFrame, freq: str) -> pd.DataFrame:
    period = "W-SUN" if freq == "W" else "M"
    p = df["order_date"].dt.to_period(period)
    t = df.groupby(p).agg(
        orders=("is_late", "size"),
        late_rate=("is_late", "mean"),
        delivery_time=("delivery_time_days", "mean"),
        promised_lead=("promised_lead_days", "mean"),
        last_order=("order_date", "max"),
    )
    t["period_end"] = t.index.end_time
    t.index = t.index.start_time
    t.index.name = "period_start"
    t["on_time_rate"] = 1 - t["late_rate"]
    t["buffer"] = t["promised_lead"] - t["delivery_time"]
    return t


def flag_incomplete_tail(
    table: pd.DataFrame,
    ratio: float = INCOMPLETE_VOLUME_RATIO,
    lookback: int = INCOMPLETE_LOOKBACK,
) -> pd.Series:
    """Flag trailing periods that look cut off by the export.

    Working backwards from the last period, a period is flagged while either
    (a) the data stops before the period's last day (a partial period), or
    (b) its order count is below `ratio` x the median of the `lookback`
    periods before it. The first period that passes stops the scan, so a
    genuine dip in the middle of the series is never removed.
    """
    flags = pd.Series(False, index=table.index)
    data_end = table["last_order"].max().normalize()
    for i in range(len(table) - 1, 0, -1):
        row = table.iloc[i]
        partial = data_end < row["period_end"].normalize()
        prior = table["orders"].iloc[max(0, i - lookback):i]
        low_volume = len(prior) > 0 and row["orders"] < ratio * prior.median()
        if partial or low_volume:
            flags.iloc[i] = True
        else:
            break
    return flags


MIN_LEADING_RUN: int = 4  # a first stretch shorter than this, followed by a gap, is dropped


def _drop_isolated_start(t: pd.DataFrame, freq: str) -> pd.DataFrame:
    """Drop short stretches at the start that are cut off from the rest by empty periods.

    Exports often contain a handful of test or launch orders long before regular
    trading starts (Olist: a few weeks in late 2016). They add a meaningless
    island to the trend line.
    """
    while len(t) > MIN_LEADING_RUN:
        step = pd.Timedelta(weeks=1) if freq == "W" else pd.Timedelta(days=31)
        gaps = t.index.to_series().diff() > step
        if not gaps.any():
            break
        first_gap = int(np.argmax(gaps.to_numpy()))
        if first_gap >= MIN_LEADING_RUN:
            break
        t = t.iloc[first_gap:]
    return t


def trend(
    df: pd.DataFrame,
    freq: str = "auto",
    min_orders: int = MIN_ORDERS,
    drop_incomplete: bool = True,
) -> pd.DataFrame:
    """On-time rate, volume, delivery time, promise and buffer per period.

    freq: 'W' (Mon-Sun weeks by order date), 'M' (calendar months) or 'auto'
    (`choose_trend_freq`). Periods with fewer than `min_orders` orders are
    removed (for monthly data the threshold is capped at 10 so small stores
    still get a trend). With `drop_incomplete`, a cut-off tail is removed;
    either way the `incomplete` column shows which periods were flagged.
    The chosen frequency is stored in `result.attrs["freq"]`.
    """
    if freq == "auto":
        freq = choose_trend_freq(df)
    if df.empty:
        out = pd.DataFrame(columns=["orders", "late_rate", "on_time_rate", "delivery_time",
                                    "promised_lead", "buffer", "incomplete"])
        out.attrs["freq"] = freq
        return out
    t = _period_table(df, freq)
    t["incomplete"] = flag_incomplete_tail(t)
    threshold = min_orders if freq == "W" else min(min_orders, 10)
    t = t[t["orders"] >= threshold]
    if drop_incomplete:
        t = t[~t["incomplete"]]
    t = _drop_isolated_start(t, freq)
    out = t[["orders", "late_rate", "on_time_rate", "delivery_time",
             "promised_lead", "buffer", "incomplete"]].copy()
    out.attrs["freq"] = freq
    return out


def with_gaps(t: pd.DataFrame) -> pd.DataFrame:
    """Reindex a `trend` result to every period in its range, so missing periods are NaN.

    Line charts then show a break instead of a straight line across months with no data.
    """
    if len(t) < 2:
        return t
    freq = "W-MON" if t.attrs.get("freq") == "W" else "MS"
    full = t.reindex(pd.date_range(t.index.min(), t.index.max(), freq=freq))
    full.index.name = t.index.name
    full.attrs = dict(t.attrs)
    return full


def review_impact(df: pd.DataFrame) -> pd.DataFrame:
    """Mean review score and share of 1-2 star reviews per delay bucket.

    Only orders with a review count. All buckets are returned in order;
    empty buckets have 0 orders and NaN scores.
    """
    r = df.dropna(subset=["review_score"])
    out = r.groupby("delay_bucket", observed=False).agg(
        orders=("review_score", "size"),
        avg_score=("review_score", "mean"),
        low_score_share=("review_score", lambda s: (s <= LOW_SCORE_MAX).mean() if len(s) else np.nan),
    )
    return out.reindex(BUCKET_ORDER)


def review_gap(df: pd.DataFrame) -> dict[str, float]:
    """On-time vs late review comparison for the headline finding.

    Returns avg scores, the gap (on-time minus late), the share of 1-2 star
    reviews within each group, and the share of all 1-2 star reviews that
    come from late orders. Values are NaN when a group has no reviews.
    """
    r = df.dropna(subset=["review_score"])
    on_time = r.loc[~r["is_late"], "review_score"]
    late = r.loc[r["is_late"], "review_score"]
    low = r[r["review_score"] <= LOW_SCORE_MAX]

    def mean(s: pd.Series) -> float:
        return float(s.mean()) if len(s) else float("nan")

    on_time_score, late_score = mean(on_time), mean(late)
    return {
        "reviewed_orders": len(r),
        "on_time_score": on_time_score,
        "late_score": late_score,
        "score_gap": on_time_score - late_score,
        "low_share_on_time": mean(on_time <= LOW_SCORE_MAX),
        "low_share_late": mean(late <= LOW_SCORE_MAX),
        "late_share_of_low_reviews": mean(low["is_late"]),
        "late_share_of_orders": mean(r["is_late"]),
    }


def driver_correlations(table: pd.DataFrame) -> dict[str, float]:
    """Correlation of group late rate with delivery time and with buffer.

    Uses ranked (non-low-sample) rows of a `breakdown` table, unweighted.
    Needs at least 5 groups; otherwise both values are NaN.
    """
    t = ranked(table)
    if len(t) < 5:
        return {"delivery_time": float("nan"), "buffer": float("nan"), "groups": len(t)}
    return {
        "delivery_time": float(t["late_rate"].corr(t["delivery_time"])),
        "buffer": float(t["late_rate"].corr(t["buffer"])),
        "groups": len(t),
    }
