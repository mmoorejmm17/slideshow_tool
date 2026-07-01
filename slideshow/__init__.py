"""
CDS Equity Timeseries Slideshow Tool — importable package.

Typical notebook usage::

    from slideshow.plotting import plot_cds_equity_ts
    from slideshow.runner   import run_slideshow
"""

from .plotting import plot_cds_equity_ts
from .runner   import run_slideshow

__all__ = ["plot_cds_equity_ts", "run_slideshow"]
