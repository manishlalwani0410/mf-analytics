"""Store NAV records in DuckDB, keyed by (scheme_code, nav_date)."""

from __future__ import annotations

import csv
import tempfile
from collections.abc import Iterable
from pathlib import Path

import duckdb

from .amfi import NavRecord

SCHEMA = """
CREATE TABLE IF NOT EXISTS scheme (
    scheme_code        INTEGER PRIMARY KEY,
    scheme_name        VARCHAR NOT NULL,
    amc                VARCHAR,
    scheme_type        VARCHAR,
    category           VARCHAR,
    sub_category       VARCHAR,
    plan               VARCHAR,
    option             VARCHAR,
    isin_growth        VARCHAR,
    isin_reinvestment  VARCHAR,
    updated_on         DATE NOT NULL
);
CREATE TABLE IF NOT EXISTS nav_daily (
    scheme_code  INTEGER NOT NULL,
    nav_date     DATE NOT NULL,
    nav          DECIMAL(18, 4) NOT NULL,
    PRIMARY KEY (scheme_code, nav_date)
);
"""


def connect(path: str | Path) -> duckdb.DuckDBPyConnection:
    path = Path(path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    con.execute(SCHEMA)
    return con


_SCHEME_COLS = {
    "scheme_code": "INTEGER",
    "scheme_name": "VARCHAR",
    "amc": "VARCHAR",
    "scheme_type": "VARCHAR",
    "category": "VARCHAR",
    "sub_category": "VARCHAR",
    "plan": "VARCHAR",
    "option": "VARCHAR",
    "isin_growth": "VARCHAR",
    "isin_reinvestment": "VARCHAR",
    "updated_on": "DATE",
}
_NAV_COLS = {"scheme_code": "INTEGER", "nav_date": "DATE", "nav": "DECIMAL(18, 4)"}


def _stage(con: duckdb.DuckDBPyConnection, name: str, columns: dict[str, str], rows: list[tuple], tmp: Path) -> None:
    """Bulk-load rows into a temp table through a CSV file (much faster than row-by-row inserts)."""
    path = tmp / f"{name}.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    cols = ", ".join(f"'{c}': '{t}'" for c, t in columns.items())
    con.execute(
        f"CREATE OR REPLACE TEMP TABLE {name} AS SELECT * FROM read_csv(?, header = false, "  # noqa: S608 - fixed names
        f"columns = {{{cols}}}, nullstr = '', quote = '\"')",
        [str(path)],
    )


def load(con: duckdb.DuckDBPyConnection, records: Iterable[NavRecord]) -> dict[str, int]:
    """Upsert schemes and NAVs. Re-loading the same file is a no-op; rows without a NAV are skipped."""
    records = list(records)
    schemes = {}
    for r in records:
        # Keep the scheme's details from its most recent row.
        cur = schemes.get(r.scheme_code)
        if cur is None or r.nav_date >= cur.nav_date:
            schemes[r.scheme_code] = r
    navs = {(r.scheme_code, r.nav_date): r.nav for r in records if r.nav is not None}

    with tempfile.TemporaryDirectory() as tmp:
        _stage(
            con,
            "stg_scheme",
            _SCHEME_COLS,
            [
                (
                    r.scheme_code,
                    r.scheme_name,
                    r.amc,
                    r.scheme_type,
                    r.category,
                    r.sub_category,
                    r.plan,
                    r.option,
                    r.isin_growth,
                    r.isin_reinvestment,
                    r.nav_date.isoformat(),
                )
                for r in schemes.values()
            ],
            Path(tmp),
        )
        _stage(con, "stg_nav", _NAV_COLS, [(c, d.isoformat(), str(n)) for (c, d), n in navs.items()], Path(tmp))

    con.execute("BEGIN")
    try:
        con.execute(
            """
            INSERT INTO scheme SELECT * FROM stg_scheme
            ON CONFLICT (scheme_code) DO UPDATE SET
                scheme_name = excluded.scheme_name, amc = excluded.amc, scheme_type = excluded.scheme_type,
                category = excluded.category, sub_category = excluded.sub_category, plan = excluded.plan,
                option = excluded.option, isin_growth = excluded.isin_growth,
                isin_reinvestment = excluded.isin_reinvestment, updated_on = excluded.updated_on
            WHERE excluded.updated_on >= scheme.updated_on
            """
        )
        before = con.execute("SELECT count(*) FROM nav_daily").fetchone()[0]
        con.execute(
            "INSERT INTO nav_daily SELECT * FROM stg_nav "
            "ON CONFLICT (scheme_code, nav_date) DO UPDATE SET nav = excluded.nav"
        )
        after = con.execute("SELECT count(*) FROM nav_daily").fetchone()[0]
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    finally:
        con.execute("DROP TABLE IF EXISTS stg_scheme; DROP TABLE IF EXISTS stg_nav")
    return {"rows_read": len(records), "schemes": len(schemes), "navs": len(navs), "new_navs": after - before}


def latest_navs(con: duckdb.DuckDBPyConnection, query: str, limit: int = 20) -> list[tuple]:
    """Latest NAV per scheme whose code equals ``query`` or whose name contains every word of it.

    Returns ``(scheme_code, scheme_name, plan, option, amc, nav_date, nav)`` rows, most recent first, then by
    name, plan and option. Plan and option tell apart schemes that share a name (Direct/Regular, Growth/IDCW).
    """
    query = query.strip()
    if query.isdigit():
        where, params = "s.scheme_code = ?", [int(query)]
    else:
        words = query.split()
        if not words:
            return []
        where = " AND ".join("s.scheme_name ILIKE ?" for _ in words)
        params = [f"%{w}%" for w in words]
    return con.execute(
        f"""
        SELECT s.scheme_code, s.scheme_name, s.plan, s.option, s.amc, n.nav_date, n.nav
        FROM scheme s
        JOIN nav_daily n USING (scheme_code)
        WHERE {where}
        QUALIFY row_number() OVER (PARTITION BY s.scheme_code ORDER BY n.nav_date DESC) = 1
        ORDER BY n.nav_date DESC, s.scheme_name, s.plan, s.option, s.scheme_code
        LIMIT ?
        """,  # noqa: S608 - only placeholders are interpolated
        [*params, limit],
    ).fetchall()
