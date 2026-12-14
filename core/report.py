"""PDF report: a 2-3 page summary a manager can read without opening the app.

Page 1: title, scope, KPIs and the plain-English findings (core/insights).
Page 2: delay distribution, review impact (if available) and the trend.
Page 3 (if region/seller/category exist): where lateness happens, plus method notes.

Charts are drawn with matplotlib (no browser or Kaleido needed on Streamlit
Cloud). Text uses DejaVu Sans, shipped with matplotlib, so Turkish and other
non-Latin-1 characters in region or category names print correctly.
"""

from __future__ import annotations

import io
from datetime import date
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker as mtick  # noqa: E402
import pandas as pd  # noqa: E402
from fpdf import FPDF  # noqa: E402

from core import insights, metrics  # noqa: E402

BLUE, ORANGE, GREY = "#257de0", "#f47230", "#b0b0b0"
INK, INK_2, GRID, PANEL = "#191919", "#666666", "#ececec", "#f5f7fa"
BUCKET_COLORS = [BLUE, BLUE, ORANGE, ORANGE, ORANGE]
BUCKET_TICKS = {b: b.replace(" days late", "\ndays late") for b in metrics.BUCKET_ORDER}
FONT_DIR = Path(matplotlib.get_data_path()) / "fonts" / "ttf"
DIM_LABELS = {"region": "Region", "seller_id": "Seller", "category": "Category"}

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 9,
    "axes.edgecolor": "#cccccc", "axes.labelcolor": INK_2, "axes.titlecolor": INK,
    "axes.titlesize": 10, "axes.titleweight": "bold", "axes.titlelocation": "left",
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
    "xtick.color": INK_2, "ytick.color": INK_2, "legend.frameon": False,
})


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _png(fig: plt.Figure) -> io.BytesIO:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=200, bbox_inches="tight")
    plt.close(fig)
    buf.seek(0)
    return buf


# --- charts ------------------------------------------------------------------

def chart_delay_distribution(df: pd.DataFrame) -> io.BytesIO:
    dist = metrics.delay_distribution(df)
    fig, ax = plt.subplots(figsize=(4.6, 2.6))
    bars = ax.bar([BUCKET_TICKS[b] for b in dist.index], dist["share"], color=BUCKET_COLORS, width=0.62)
    for b, s in zip(bars, dist["share"]):
        ax.text(b.get_x() + b.get_width() / 2, s + 0.015, f"{s:.1%}", ha="center", color=INK, fontsize=8)
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0))
    ax.set_ylim(0, min(1.0, dist["share"].max() * 1.2 + 0.03))
    ax.grid(axis="x", visible=False)
    ax.tick_params(axis="x", labelsize=7.5)
    ax.set_title("Orders by delay against the promise")
    return _png(fig)


def chart_reviews(df: pd.DataFrame) -> io.BytesIO:
    ri = metrics.review_impact(df).dropna(subset=["avg_score"])
    colors = [c for b, c in zip(metrics.BUCKET_ORDER, BUCKET_COLORS) if b in ri.index]
    fig, ax = plt.subplots(figsize=(4.6, 2.6))
    bars = ax.bar([BUCKET_TICKS[b] for b in ri.index], ri["avg_score"], color=colors, width=0.62)
    for b, (score, low) in zip(bars, ri[["avg_score", "low_score_share"]].values):
        ax.text(b.get_x() + b.get_width() / 2, score + 0.1, f"{score:.2f}", ha="center", color=INK, fontsize=8)
        ax.text(b.get_x() + b.get_width() / 2, 0.15, f"{low:.0%}\n1-2★", ha="center", color="white", fontsize=6.5)
    ax.set_ylim(0, 5.3)
    ax.grid(axis="x", visible=False)
    ax.tick_params(axis="x", labelsize=7.5)
    ax.set_title("Average review score by delay")
    return _png(fig)


