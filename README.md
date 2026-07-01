# timeseries-slideshow-tool

Iterate through time series charts (CDS/equity, etc.) as a slideshow to spot trade ideas.

## Prerequisites

- Python >=3.12,<3.15
- [Poetry](https://python-poetry.org/) 2.x
- Shared drive access to `S:\Structured Credit\Matt Stuff\claude_repos\bbg_utils` (installed as a local path dependency — see below)
- Bloomberg Terminal running locally (required by `xbbg`/`bbg_utils` for BBG data pulls)
- Databricks access — the notebook connects via OAuth (`databricks-oauth`), so the first query of a session will pop a browser login

## Setup

```bash
poetry install
```

This installs the project's dependencies, including `bbg-utils`, which is pulled directly from the shared drive path pinned in `pyproject.toml` (`[tool.poetry.dependencies]`). If that repo moves, update the `path` there and re-run `poetry lock`.

## Running

```bash
poetry run jupyter lab
```

Open a notebook under `app/` (e.g. `cds_equity_ts.ipynb`) and run all cells.

## Data & caching

- Databricks query results are cached to `cache/` as `.parquet` files, refreshed once per day (see `is_fresh` in the notebook). Delete a cache file to force a refetch.
- Charts you flag as interesting are saved to `app/interesting_charts/` (see `slideshow/config.py`).
- `cache/`, `*.parquet`, `*.csv`, `*.xlsx`, and chart images are all gitignored — they're per-machine outputs, not checked into version control.

## Project structure

- `app/` — notebooks that drive the tool (data pulls, wiring up the slideshow)
- `slideshow/` — reusable plotting (`plotting.py`) and slideshow widget logic (`runner.py`)
