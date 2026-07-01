from pathlib import Path

# ── Chart size config ──────────────────────────────────────────────────────────
FIGSIZE      = (8, 10)    # (width, height) in inches
FIG_DPI      = 90
FONT_SIZE    = 7          # ~30% smaller than matplotlib default (10)
MARKER_SMALL = 20         # scatter older points
MARKER_LARGE = 40         # scatter recent points

# ── Paths ──────────────────────────────────────────────────────────────────────
# Resolves relative to wherever the notebook kernel's CWD is set (typically
# the directory containing the notebook, i.e. app/).
INTERESTING_DIR = Path.cwd() / "interesting_charts"
INTERESTING_DIR.mkdir(exist_ok=True)