def chart_trend(t: pd.DataFrame) -> io.BytesIO:
    unit = "week" if t.attrs.get("freq") == "W" else "month"
    t = metrics.with_gaps(t)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(9.4, 4.6), sharex=True,
                                   gridspec_kw={"height_ratios": [1, 1]})
    ax1.fill_between(t.index, t["late_rate"], color=ORANGE, alpha=0.15, linewidth=0)
    ax1.plot(t.index, t["late_rate"], color=ORANGE, linewidth=1.8)
    typical = t["late_rate"].median()
    ax1.axhline(typical, color=INK_2, linewidth=0.8, linestyle=":")
    ax1.text(t.index[0], typical, f" typical {typical:.1%}", color=INK_2, fontsize=7.5, va="bottom")
    ax1.yaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0))
    ax1.set_ylim(bottom=0)
    ax1.set_title(f"Late rate by {unit}")

    ax2.plot(t.index, t["promised_lead"], color=GREY, linewidth=1.8, label="Promised lead time")
    ax2.plot(t.index, t["delivery_time"], color=BLUE, linewidth=1.8, label="Actual delivery time")
    ax2.fill_between(t.index, t["delivery_time"], t["promised_lead"], color=BLUE, alpha=0.08, linewidth=0)
    ax2.set_ylim(bottom=0)
    ax2.set_ylabel("Days")
    ax2.set_title("Promise vs actual delivery time (the gap is the buffer)")
    ax2.legend(loc="upper right", fontsize=7.5, ncol=2)
    fig.tight_layout()
    return _png(fig)


def chart_breakdown(table: pd.DataFrame, overall_late: float, top_n: int = 10) -> io.BytesIO:
    t = metrics.ranked(table).head(top_n).iloc[::-1]
    labels = [insights.display_name(i, 28) for i in t.index]
    colors = [ORANGE if r > overall_late else BLUE for r in t["late_rate"]]
    fig, ax = plt.subplots(figsize=(4.6, 0.28 * len(t) + 0.9))
    ax.barh(labels, t["late_rate"], color=colors, height=0.62)
    for y, r in enumerate(t["late_rate"]):
        ax.text(r + 0.003, y, f"{r:.1%}", va="center", color=INK, fontsize=7.5)
    ax.axvline(overall_late, color=INK_2, linewidth=0.8, linestyle=":")
    ax.xaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0))
    ax.set_xlim(0, max(t["late_rate"].max(), overall_late) * 1.22 + 0.005)
    ax.grid(axis="y", visible=False)
    ax.tick_params(axis="y", labelsize=7.5)
    ax.set_title(f"Late rate, worst {len(t)} (dotted = overall {overall_late:.1%})", fontsize=9)
    return _png(fig)


def chart_buffer_scatter(table: pd.DataFrame) -> io.BytesIO:
    t = metrics.ranked(table)
    fig, ax = plt.subplots(figsize=(4.6, 3.0))
    sizes = 15 + 300 * (t["orders"] / t["orders"].max())
    ax.scatter(t["buffer"], t["late_rate"], s=sizes, color=BLUE, alpha=0.7, edgecolor="white", linewidth=1)
    ax.yaxis.set_major_formatter(mtick.PercentFormatter(1, decimals=0))
    ax.set_xlabel("Promise buffer (days)")
    ax.set_ylabel("Late rate")
    corr = metrics.driver_correlations(table)
    ax.set_title(f"Late rate vs promise buffer (r = {corr['buffer']:+.2f})", fontsize=9)
    return _png(fig)


# --- document ------------------------------------------------------------------

