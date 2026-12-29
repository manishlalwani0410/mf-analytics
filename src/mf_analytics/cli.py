"""Command line: ``mf-analytics ingest`` downloads today's AMFI NAVs into DuckDB; ``latest`` looks one up."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import amfi, store


def _ingest(args: argparse.Namespace) -> int:
    text = Path(args.file).read_text(encoding="utf-8-sig") if args.file else amfi.fetch_nav_all()
    con = store.connect(args.db)
    try:
        stats = store.load(con, amfi.parse_nav_all(text))
    finally:
        con.close()
    print(
        f"read {stats['rows_read']} rows: {stats['schemes']} schemes, "
        f"{stats['navs']} NAVs ({stats['new_navs']} new) -> {args.db}"
    )
    return 0


def _latest(args: argparse.Namespace) -> int:
    if not Path(args.db).exists():
        print(f"no database at {args.db}; run `mf-analytics ingest` first", file=sys.stderr)
        return 1
    con = store.connect(args.db)
    try:
        rows = store.latest_navs(con, args.query, args.limit)
    finally:
        con.close()
    if not rows:
        print(f"no scheme matches {args.query!r}", file=sys.stderr)
        return 1
    for code, name, plan, option, amc, nav_date, nav in rows:
        variant = " / ".join(v for v in (plan, option) if v)
        print(f"{code:>7}  {nav_date}  {nav:>12}  {name}{f' [{variant}]' if variant else ''}  ({amc or 'unknown AMC'})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mf-analytics", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("ingest", help="load the latest AMFI NAV file into DuckDB")
    ingest.add_argument("--db", default="data/mf.duckdb", help="DuckDB file (default: data/mf.duckdb)")
    ingest.add_argument("--file", help="parse a saved NAVAll.txt instead of downloading")
    ingest.set_defaults(func=_ingest)
    latest = sub.add_parser("latest", help="show the latest NAV for a scheme code or name")
    latest.add_argument("query", help="a scheme code, or words that must all appear in the scheme name")
    latest.add_argument("--db", default="data/mf.duckdb", help="DuckDB file (default: data/mf.duckdb)")
    latest.add_argument("--limit", type=int, default=20, help="maximum schemes to show (default: 20)")
    latest.set_defaults(func=_latest)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
