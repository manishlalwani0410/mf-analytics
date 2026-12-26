"""Command line: ``mf-analytics ingest`` downloads today's AMFI NAVs into DuckDB."""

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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mf-analytics", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    ingest = sub.add_parser("ingest", help="load the latest AMFI NAV file into DuckDB")
    ingest.add_argument("--db", default="data/mf.duckdb", help="DuckDB file (default: data/mf.duckdb)")
    ingest.add_argument("--file", help="parse a saved NAVAll.txt instead of downloading")
    ingest.set_defaults(func=_ingest)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
