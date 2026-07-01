"""
Slideshow runner: widget controls, background thread, and the public
``run_slideshow()`` entry point.

Public API
----------
run_slideshow(ticker_index_df, cds_equity_data, cds_equity_regression_data,
              cds_index, window, start_date=None, end_date=None,
              timer_secs=7, start_ticker=None)
"""

import time
import threading

import pandas as pd
import ipywidgets as widgets
from IPython.display import display

from .config   import INTERESTING_DIR
from .plotting import plot_cds_equity_ts


# ── Shared mutable state ───────────────────────────────────────────────────────
marked_tickers    = {}
_pause_event      = threading.Event()
_pause_event.set()                    # set = running, clear = paused
_rewind_event     = threading.Event()
_rewind_steps     = {"n": 0}
_forward_event    = threading.Event()
_forward_steps    = {"n": 0}
_step_flag        = threading.Event() # one-shot: render one frame while paused
_stop_event       = threading.Event()
current_ticker    = None
current_index     = None
current_img_bytes = None

_worker_thread     = None            # reference to the active slideshow thread
_active_ticker_list = []             # ticker list for the current/last slideshow
_render_ctx        = {}              # data refs needed to render a chart directly


# ── Widgets (created once per kernel session) ──────────────────────────────────
btn_pause = widgets.ToggleButton(
    value        = False,
    description  = "⏸ Pause",
    button_style = "warning",
    layout       = widgets.Layout(width="150px", height="36px"),
)

back_steps_input = widgets.BoundedIntText(
    value  = 1,
    min    = 1,
    max    = 99,
    layout = widgets.Layout(width="60px", height="36px"),
)

btn_back = widgets.Button(
    description  = "⏪ Back",
    button_style = "info",
    layout       = widgets.Layout(width="90px", height="36px"),
)

fwd_steps_input = widgets.BoundedIntText(
    value  = 1,
    min    = 1,
    max    = 99,
    layout = widgets.Layout(width="60px", height="36px"),
)

btn_forward = widgets.Button(
    description  = "Forward ⏩",
    button_style = "info",
    layout       = widgets.Layout(width="110px", height="36px"),
)

btn_mark = widgets.Button(
    description  = "⭐ Mark as Interesting",
    button_style = "success",
    layout       = widgets.Layout(width="210px", height="36px"),
)

status_label = widgets.Label(value="")
controls     = widgets.HBox([
    btn_pause,
    btn_back, back_steps_input,
    fwd_steps_input, btn_forward,
    btn_mark, status_label,
])


# ── Button callbacks ───────────────────────────────────────────────────────────

def on_pause_toggle(change):
    if change["new"]:
        _pause_event.clear()
        btn_pause.description = "▶ Resume"
    else:
        _pause_event.set()
        btn_pause.description = "⏸ Pause"


def _render_at_index(i):
    """Render the chart at ticker-list index i directly (used when thread is dead)."""
    global current_ticker, current_index, current_img_bytes
    if not _active_ticker_list or not _render_ctx:
        status_label.value = "⚠️  No slideshow data loaded."
        return

    total = len(_active_ticker_list)
    i     = max(0, min(total - 1, i))
    ticker = _active_ticker_list[i]
    ctx    = _render_ctx

    status_label.value = f"[{i+1}/{total}]  loading {ticker}…"

    live_eq = live_cds = None
    cds_mappings = ctx.get("cds_mappings")
    if cds_mappings is not None:
        row = cds_mappings[cds_mappings["CDS_Ticker"] == ticker]
        if not row.empty:
            eq_val  = row["live_equity_price"].iloc[0]
            cds_val = row["live_cds_spread"].iloc[0]
            if pd.notna(eq_val) and pd.notna(cds_val):
                live_eq  = float(eq_val)
                live_cds = float(cds_val)

    img, img_bytes = plot_cds_equity_ts(
        ticker, ctx["window"],
        ctx["cds_equity_data"], ctx["cds_equity_regression_data"],
        ctx["start_date"], ctx["end_date"],
        live_equity_price=live_eq, live_cds_spread=live_cds,
    )

    current_ticker    = ticker
    current_index     = i + 1
    current_img_bytes = img_bytes
    status_label.value = f"[{i+1}/{total}]  {ticker}"

    chart_out = ctx["chart_output"]
    chart_out.outputs = ()
    chart_out.append_display_data(img)


def _thread_alive():
    return _worker_thread is not None and _worker_thread.is_alive()


