"""Tests for core.report and the shared insights (hand-built data, no Olist)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from core import insights, metrics, report


def synthetic(n: int = 400, with_optional: bool = True, seed: int = 0) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    order = pd.Timestamp("2024-01-01") + pd.to_timedelta(rng.uniform(0, 120, n), unit="D")
    region = rng.choice(["İstanbul", "Şanlıurfa", "Muğla"], n, p=[0.6, 0.2, 0.2])
    slow = np.where(region == "Şanlıurfa", 3.0, 0.0)
    delivered = order + pd.to_timedelta(rng.gamma(3, 1.0, n) + slow, unit="D")
    promised = order.normalize() + pd.Timedelta(days=5)
    df = pd.DataFrame({"order_id": [f"o{i}" for i in range(n)], "order_date": order,
                       "promised_date": promised, "delivered_date": delivered})
    if with_optional:
        late = delivered.normalize() > promised
        df["region"] = region
        df["review_score"] = np.where(late, 2.0, 4.5)
        df["category"] = rng.choice(["Ev & Yaşam", "Giyim"], n)
        df["seller_id"] = rng.choice(["Yurtiçi Kargo", "Sürat Kargo"], n)
    return metrics.add_delivery_columns(df)


def pages(pdf: bytes) -> int:
    return pdf.count(b"/Type /Page") - pdf.count(b"/Type /Pages")


def test_report_full_data_with_turkish_names():
    pdf = report.build_report(synthetic(), "test.csv", total_rows=410, dropped={"Not yet delivered": 10})
    assert pdf.startswith(b"%PDF")
    assert pages(pdf) == 3


def test_report_four_required_columns_only():
    pdf = report.build_report(synthetic(with_optional=False), "four.csv")
    assert pdf.startswith(b"%PDF")
    assert pages(pdf) == 2  # no breakdown page


def test_report_tiny_file_without_trend():
    df = synthetic(n=12, with_optional=False)
    assert report.build_report(df, "tiny.csv").startswith(b"%PDF")


def test_insights_review_and_segment():
    items = {i.key: i for i in insights.generate(synthetic())}
    assert "reviews" in items and "stars" in items["reviews"].headline
    assert "segment" in items and "Şanlıurfa" in items["segment"].headline
    assert items["overall"].headline.endswith("on-time delivery")


def test_insights_skip_missing_columns():
    keys = [i.key for i in insights.generate(synthetic(with_optional=False))]
    assert "reviews" not in keys and "segment" not in keys and keys[-1] == "overall"
    assert "review score" in insights.missing_columns_note(synthetic(with_optional=False))
    assert insights.missing_columns_note(synthetic()) == ""


def test_with_gaps_inserts_missing_periods():
    t = metrics.trend(synthetic(), freq="M")
    gappy = t.drop(t.index[1])
    filled = metrics.with_gaps(gappy)
    assert len(filled) == len(t) and filled["late_rate"].isna().sum() == 1