class _Report(FPDF):
    def __init__(self, title: str, source: str) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self.doc_title = title
        self.source = source
        self.add_font("DejaVu", "", str(FONT_DIR / "DejaVuSans.ttf"))
        self.add_font("DejaVu", "B", str(FONT_DIR / "DejaVuSans-Bold.ttf"))
        self.set_auto_page_break(auto=True, margin=16)
        self.set_margins(16, 14, 16)
        self.set_title(title)
        self.set_creator("Delivery Performance Analyzer")

    def footer(self) -> None:
        self.set_y(-11)
        self.set_font("DejaVu", "", 7.5)
        self.set_text_color(*_hex(INK_2))
        self.cell(0, 5, f"Delivery Performance Analyzer · {self.source}", align="L")
        self.set_x(self.l_margin)
        self.cell(0, 5, f"Page {self.page_no()} / {{nb}}", align="R")

    # helpers
    def ink(self, c: str) -> None:
        self.set_text_color(*_hex(c))

    def h1(self, text: str) -> None:
        self.set_font("DejaVu", "B", 19)
        self.ink(INK)
        self.multi_cell(0, 9, text, new_x="LMARGIN", new_y="NEXT")

    def h2(self, text: str, note: str = "") -> None:
        self.ln(2)
        self.set_font("DejaVu", "B", 12.5)
        self.ink(INK)
        self.multi_cell(0, 7, text, new_x="LMARGIN", new_y="NEXT")
        if note:
            self.set_font("DejaVu", "", 8.5)
            self.ink(INK_2)
            self.multi_cell(0, 4.4, note, new_x="LMARGIN", new_y="NEXT")
        self.ln(1.5)

    def para(self, text: str, size: float = 9, color: str = INK, bold: bool = False, h: float = 4.6) -> None:
        self.set_font("DejaVu", "B" if bold else "", size)
        self.ink(color)
        self.multi_cell(0, h, text, new_x="LMARGIN", new_y="NEXT")

    @property
    def content_w(self) -> float:
        return self.w - self.l_margin - self.r_margin

    def kpi_row(self, items: list[tuple[str, str]]) -> None:
        gap = 3
        w = (self.content_w - gap * (len(items) - 1)) / len(items)
        y = self.get_y()
        for i, (label, value) in enumerate(items):
            x = self.l_margin + i * (w + gap)
            self.set_fill_color(*_hex(PANEL))
            self.rect(x, y, w, 19, style="F", round_corners=True, corner_radius=2)
            self.set_xy(x + 3, y + 2.6)
            self.set_font("DejaVu", "", 7.5)
            self.ink(INK_2)
            self.cell(w - 6, 4, label)
            self.set_xy(x + 3, y + 8)
            self.set_font("DejaVu", "B", 14)
            self.ink(INK)
            self.cell(w - 6, 8, value)
        self.set_y(y + 23)

    def finding(self, n: int, item: insights.Insight) -> None:
        accent = BLUE if item.key == "overall" else ORANGE
        top = self.get_y()
        if top > self.h - 50:
            self.add_page()
            top = self.get_y()
        self.set_x(self.l_margin + 5)
        self.set_font("DejaVu", "B", 10.5)
        self.ink(INK)
        self.multi_cell(self.content_w - 5, 5.4, f"{n}. {item.headline}", new_x="LMARGIN", new_y="NEXT")
        self.set_x(self.l_margin + 5)
        self.set_font("DejaVu", "", 8.8)
        self.ink("#333333")
        self.multi_cell(self.content_w - 5, 4.5, item.detail, new_x="LMARGIN", new_y="NEXT")
        if item.action:
            self.set_x(self.l_margin + 5)
            self.set_font("DejaVu", "B", 8.8)
            self.ink(BLUE)
            self.multi_cell(self.content_w - 5, 4.6, f"→ {item.action}", new_x="LMARGIN", new_y="NEXT")
        bottom = self.get_y()
        self.set_fill_color(*_hex(accent))
        self.rect(self.l_margin, top + 0.6, 1.3, bottom - top - 0.6, style="F")
        self.ln(4)

    def image_at(self, img: io.BytesIO, x: float, w: float) -> float:
        """Place an image at the current y; return its bottom y."""
        info = self.image(img, x=x, y=self.get_y(), w=w)
        return self.get_y() + info.rendered_height


def _fmt_pct(x: float) -> str:
    return "–" if pd.isna(x) else f"{x * 100:.1f}%"


def _fmt_days(x: float) -> str:
    return "–" if pd.isna(x) else f"{x:.1f} d"


