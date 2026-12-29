# mf-analytics

Analytics for Indian mutual funds, built only on **public data** from [AMFI](https://www.amfiindia.com).
The goal is a small, tested pipeline from raw NAV files to fund metrics and a dashboard:

```
AMFI NAV file ──► parse & validate ──► DuckDB (scheme, nav_daily) ──► dbt models ──► metrics ──► Streamlit
     done              done                     done                    planned       planned      planned
```

## Status

| Milestone | Status |
|---|---|
| AMFI daily NAV ingestion into DuckDB, idempotent, with tests | ✅ |
| Historical NAV backfill | Planned |
| dbt bronze / silver / gold models with data-quality tests | Planned |
| Metrics: rolling returns, alpha, beta, Sharpe, Sortino, up/down capture, drawdowns, peer ranks | Planned |
| Streamlit dashboard (hosted) | Planned |
| Daily refresh via GitHub Actions | Planned |

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

mf-analytics ingest                  # download today's NAVs into data/mf.duckdb
mf-analytics ingest --file NAVAll.txt  # or parse a saved copy
mf-analytics latest "parag parikh flexi"  # latest NAV by name words (all must match)
mf-analytics latest 122639           # or by scheme code
pytest -q
```

Then query it:

```sql
-- duckdb data/mf.duckdb
SELECT s.amc, s.sub_category, count(*) AS schemes
FROM scheme s JOIN nav_daily n USING (scheme_code)
WHERE n.nav_date = (SELECT max(nav_date) FROM nav_daily)
GROUP BY ALL ORDER BY schemes DESC LIMIT 10;
```

## How the AMFI file is parsed

[`NAVAll.txt`](https://www.amfiindia.com/spages/NAVAll.txt) is not a flat CSV. It is a header line, then
groups of a *section* line (`Open Ended Schemes(Equity Scheme - Large Cap Fund)`), an *AMC* line
(`HDFC Mutual Fund`) and `;`-separated scheme rows. The parser (`src/mf_analytics/amfi.py`):

- matches columns **by header name**, so a reordered or extended header still parses;
- carries the scheme type, category, sub-category and AMC down onto every row;
- keeps NAVs as `Decimal`, treats `N.A.`, `-`, zero and negative values as missing, and skips rows
  with an unparsable date;
- accepts a UTF-8 BOM and Windows line endings.

Loading is an upsert on `(scheme_code, nav_date)`, so re-running on the same day adds nothing. Scheme
details are only overwritten by a row at least as recent, so an old file can't undo a rename.

## Data

AMFI publishes NAVs for public use. This project is not affiliated with AMFI or any fund house, and
nothing here is investment advice.

## License

MIT
