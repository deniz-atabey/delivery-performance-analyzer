"""Plain-English findings generated from the metrics.

Shared by the dashboard and the PDF report, so both tell the same story.
Each finding is only produced when the data supports it (enough orders,
the needed optional column present); the list is ordered by importance.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pandas as pd

from core import metrics as m

# Labels for breakdown dimensions, in the order they are tried for the "where" finding.
DIMENSIONS: dict[str, tuple[str, str]] = {
    "region": ("region", "regions"),
    "seller_id": ("seller", "sellers"),
    "category": ("category", "categories"),
}


@dataclass(frozen=True)
class Insight:
    """One finding: a short headline, a sentence of evidence, and a suggested action."""

    key: str
    headline: str
    detail: str
    action: str = ""


def _pct(x: float, digits: int = 1) -> str:
    return f"{x * 100:.{digits}f}%"


def _ok(*values: float) -> bool:
    return all(v is not None and not (isinstance(v, float) and math.isnan(v)) for v in values)


def display_name(name: object, width: int = 40) -> str:
    """Readable group name: snake_case labels get spaces; very long ids are shortened."""
    s = str(name)
    if " " not in s and "_" in s:
        s = s.replace("_", " ")
    return s if len(s) <= width else s[: width - 1] + "…"


def overall(df: pd.DataFrame) -> Insight:
    """Always available: the headline on-time rate with severity of lateness."""
    k = m.kpis(df)
    late_share_8 = (df["delay_days"] >= 8).sum() / max(k["late_orders"], 1)
    detail = (
        f"{_pct(k['on_time_rate'])} of {k['orders']:,} delivered orders arrived on or before the promised date. "
    )
    if k["late_orders"]:
        detail += (
            f"The {k['late_orders']:,} late orders arrived {k['avg_delay_late']:.1f} days late on average, "
            f"and {_pct(late_share_8, 0)} of them were 8 or more days late."
        )
    else:
        detail += "No order was late in this period."
    headline = f"{_pct(k['on_time_rate'])} on-time delivery"
    return Insight("overall", headline, detail)


def review_cost(df: pd.DataFrame, min_reviews: int = 10) -> Insight | None:
    """How much lateness costs in review scores (needs review_score)."""
    if not m.has_data(df, "review_score"):
        return None
    g = m.review_gap(df)
    r = df.dropna(subset=["review_score"])
    n_late, n_on = int(r["is_late"].sum()), int((~r["is_late"]).sum())
    if n_late < min_reviews or n_on < min_reviews or not _ok(g["score_gap"]):
        return None
    if g["score_gap"] <= 0.1:
        return Insight(
            "reviews",
            "Late orders are not rated noticeably worse",
            f"Late orders average {g['late_score']:.2f} stars against {g['on_time_score']:.2f} for on-time orders.",
        )
    detail = (
        f"Late orders average {g['late_score']:.2f} stars against {g['on_time_score']:.2f} for on-time orders. "
        f"{_pct(g['low_share_late'], 0)} of late orders get a 1-2 star review, against "
        f"{_pct(g['low_share_on_time'], 0)} of on-time orders."
    )
    if _ok(g["late_share_of_low_reviews"]) and g["late_share_of_low_reviews"] > g["late_share_of_orders"]:
        detail += (
            f" Late orders are {_pct(g['late_share_of_orders'])} of reviewed orders but cause "
            f"{_pct(g['late_share_of_low_reviews'])} of all 1-2 star reviews."
        )
    return Insight(
        "reviews",
        f"A late order costs {g['score_gap']:.1f} review stars",
        detail,
        "Fixing late deliveries is the most direct lever on bad reviews.",
    )


def worst_segment(df: pd.DataFrame) -> Insight | None:
    """Where the most excess late orders come from, and whether the promise buffer explains it.

    Every available dimension (region, seller, category) is checked. The
    highlighted group is the one with the most late orders above what the
    overall rate would predict, orders x (group rate - overall rate), so a big
    group that is moderately late outranks a tiny group that is very late.
    Only material concentrations count: at least 1.3x the overall rate and at
    least 2% of all late orders in excess.
    """
    overall_late = df["is_late"].mean()
    overall_buffer = df["buffer_days"].mean()
    min_excess = max(3.0, 0.02 * df["is_late"].sum())
    best = None  # (excess, col, name, table)
    for col in DIMENSIONS:
        if not m.has_data(df, col):
            continue
        table = m.breakdown(df, col)
        ranked = m.ranked(table)
        if len(ranked) < 2:
            continue
        excess = ranked["orders"] * (ranked["late_rate"] - overall_late)
        ok = (ranked["late_rate"] >= overall_late * 1.3) & (excess >= min_excess)
        if not ok.any():
            continue
        name = excess[ok].idxmax()
        if best is None or excess[name] > best[0]:
            best = (float(excess[name]), col, name, table)
    if best is None:
        return None

    excess_n, col, name, table = best
    label, plural = DIMENSIONS[col]
    ranked = m.ranked(table)
    top = ranked.loc[name]
    detail = (
        f"{label.capitalize()} {display_name(name)} has a {_pct(top['late_rate'])} late rate, "
        f"{top['late_rate'] / overall_late:.1f}x the overall {_pct(overall_late)}, across {int(top['orders']):,} orders: "
        f"about {excess_n:,.0f} more late orders than the overall rate would give. "
        f"Its promise buffer is {top['buffer']:.1f} days against {overall_buffer:.1f} overall."
    )
    if ranked.index[0] != name:
        detail += f" The highest rate is {display_name(ranked.index[0])} at {_pct(ranked.iloc[0]['late_rate'])}."
    corr = m.driver_correlations(table)
    if _ok(corr["buffer"], corr["delivery_time"]) and corr["buffer"] <= -0.4 \
            and abs(corr["buffer"]) > abs(corr["delivery_time"]):
        detail += (
            f" Across {corr['groups']} {plural}, the late rate follows the promise buffer "
            f"(r = {corr['buffer']:+.2f}) more than delivery time itself (r = {corr['delivery_time']:+.2f})."
        )
        action = f"Set promises per {label} from its actual delivery times, not one rule for all."
    else:
        slower = top["delivery_time"] - df["delivery_time_days"].mean()
        shorter_promise = df["promised_lead_days"].mean() - top["promised_lead"]
        if slower > 0.5 and shorter_promise > -slower / 2:
            detail += (f" Deliveries here take {top['delivery_time']:.1f} days, {slower:.1f} more than average, "
                       f"but the promise is not longer.")
            action = f"Speed up this {label}'s deliveries, or give its customers a longer promise."
        elif shorter_promise > 0.5:
            action = f"Promises here are {shorter_promise:.1f} days shorter than average: lengthen them to match delivery."
        else:
            action = f"Review the delivery process for this {label}."
    return Insight("segment", f"Lateness concentrates in {label} {display_name(name, 24)}", detail, action)


def trend_shift(df: pd.DataFrame) -> Insight | None:
    """Worst period vs typical, and whether the promise kept up with delivery time."""
    t = m.trend(df)
    if len(t) < 6:
        return None
    unit = "week" if t.attrs.get("freq") == "W" else "month"
    typical = t["late_rate"].median()
    worst_start = t["late_rate"].idxmax()
    worst = t.loc[worst_start]
    if worst["late_rate"] < max(typical * 1.5, typical + 0.03):
        recent, before = t["late_rate"].iloc[-4:].mean(), t["late_rate"].iloc[-8:-4].mean()
        if not _ok(recent, before) or abs(recent - before) < 0.02:
            return None
        direction = "worsening" if recent > before else "improving"
        return Insight(
            "trend",
            f"On-time performance is {direction}",
            f"The late rate averaged {_pct(recent)} over the last 4 {unit}s, against {_pct(before)} in the 4 before.",
        )
    when = f"{unit} of {worst_start:%d %b %Y}" if unit == "week" else f"{worst_start:%B %Y}"
    detail = (
        f"The late rate peaked at {_pct(worst['late_rate'])} in the {when}, against a typical "
        f"{_pct(typical)} per {unit}. "
    )
    typ_delivery, typ_promise = t["delivery_time"].median(), t["promised_lead"].median()
    slower = worst["delivery_time"] - typ_delivery
    promise_change = worst["promised_lead"] - typ_promise
    action = f"Watch the late rate every {unit}, and lengthen promises when delivery times rise."
    if slower > 1 and promise_change < slower / 2:
        detail += (
            f"Deliveries took {worst['delivery_time']:.1f} days, {slower:.1f} more than usual, while the "
            f"promise stayed at {worst['promised_lead']:.1f} days, so the buffer shrank."
        )
    elif promise_change < -1:
        detail += (
            f"Promises were shortened to {worst['promised_lead']:.1f} days (typically {typ_promise:.1f}) "
            f"while deliveries took {worst['delivery_time']:.1f} days."
        )
        action = "Shorter promises need faster delivery first; check the buffer before cutting them."
    return Insight("trend", f"Lateness comes in waves: up to {_pct(worst['late_rate'], 0)} in one {unit}",
                   detail, action)


UNLOCKS: dict[str, str] = {
    "review_score": "review score (what lateness costs in ratings)",
    "region": "region (where lateness happens geographically)",
    "seller_id": "seller or carrier (which partner is late)",
    "category": "category (which products are late)",
}


def missing_columns_note(df: pd.DataFrame) -> str:
    """One sentence on which optional columns would unlock more analysis ('' if none missing)."""
    missing = [text for col, text in UNLOCKS.items() if not m.has_data(df, col)]
    if not missing:
        return ""
    return "Add more columns to see more: " + "; ".join(missing) + "."


def generate(df: pd.DataFrame, limit: int = 4) -> list[Insight]:
    """All supported findings, most important first."""
    found = [f(df) for f in (review_cost, worst_segment, trend_shift)]
    items = [i for i in found if i is not None]
    items.append(overall(df))
    return items[:limit]
