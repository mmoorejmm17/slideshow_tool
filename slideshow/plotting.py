"""
Plotting helpers for the CDS-equity timeseries tool.

Public API
----------
plot_cds_equity_ts(ticker, window, cds_equity_data, cds_equity_regression_data,
                   start_date=None, end_date=None)
    → (IPython.display.HTML, bytes)
"""

import io
import base64

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from IPython.display import HTML

from .config import FIGSIZE, FIG_DPI, FONT_SIZE, MARKER_SMALL, MARKER_LARGE


# ── Low-level helpers ──────────────────────────────────────────────────────────

def add_right_label(ax, x, y, text, color, x_offset):
    """Annotate the right edge of a time-series axis with a rounded text box."""
    ax.text(
        x + x_offset, y, text,
        va="center", ha="left", fontsize=FONT_SIZE, color=color,
        bbox=dict(facecolor="white", edgecolor=color, boxstyle="round,pad=0.2"),
    )


def add_scatter_with_fit(ax, df, highlight_last_n=5, live_equity_price=None, live_cds_spread=None):
    """
    Scatter equity price vs CDS spread, colour-coding by chronological tercile,
    then overlay an OLS best-fit line with R².
    """
    if len(df) < 2:
        ax.scatter(df["equity_price"], df["conv_spread"])
        return

    recent = df.tail(highlight_last_n)
    older  = df.iloc[:-highlight_last_n] if len(df) > highlight_last_n else pd.DataFrame()

    if not older.empty:
        n      = len(older)
        early  = older.iloc[:n // 3]
        middle = older.iloc[n // 3 : 2 * n // 3]
        late   = older.iloc[2 * n // 3:]

        ax.scatter(early["equity_price"],  early["conv_spread"],  color="#FF8C00", alpha=0.7, s=MARKER_SMALL, label="Early")
        ax.scatter(middle["equity_price"], middle["conv_spread"], color="#1E90FF", alpha=0.7, s=MARKER_SMALL, label="Middle")
        ax.scatter(late["equity_price"],   late["conv_spread"],   color="#3CB371", alpha=0.7, s=MARKER_SMALL, label="Late")

    ax.scatter(
        recent["equity_price"], recent["conv_spread"],
        color="#00FF7F", alpha=0.95, s=MARKER_LARGE,
        edgecolors="#006400", linewidths=0.6, zorder=5,
        label=f"Latest {min(highlight_last_n, len(df))} points",
    )

    x = df["equity_price"]
    y = df["conv_spread"]
    m, b      = np.polyfit(x, y, 1)
    x_fit     = np.linspace(x.min(), x.max(), 100)
    y_fit     = m * x_fit + b
    y_pred    = m * x + b
    ss_res    = ((y - y_pred) ** 2).sum()
    ss_tot    = ((y - y.mean()) ** 2).sum()
    r_squared = 1 - ss_res / ss_tot

    ax.plot(x_fit, y_fit, linestyle="--", label=f"Best fit: y = {m:.2f}x + {b:.2f}, R² = {r_squared:.2f}")

    latest = df.iloc[-1]
    ax.annotate(
        f"Latest\n{pd.Timestamp(latest['published_date']).date()}"
        f"\nCDS: {latest['conv_spread']:.2f}\nEquity: {latest['equity_price']:.2f}",
        xy=(latest["equity_price"], latest["conv_spread"]),
        xytext=(10, 10), textcoords="offset points", fontsize=FONT_SIZE,
        arrowprops=dict(arrowstyle="->", color="black"),
        bbox=dict(facecolor="white", edgecolor="black", boxstyle="round,pad=0.3"),
    )

    if live_equity_price is not None and live_cds_spread is not None:
        ax.scatter(
            live_equity_price, live_cds_spread,
            color="mediumpurple", s=MARKER_LARGE * 1.5,
            edgecolors="purple", linewidths=0.8, zorder=7,
            label=f"Live (Eq={live_equity_price:.2f}, CDS={live_cds_spread:.1f})",
        )


# ── Main plotting function ─────────────────────────────────────────────────────

def plot_cds_equity_ts(
    ticker,
    window,
    cds_equity_data,
    cds_equity_regression_data,
    start_date=None,
    end_date=None,
    live_equity_price=None,
    live_cds_spread=None,
):
    """
    Generate a 3-panel CDS vs equity chart for a single ticker.

    Parameters
    ----------
    ticker : str
        CDS market ticker (e.g. ``"SHW"``).
    window : {"3m", "6m", "1y", "2y"}
        Regression window length.
    cds_equity_data : pd.DataFrame
        Raw price data (``cds_equity_data_silver``).
    cds_equity_regression_data : pd.DataFrame
        Regression results (``cds_equity_regression_results_gold``).
    start_date, end_date : str or None
        Optional ISO-date strings to restrict the regression time range.

    Returns
    -------
    html : IPython.display.HTML
        Inline base64-encoded PNG ready for ``display()`` in a notebook.
    img_bytes : bytes
        Raw PNG bytes — used by the slideshow runner to save marked charts.
    """
    window_map = {"3m": 91, "6m": 182, "1y": 365, "2y": 730}
    if window not in window_map:
        raise ValueError(f"window must be one of {list(window_map)}, got '{window}'")
    window_length = window_map[window]


    reg_mask = (
        (cds_equity_regression_data["ticker"] == ticker) &
        (cds_equity_regression_data["window_tag"] == window)
    )
    regression_pdf = cds_equity_regression_data.loc[
        reg_mask, ["window_end", "y_t", "yt_pred", "yt_diff"]
    ].copy()
    regression_pdf["window_end"] = pd.to_datetime(regression_pdf["window_end"])

    if start_date:
        regression_pdf = regression_pdf[regression_pdf["window_end"] >= pd.to_datetime(start_date)]
    if end_date:
        regression_pdf = regression_pdf[regression_pdf["window_end"] <= pd.to_datetime(end_date)]

    regression_pdf = regression_pdf.sort_values("window_end")

    last_date  = regression_pdf["window_end"].max()
    first_date = last_date - pd.DateOffset(days=window_length)

    eq_dates = pd.to_datetime(cds_equity_data["published_date"])
    eq_mask  = (
        (cds_equity_data["market_cds_ticker"] == ticker) &
        (eq_dates >= first_date) &
        (eq_dates <= last_date)
    )
    scatter_df = (
        cds_equity_data
        .loc[eq_mask, ["published_date", "conv_spread", "equity_price"]]
        .dropna(subset=["published_date", "conv_spread", "equity_price"])
        .copy()
    )
    scatter_df["published_date"] = pd.to_datetime(scatter_df["published_date"])
    scatter_df = scatter_df.sort_values("published_date")

    with plt.style.context("default"):
        plt.rcParams.update({"font.size": FONT_SIZE})
        fig, (ax0, ax1, ax2) = plt.subplots(3, 1, figsize=FIGSIZE)

        add_scatter_with_fit(ax0, scatter_df, highlight_last_n=5,
                             live_equity_price=live_equity_price, live_cds_spread=live_cds_spread)
        ax0.set_xlabel("Equity Price")
        ax0.set_ylabel("CDS Spread")
        ax0.set_title(f"Ticker: {ticker} CDS vs Equity ({window} Latest Window)")
        ax0.legend()

        line1, = ax1.plot(regression_pdf["window_end"], regression_pdf["y_t"],     label="Actual (y_t)")
        line2, = ax1.plot(regression_pdf["window_end"], regression_pdf["yt_pred"], label="Predicted (yt_pred)")
        ax1.set_ylabel("Spread")
        ax1.set_title(f"Ticker: {ticker} Actual vs Predicted ({window})")
        ax1.legend()

        line3, = ax2.plot(regression_pdf["window_end"], regression_pdf["yt_diff"], linestyle="--", label="Difference")
        ax2.axhline(0, color="black", linewidth=1)
        max_abs = regression_pdf["yt_diff"].abs().max()
        ax2.set_ylim(-max_abs, max_abs)
        ax2.set_xlabel("Window End Date")
        ax2.set_ylabel("Difference")
        ax2.set_title(f"Ticker: {ticker} Actual vs Predicted DIFF ({window})")
        ax2.legend()

        last_row = regression_pdf.iloc[-1]
        x_last   = last_row["window_end"]
        x_offset = pd.Timedelta(days=10)

        ax1.set_xlim(regression_pdf["window_end"].min(), x_last + x_offset)
        ax2.set_xlim(regression_pdf["window_end"].min(), x_last + x_offset)

        add_right_label(ax1, x_last, last_row["y_t"],     f'{last_row["y_t"]:.2f}',     line1.get_color(), x_offset)
        add_right_label(ax1, x_last, last_row["yt_pred"], f'{last_row["yt_pred"]:.2f}', line2.get_color(), x_offset)
        add_right_label(ax2, x_last, last_row["yt_diff"], f'{last_row["yt_diff"]:.2f}', line3.get_color(), x_offset)

        plt.xticks(rotation=45)
        plt.tight_layout()

        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=FIG_DPI, bbox_inches="tight", facecolor="white")
        img_bytes = buf.getvalue()
        buf.seek(0)
        img_b64 = base64.b64encode(buf.read()).decode("utf-8")
        plt.close(fig)

    html = HTML(f'<img src="data:image/png;base64,{img_b64}" style="display:block; max-width:100%;"/>')
    return html, img_bytes