def build_report(
    df: pd.DataFrame,
    source_label: str,
    total_rows: int | None = None,
    dropped: dict[str, int] | None = None,
    filters_note: str = "",
    title: str = "Delivery Performance Report",
) -> bytes:
    """Render the PDF for an enriched (add_delivery_columns), filtered frame. Returns PDF bytes."""
    pdf = _Report(title, source_label)
    pdf.add_page()

    # --- page 1: scope, KPIs, findings
    pdf.h1(title)
    start, end = df["order_date"].min(), df["order_date"].max()
    pdf.para(f"{source_label} · orders placed {start:%d %b %Y} to {end:%d %b %Y}", 9.5, INK_2)
    pdf.ln(1)
    scope = f"{len(df):,} delivered orders analyzed"
    if total_rows:
        scope += f" out of {total_rows:,} rows in the file"
    if dropped:
        scope += " (left out: " + "; ".join(f"{k.lower()} {v:,}" for k, v in dropped.items()) + ")"
    scope += f". {filters_note}" if filters_note else "."
    scope += f" Generated {date.today():%d %b %Y}."
    pdf.para(scope, 8.3, INK_2, h=4.2)
    pdf.ln(4)

    k = metrics.kpis(df)
    pdf.kpi_row([
        ("Delivered orders", f"{k['orders']:,}"),
        ("On-time rate", _fmt_pct(k["on_time_rate"])),
        ("Avg delay if late", _fmt_days(k["avg_delay_late"])),
        ("Avg delivery time", _fmt_days(k["avg_delivery_time"])),
        ("Promise buffer", _fmt_days(k["avg_buffer"])),
    ])

    pdf.h2("Key findings", "Generated from the data with the same rules as the dashboard.")
    for n, item in enumerate(insights.generate(df), start=1):
        pdf.finding(n, item)
    note = insights.missing_columns_note(df)
    if note:
        pdf.ln(1)
        pdf.para(note, 8.5, INK_2, h=4.4)

    # --- page 2: distribution, reviews, trend
    pdf.add_page()
    pdf.h2("How late, and what it costs",
           "Delay is counted in calendar days against the promised date; arriving on the promised day is on time.")
    half = (pdf.content_w - 6) / 2
    y0 = pdf.get_y()
    bottom = pdf.image_at(chart_delay_distribution(df), pdf.l_margin, half)
    if metrics.has_data(df, "review_score"):
        pdf.set_y(y0)
        bottom = max(bottom, pdf.image_at(chart_reviews(df), pdf.l_margin + half + 6, half))
    pdf.set_y(bottom + 4)

    trend = metrics.trend(df)
    if len(trend) >= 3:
        unit = "week" if trend.attrs["freq"] == "W" else "month"
        cut = int(metrics.trend(df, drop_incomplete=False)["incomplete"].sum())
        note = f"Orders grouped by the {unit} they were placed."
        if cut:
            note += (f" The last {cut} {unit}s look incomplete and are left out." if cut > 1
                     else f" The last {unit} looks incomplete and is left out.")
        pdf.h2("Trend", note)
        pdf.set_y(pdf.image_at(chart_trend(trend), pdf.l_margin, pdf.content_w) + 2)

    if pdf.get_y() > pdf.h - 55:
        pdf.add_page()
    pdf.h2("How the numbers are calculated")
    pdf.para(
        "Late: delivered after the promised date (calendar days). Avg delay if late: late orders only. "
        "Delivery time: order to delivery. Promise buffer: promised lead time minus actual delivery time; "
        "a small buffer leaves no room for a slow week. Trend: weekly when the typical week has 30+ orders, "
        "otherwise monthly; trailing periods that look cut off are left out. Rankings need 30+ orders.",
        8.3, INK_2, h=4.3,
    )

    # --- page 3: where lateness happens
    dims = [d for d in DIM_LABELS if metrics.has_data(df, d)]
    shown = False
    overall_late = df["is_late"].mean()
    for dim in dims:
        table = metrics.breakdown(df, dim)
        ranked = metrics.ranked(table)
        if len(ranked) < 2:
            continue
        if not shown:
            pdf.add_page()
            pdf.h2("Where lateness happens",
                   f"Groups with fewer than {metrics.MIN_ORDERS} orders are not ranked. "
                   "Orange = later than overall.")
            shown = True
        if pdf.get_y() > pdf.h - 80:
            pdf.add_page()
        pdf.para(f"By {DIM_LABELS[dim].lower()} ({len(ranked):,} ranked)", 10, INK, bold=True)
        pdf.ln(1)
        y0 = pdf.get_y()
        bottom = pdf.image_at(chart_breakdown(table, overall_late), pdf.l_margin, half)
        if len(ranked) >= 5:
            pdf.set_y(y0)
            bottom = max(bottom, pdf.image_at(chart_buffer_scatter(table), pdf.l_margin + half + 6, half))
        pdf.set_y(bottom + 5)

    return bytes(pdf.output())
