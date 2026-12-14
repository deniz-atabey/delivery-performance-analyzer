"""Plotly charts for the dashboard.

One palette across the project (notebook, app, PDF): blue for the main
series and on-time, orange for late, grey for context. Every chart has a
single y-axis and hover tooltips; text stays in ink colours.
"""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from core import metrics as m

BLUE, ORANGE, GREY = "#257de0", "#f47230", "#b0b0b0"
INK, INK_2, GRID = "#191919", "#666666", "#ececec"
BUCKET_COLORS = [BLUE, BLUE, ORANGE, ORANGE, ORANGE]
FONT = "Inter, 'Segoe UI', Helvetica, Arial, sans-serif"


def _base(fig: go.Figure, height: int = 340, **layout) -> go.Figure:
    settings = dict(
        height=height,
        margin=dict(l=8, r=8, t=16, b=8),
        font=dict(family=FONT, size=13, color=INK_2),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        hoverlabel=dict(bgcolor="white", bordercolor=GRID, font=dict(family=FONT, color=INK)),
        showlegend=False,
        bargap=0.35,
    )
    settings.update(layout)
    fig.update_layout(**settings)
    fig.update_xaxes(showgrid=False, linecolor="#cccccc", ticks="", zeroline=False)
    fig.update_yaxes(gridcolor=GRID, zeroline=False, linecolor="rgba(0,0,0,0)")
    return fig


def short_label(value: object, width: int = 16) -> str:
    s = str(value)
    return s if len(s) <= width else s[: width - 1] + "…"


def delay_distribution(dist: pd.DataFrame) -> go.Figure:
    """Bars per delay bucket; late buckets in orange, labels show the share."""
    fig = go.Figure(go.Bar(
        x=list(dist.index), y=dist["share"], marker_color=BUCKET_COLORS,
        text=[f"{s:.1%}" for s in dist["share"]], textposition="outside",
        textfont=dict(color=INK, size=13),
        customdata=dist["orders"],
        hovertemplate="<b>%{x}</b><br>%{customdata:,} orders (%{y:.1%})<extra></extra>",
        marker=dict(cornerradius=4),
    ))
    _base(fig)
    fig.update_yaxes(tickformat=".0%", range=[0, min(1.0, dist["share"].max() * 1.18 + 0.02)])
    return fig


def trend_late_rate(t: pd.DataFrame) -> go.Figure:
    """Late rate per period with the typical (median) level as a reference line."""
    t = m.with_gaps(t)
    unit = "Week of" if t.attrs.get("freq") == "W" else "Month"
    typical = t["late_rate"].median()
    fig = go.Figure(go.Scatter(
        x=t.index, y=t["late_rate"], mode="lines", line=dict(color=ORANGE, width=2.5),
        fill="tozeroy", fillcolor="rgba(244,114,48,0.12)",
        customdata=t[["orders"]],
        hovertemplate=f"{unit} %{{x|%d %b %Y}}<br><b>%{{y:.1%}} late</b> · %{{customdata[0]:,}} orders<extra></extra>",
    ))
    fig.add_hline(y=typical, line=dict(color=INK_2, width=1, dash="dot"),
                  annotation_text=f"typical {typical:.1%}", annotation_position="top right",
                  annotation_font=dict(color=INK_2, size=12))
    _base(fig, height=300)
    fig.update_yaxes(tickformat=".0%", rangemode="tozero")
    return fig


def trend_promise_vs_delivery(t: pd.DataFrame) -> go.Figure:
    """Promised lead time vs actual delivery time; the gap between them is the buffer."""
    t = m.with_gaps(t)
    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=t.index, y=t["promised_lead"], mode="lines", name="Promised lead time",
        line=dict(color=GREY, width=2.5),
        hovertemplate="Promised: <b>%{y:.1f} days</b><extra></extra>",
    ))
    fig.add_trace(go.Scatter(
        x=t.index, y=t["delivery_time"], mode="lines", name="Actual delivery time",
        line=dict(color=BLUE, width=2.5), fill="tonexty", fillcolor="rgba(37,125,224,0.08)",
        customdata=t[["buffer"]],
        hovertemplate="Actual: <b>%{y:.1f} days</b><br>Buffer: %{customdata[0]:.1f} days<extra></extra>",
    ))
    _base(fig, height=300, showlegend=True, hovermode="x unified",
          legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, font=dict(color=INK)))
    fig.update_yaxes(title_text="Days", rangemode="tozero")
    return fig