def on_back_clicked(_):
    if _thread_alive():
        _rewind_steps["n"] = back_steps_input.value
        _rewind_event.set()
    else:
        new_i = (current_index or 1) - 1 - back_steps_input.value
        threading.Thread(target=_render_at_index, args=(new_i,), daemon=True).start()


def on_forward_clicked(_):
    if _thread_alive():
        _forward_steps["n"] = fwd_steps_input.value
        _forward_event.set()
    else:
        new_i = (current_index or 1) - 1 + fwd_steps_input.value
        threading.Thread(target=_render_at_index, args=(new_i,), daemon=True).start()


def on_mark_clicked(_):
    if not current_ticker:
        status_label.value = "⚠️  No ticker loaded yet."
        return

    ts          = pd.Timestamp.now().strftime("%Y-%m-%dT%H-%M-%S")
    ticker_snap = current_ticker
    bytes_snap  = current_img_bytes
    marked_tickers[ticker_snap] = {"marked_at": ts, "index": current_index}

    def _save():
        if bytes_snap:
            fname = INTERESTING_DIR / f"{ts}_{ticker_snap}.png"
            fname.write_bytes(bytes_snap)
            status_label.value = f"✅ Saved: {fname.name}"
        else:
            status_label.value = f"✅ Marked: {ticker_snap} (no image to save)"

    threading.Thread(target=_save, daemon=True).start()


btn_pause.observe(on_pause_toggle, names="value")
btn_back.on_click(on_back_clicked)
btn_forward.on_click(on_forward_clicked)
btn_mark.on_click(on_mark_clicked)


# ── Slideshow internals ────────────────────────────────────────────────────────

def _pauseable_sleep(total_secs, interval=0.25):
    """Sleep for *total_secs*, waking early if a stop/rewind/forward event fires."""
    elapsed = 0.0
    while elapsed < total_secs:
        if _rewind_event.is_set() or _forward_event.is_set() or _stop_event.is_set():
            return
        if not _pause_event.wait(timeout=0.05):
            continue                  # paused — poll without advancing elapsed
        time.sleep(interval)
        elapsed += interval


def _wait_for_tick():
    """
    Block until the slideshow is running, OR a one-shot step flag allows one
    render, OR a rewind/forward event arrives (caller must handle the event).
    """
    while True:
        if _pause_event.is_set() or _step_flag.is_set() or _stop_event.is_set():
            _step_flag.clear()
            return
        if _rewind_event.is_set() or _forward_event.is_set():
            return
        time.sleep(0.05)


def _apply_step_event(i, total):
    """
    Process a pending rewind or forward event.  Returns (new_i, consumed) where
    consumed=True means a step event was handled and _step_flag has been set so
    the next _wait_for_tick() call returns immediately (allowing one render while
    the slideshow remains paused).
    """
    if _rewind_event.is_set():
        i = max(0, i - _rewind_steps["n"])
        _rewind_steps["n"] = 0
        _rewind_event.clear()
        _step_flag.set()
        return i, True
    if _forward_event.is_set():
        i = min(total - 1, i + _forward_steps["n"])
        _forward_steps["n"] = 0
        _forward_event.clear()
        _step_flag.set()
        return i, True
    return i, False


