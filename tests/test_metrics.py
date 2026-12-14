"""Tests for core.metrics on small hand-built frames (no Olist dependency)."""

from __future__ import annotations

import math

import numpy as np
import pandas as pd
import pytest

from core import metrics as m


def make_orders(rows: list[tuple]) -> pd.DataFrame:
    """rows: (order_id, order_date, promised_date, delivered_date[, region, review_score])."""
    cols = ["order_id", "order_date", "promised_date", "delivered_date", "region", "review_score"]
    df = pd.DataFrame([r + (None,) * (len(cols) - len(r)) for r in rows], columns=cols)
    for c in ["order_date", "promised_date", "delivered_date"]:
        df[c] = pd.to_datetime(df[c])
    df["review_score"] = pd.to_numeric(df["review_score"])
    return m.add_delivery_columns(df)


@pytest.fixture
def five_orders() -> pd.DataFrame:
    # promised 10 days after ordering; delays: -2 (early), 0, +2, +5, +9
    return make_orders([
        ("a", "2024-01-01 10:00", "2024-01-11", "2024-01-09 15:00", "North", 5),
        ("b", "2024-01-01 10:00", "2024-01-11", "2024-01-11 23:00", "North", 4),
        ("c", "2024-01-02 10:00", "2024-01-12", "2024-01-14 08:00", "South", 3),
        ("d", "2024-01-02 10:00", "2024-01-12", "2024-01-17 08:00", "South", 2),
        ("e", "2024-01-03 10:00", "2024-01-13", "2024-01-22 08:00", "South", 1),
    ])


# --- derived columns ---------------------------------------------------------

def test_add_delivery_columns_delay_and_late(five_orders):
    assert five_orders["delay_days"].tolist() == [-2, 0, 2, 5, 9]
    # delivered late in the evening of the promised day is still on time
    assert five_orders["is_late"].tolist() == [False, False, True, True, True]


def test_add_delivery_columns_buckets(five_orders):
    assert five_orders["delay_bucket"].astype(str).tolist() == m.BUCKET_ORDER


def test_add_delivery_columns_times_and_buffer(five_orders):
    first = five_orders.iloc[0]
    assert first["delivery_time_days"] == pytest.approx(8 + 5 / 24)
    assert first["promised_lead_days"] == 10
    assert first["buffer_days"] == pytest.approx(10 - (8 + 5 / 24))


def test_add_delivery_columns_does_not_mutate_input():
    raw = pd.DataFrame({
        "order_id": ["x"],
        "order_date": pd.to_datetime(["2024-01-01"]),
        "promised_date": pd.to_datetime(["2024-01-05"]),
        "delivered_date": pd.to_datetime(["2024-01-04"]),
    })
    m.add_delivery_columns(raw)
    assert list(raw.columns) == ["order_id", "order_date", "promised_date", "delivered_date"]


def test_bucket_boundaries():
    rows = [(f"o{d}", "2024-01-01", "2024-01-20", str(pd.Timestamp("2024-01-20") + pd.Timedelta(days=d)))
            for d in [-1, 0, 1, 3, 4, 7, 8]]
    df = make_orders(rows)
    assert df["delay_bucket"].astype(str).tolist() == [
        "Early", "On time", "1-3 days late", "1-3 days late",
        "4-7 days late", "4-7 days late", "8+ days late",
    ]


# --- headline numbers ---------------------------------------------------------

def test_on_time_rate(five_orders):
    assert m.on_time_rate(five_orders) == pytest.approx(0.4)


def test_on_time_rate_empty():
    assert math.isnan(m.on_time_rate(five_orders_empty()))


def five_orders_empty() -> pd.DataFrame:
    return make_orders([("a", "2024-01-01", "2024-01-05", "2024-01-04")]).iloc[0:0]


def test_avg_delay_late(five_orders):
    assert m.avg_delay_late(five_orders) == pytest.approx((2 + 5 + 9) / 3)


def test_avg_delay_late_when_nothing_is_late(five_orders):
    assert math.isnan(m.avg_delay_late(five_orders[~five_orders["is_late"]]))


def test_kpis(five_orders):
    k = m.kpis(five_orders)
    assert k["orders"] == 5
    assert k["late_orders"] == 3
    assert k["on_time_rate"] == pytest.approx(0.4)
    assert k["avg_promised_lead"] == pytest.approx(10)
    assert k["avg_buffer"] == pytest.approx(k["avg_promised_lead"] - k["avg_delivery_time"])


def test_kpis_empty_frame_does_not_crash():
    k = m.kpis(five_orders_empty())
    assert k["orders"] == 0 and math.isnan(k["on_time_rate"])


def test_delay_distribution(five_orders):
    d = m.delay_distribution(five_orders)
    assert list(d.index) == m.BUCKET_ORDER
    assert d["orders"].tolist() == [1, 1, 1, 1, 1]
    assert d["share"].sum() == pytest.approx(1)


def test_delay_distribution_keeps_empty_buckets(five_orders):
    d = m.delay_distribution(five_orders[~five_orders["is_late"]])
    assert d.loc["8+ days late", "orders"] == 0


# --- breakdowns ---------------------------------------------------------------

def test_breakdown(five_orders):
    b = m.breakdown(five_orders, "region", min_orders=3)
    assert list(b.index) == ["South", "North"]  # worst first
    assert b.loc["South", "late_rate"] == pytest.approx(1.0)
    assert b.loc["North", "late_rate"] == pytest.approx(0.0)
    assert b.loc["South", "avg_delay_late"] == pytest.approx((2 + 5 + 9) / 3)
    assert math.isnan(b.loc["North", "avg_delay_late"])
    assert b.loc["North", "low_sample"] and not b.loc["South", "low_sample"]