def review_by_delay(ri: pd.DataFrame) -> go.Figure:
    """Average review score per delay bucket; hover shows the 1-2 star share."""
    ri = ri.dropna(subset=["avg_score"])
    colors = [c for b, c in zip(m.BUCKET_ORDER, BUCKET_COLORS) if b in ri.index]
    fig = go.Figure(go.Bar(
        x=list(ri.index), y=ri["avg_score"], marker_color=colors,
        text=[f"{s:.2f}" for s in ri["avg_score"]], textposition="outside",
        textfont=dict(color=INK, size=13),
        customdata=ri[["low_score_share", "orders"]],
        hovertemplate="<b>%{x}</b><br>Average %{y:.2f} stars<br>"
                      "%{customdata[0]:.0%} gave 1-2 stars · %{customdata[1]:,} reviews<extra></extra>",
        marker=dict(cornerradius=4),
    ))
    _base(fig)
    fig.update_yaxes(range=[0, 5.4], dtick=1, title_text="Average review (1-5)")
    return fig


def breakdown_bars(table: pd.DataFrame, overall_late: float, top_n: int = 12) -> go.Figure:
    """Horizontal late-rate bars for the worst groups; orange = worse than overall."""
    t = m.ranked(table).head(top_n).iloc[::-1]
    colors = [ORANGE if r > overall_late else BLUE for r in t["late_rate"]]
    labels = [short_label(i) for i in t.index]
    fig = go.Figure(go.Bar(
        y=labels, x=t["late_rate"], orientation="h", marker_color=colors,
        text=[f"{r:.1%}" for r in t["late_rate"]], textposition="outside",
        textfont=dict(color=INK, size=12),
        customdata=list(zip(t.index.astype(str), t["orders"], t["delivery_time"], t["promised_lead"], t["buffer"])),
        hovertemplate="<b>%{customdata[0]}</b><br>%{x:.1%} late · %{customdata[1]:,} orders<br>"
                      "Delivery %{customdata[2]:.1f} d · Promise %{customdata[3]:.1f} d · "
                      "Buffer %{customdata[4]:.1f} d<extra></extra>",
        marker=dict(cornerradius=4),
    ))
    fig.add_vline(x=overall_late, line=dict(color=INK_2, width=1, dash="dot"),
                  annotation_text=f"overall {overall_late:.1%}", annotation_position="top",
                  annotation_font=dict(color=INK_2, size=12))
    _base(fig, height=max(260, 30 * len(t) + 70), bargap=0.3)
    fig.update_xaxes(tickformat=".0%", showgrid=True, gridcolor=GRID,
                     range=[0, max(t["late_rate"].max(), overall_late) * 1.2 + 0.01])
    fig.update_yaxes(showgrid=False, tickfont=dict(color=INK))
    return fig


def buffer_scatter(table: pd.DataFrame, x_col: str = "buffer") -> go.Figure:
    """Late rate against the promise buffer (or delivery time) per group; bubble = orders."""
    t = m.ranked(table)
    size = 8 + 32 * (t["orders"] / t["orders"].max()) ** 0.5
    x_title = "Promise buffer (days)" if x_col == "buffer" else "Average delivery time (days)"
    fig = go.Figure(go.Scatter(
        x=t[x_col], y=t["late_rate"], mode="markers",
        marker=dict(size=size, color=BLUE, opacity=0.75, line=dict(color="white", width=2)),
        customdata=list(zip(t.index.astype(str), t["orders"])),
        hovertemplate="<b>%{customdata[0]}</b><br>%{y:.1%} late · %{customdata[1]:,} orders<br>"
                      + x_title + ": %{x:.1f}<extra></extra>",
    ))
    _base(fig, height=320)
    fig.update_xaxes(title_text=x_title, showgrid=True, gridcolor=GRID)
    fig.update_yaxes(title_text="Late rate", tickformat=".0%", rangemode="tozero")
    return fig