def _slideshow_worker(
    ticker_list, window, start_date, end_date, timer_secs,
    chart_output, cds_equity_data, cds_equity_regression_data, cds_mappings,
):
    global current_ticker, current_index, current_img_bytes

    total = len(ticker_list)
    time.sleep(1.5)

    i = 0
    while i < total:
        if _stop_event.is_set():
            return

        # Handle any step event that arrived before we started waiting
        i, _ = _apply_step_event(i, total)

        _wait_for_tick()

        if _stop_event.is_set():
            return

        # If a step event fired *during* _wait_for_tick, loop back so
        # _apply_step_event can adjust i before we render.
        if _rewind_event.is_set() or _forward_event.is_set():
            continue

        ticker    = ticker_list[i]
        slide_num = i + 1

        status_label.value = f"[{slide_num}/{total}]  loading {ticker}…"

        live_eq = live_cds = None
        if cds_mappings is not None:
            row = cds_mappings[cds_mappings["CDS_Ticker"] == ticker]
            if not row.empty:
                eq_val  = row["live_equity_price"].iloc[0]
                cds_val = row["live_cds_spread"].iloc[0]
                if pd.notna(eq_val) and pd.notna(cds_val):
                    live_eq  = float(eq_val)
                    live_cds = float(cds_val)

        img, img_bytes = plot_cds_equity_ts(
            ticker, window,
            cds_equity_data, cds_equity_regression_data,
            start_date, end_date,
            live_equity_price=live_eq, live_cds_spread=live_cds,
        )

        if _stop_event.is_set():
            return

        current_ticker     = ticker
        current_index      = slide_num
        current_img_bytes  = img_bytes
        status_label.value = f"[{slide_num}/{total}]  {ticker}"

        chart_output.outputs = ()
        chart_output.append_display_data(img)

        _pauseable_sleep(timer_secs)

        # After sleep: handle step event (sets _step_flag so next loop
        # iteration renders immediately even while paused) or advance normally.
        i, stepped = _apply_step_event(i, total)
        if not stepped:
            i += 1

    chart_output.outputs = ()
    chart_output.append_stdout("✅ Slideshow complete.\n")
    if marked_tickers:
        lines = f"\n⭐ {len(marked_tickers)} ticker(s) marked as interesting:\n"
        for t, meta in marked_tickers.items():
            lines += f"   {meta['index']:>3}.  {t:<20}  (marked at {meta['marked_at']})\n"
        chart_output.append_stdout(lines)
    else:
        chart_output.append_stdout("No tickers were marked.\n")

    status_label.value = "✅ Done"
    current_ticker = None


# ── Public entry point ─────────────────────────────────────────────────────────

def run_slideshow(
    ticker_index_df,
    cds_equity_data,
    cds_equity_regression_data,
    cds_index,
    window,
    start_date=None,
    end_date=None,
    timer_secs=7,
    start_ticker=None,
    cds_mappings=None,
):
    """
    Launch the interactive slideshow in a Jupyter notebook cell.

    Parameters
    ----------
    ticker_index_df : pd.DataFrame
        DataFrame with columns ``market_cds_ticker`` and ``cds_index``
        (produced by the data-prep cell in the notebook).
    cds_equity_data : pd.DataFrame
        Raw CDS/equity price data (``cds_equity_data_silver``).
    cds_equity_regression_data : pd.DataFrame
        Regression results (``cds_equity_regression_results_gold``).
    cds_index : str
        Index to filter on (e.g. ``"HY"``, ``"IG"``, ``"XO"``).
    window : {"3m", "6m", "1y", "2y"}
        Regression window length passed to each chart.
    start_date, end_date : str or None
        ISO-date strings to restrict the regression time range.
    timer_secs : float
        Seconds to display each slide before auto-advancing.
    start_ticker : str or None
        Resume the slideshow from this ticker (must exist in *cds_index*).
    """
    global current_ticker, current_index, _worker_thread, _active_ticker_list, _render_ctx

    # Stop any running slideshow before starting a new one
    _stop_event.set()
    _pause_event.set()
    time.sleep(0.3)
    _stop_event.clear()
    _rewind_event.clear()
    _forward_event.clear()
    _step_flag.clear()

    ticker_list = (
        ticker_index_df[ticker_index_df["cds_index"] == cds_index]["market_cds_ticker"]
        .tolist()
    )

    start_idx = 0
    if start_ticker:
        if start_ticker not in ticker_list:
            raise ValueError(
                f"start_ticker '{start_ticker}' not found in {cds_index} index. "
                f"Available tickers: {ticker_list}"
            )
        start_idx = ticker_list.index(start_ticker)

    ticker_list = ticker_list[start_idx:]

    btn_pause.value       = True
    btn_pause.description = "▶ Resume"
    _pause_event.clear()   # start paused
    _step_flag.set()       # allow one render so the first chart displays immediately
    status_label.value    = "⏳ Initializing..."

    chart_output = widgets.Output()
    display(controls)
    display(chart_output)

    _active_ticker_list = ticker_list
    _render_ctx = {
        "window":                      window,
        "start_date":                  start_date,
        "end_date":                    end_date,
        "cds_equity_data":             cds_equity_data,
        "cds_equity_regression_data":  cds_equity_regression_data,
        "cds_mappings":                cds_mappings,
        "chart_output":                chart_output,
    }

    _worker_thread = threading.Thread(
        target=_slideshow_worker,
        args=(
            ticker_list, window, start_date, end_date, timer_secs,
            chart_output, cds_equity_data, cds_equity_regression_data, cds_mappings,
        ),
        daemon=True,
    )
    _worker_thread.start()