def test_breakdown_ignores_missing_group(five_orders):
    df = five_orders.copy()
    df.loc[0, "region"] = None
    assert m.breakdown(df, "region")["orders"].sum() == 4


def test_ranked(five_orders):
    b = m.breakdown(five_orders, "region", min_orders=3)
    assert list(m.ranked(b).index) == ["South"]


def test_has_data(five_orders):
    assert m.has_data(five_orders, "region")
    assert not m.has_data(five_orders, "category")
    df = five_orders.assign(category=None)
    assert not m.has_data(df, "category")


def test_driver_correlations():
    table = pd.DataFrame({
        "late_rate": [0.1, 0.2, 0.3, 0.4, 0.5],
        "delivery_time": [5, 5, 5, 5, 6],
        "buffer": [10, 8, 6, 4, 2],
        "low_sample": [False] * 5,
    })
    c = m.driver_correlations(table)
    assert c["buffer"] == pytest.approx(-1.0)
    assert c["groups"] == 5


def test_driver_correlations_needs_five_groups():
    table = pd.DataFrame({"late_rate": [0.1, 0.2], "delivery_time": [1, 2],
                          "buffer": [3, 2], "low_sample": [False, False]})
    assert math.isnan(m.driver_correlations(table)["buffer"])


# --- reviews ------------------------------------------------------------------

def test_review_impact(five_orders):
    r = m.review_impact(five_orders)
    assert list(r.index) == m.BUCKET_ORDER
    assert r.loc["Early", "avg_score"] == 5
    assert r.loc["8+ days late", "low_score_share"] == 1.0


def test_review_impact_skips_missing_scores(five_orders):
    df = five_orders.copy()
    df.loc[df["order_id"] == "e", "review_score"] = np.nan
    r = m.review_impact(df)
    assert r.loc["8+ days late", "orders"] == 0


def test_review_gap(five_orders):
    g = m.review_gap(five_orders)
    assert g["on_time_score"] == pytest.approx(4.5)
    assert g["late_score"] == pytest.approx(2.0)
    assert g["score_gap"] == pytest.approx(2.5)
    assert g["low_share_late"] == pytest.approx(2 / 3)
    assert g["late_share_of_low_reviews"] == pytest.approx(1.0)


# --- trend --------------------------------------------------------------------

def weekly_orders(counts: list[int], late_every: int = 0, start: str = "2024-01-01") -> pd.DataFrame:
    """One block of orders per Monday-start week; every `late_every`-th order is 3 days late."""
    rows, k = [], 0
    for w, n in enumerate(counts):
        for i in range(n):
            od = pd.Timestamp(start) + pd.Timedelta(weeks=w, days=i % 7)
            promised = od + pd.Timedelta(days=5)
            late = late_every and k % late_every == 0
            delivered = promised + pd.Timedelta(days=3 if late else -1)
            rows.append((f"o{k}", str(od), str(promised), str(delivered)))
            k += 1
    return make_orders(rows)


def test_choose_trend_freq():
    assert m.choose_trend_freq(weekly_orders([40] * 6)) == "W"
    assert m.choose_trend_freq(weekly_orders([5] * 6)) == "M"


def test_trend_weekly_rates():
    t = m.trend(weekly_orders([40] * 4, late_every=4), freq="W")
    assert t.attrs["freq"] == "W"
    assert len(t) == 4
    assert t["late_rate"].tolist() == pytest.approx([0.25] * 4)
    assert (t["on_time_rate"] + t["late_rate"]).tolist() == pytest.approx([1] * 4)


def test_trend_drops_low_volume_tail():
    df = weekly_orders([40, 40, 40, 40, 40, 12])
    full = m.trend(df, freq="W", min_orders=1, drop_incomplete=False)
    assert full["incomplete"].tolist() == [False] * 5 + [True]
    assert len(m.trend(df, freq="W", min_orders=1)) == 5


def test_trend_keeps_mid_series_dip():
    df = weekly_orders([40, 40, 10, 40, 40])
    t = m.trend(df, freq="W", min_orders=1, drop_incomplete=False)
    assert not t["incomplete"].any()


def test_trend_flags_partial_last_week():
    df = weekly_orders([40, 40, 40])
    # add a few orders on the Monday of a 4th week: data stops mid-week
    extra = weekly_orders([3], start="2024-01-22")
    extra["order_id"] = extra["order_id"] + "x"
    extra = extra[extra["order_date"].dt.day_of_week == 0]
    t = m.trend(pd.concat([df, extra]), freq="W", min_orders=1, drop_incomplete=False)
    assert t["incomplete"].tolist() == [False, False, False, True]


def test_trend_monthly_fallback_threshold():
    t = m.trend(weekly_orders([5] * 10), freq="auto")
    assert t.attrs["freq"] == "M"
    assert len(t) >= 2  # small-store months are kept (threshold capped at 10)


def test_trend_empty():
    t = m.trend(five_orders_empty())
    assert t.empty


def test_trend_drops_isolated_first_weeks():
    early = weekly_orders([40, 40], start="2024-01-01")
    later = weekly_orders([40] * 8, start="2024-03-04")
    later["order_id"] = later["order_id"] + "b"
    t = m.trend(pd.concat([early, later]), freq="W", min_orders=1)
    assert t.index.min() == pd.Timestamp("2024-03-04")
    assert len(t) == 8
