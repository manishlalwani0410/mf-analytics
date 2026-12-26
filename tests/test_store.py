from datetime import date
from decimal import Decimal
from pathlib import Path

from mf_analytics import amfi, cli, store

SAMPLE = Path(__file__).parent / "data" / "nav_sample.txt"


def load_sample(con):
    return store.load(con, amfi.parse_nav_all(SAMPLE.read_text(encoding="utf-8")))


def test_load_counts_and_skips_missing_nav():
    con = store.connect(":memory:")
    stats = load_sample(con)
    assert stats == {"rows_read": 6, "schemes": 6, "navs": 5, "new_navs": 5}
    assert con.execute("SELECT count(*) FROM scheme").fetchone()[0] == 6
    assert con.execute("SELECT nav FROM nav_daily WHERE scheme_code = 119018").fetchone()[0] == Decimal("1234.5600")


def test_reloading_is_idempotent():
    con = store.connect(":memory:")
    load_sample(con)
    assert load_sample(con)["new_navs"] == 0
    assert con.execute("SELECT count(*) FROM nav_daily").fetchone()[0] == 5


def test_scheme_details_keep_latest_and_history_accumulates():
    con = store.connect(":memory:")
    load_sample(con)
    newer = (
        "Scheme Code;Scheme Name;Net Asset Value;Date\n"
        "Open Ended Schemes(Equity Scheme - Large Cap Fund)\nHDFC Mutual Fund\n"
        "119018;HDFC Large Cap Fund (renamed);1240.00;26-Dec-2026\n"
    )
    stats = store.load(con, amfi.parse_nav_all(newer))
    assert stats["new_navs"] == 1
    assert (
        con.execute("SELECT scheme_name FROM scheme WHERE scheme_code = 119018").fetchone()[0]
        == "HDFC Large Cap Fund (renamed)"
    )
    rows = con.execute("SELECT nav_date FROM nav_daily WHERE scheme_code = 119018 ORDER BY 1").fetchall()
    assert [r[0] for r in rows] == [date(2026, 12, 24), date(2026, 12, 26)]

    # An older file must not overwrite newer scheme details.
    load_sample(con)
    assert (
        con.execute("SELECT scheme_name FROM scheme WHERE scheme_code = 119018").fetchone()[0]
        == "HDFC Large Cap Fund (renamed)"
    )


def test_cli_ingest_from_file(tmp_path, capsys):
    db = tmp_path / "out" / "mf.duckdb"
    assert cli.main(["ingest", "--file", str(SAMPLE), "--db", str(db)]) == 0
    assert "6 schemes, 5 NAVs (5 new)" in capsys.readouterr().out
    con = store.connect(db)
    assert con.execute("SELECT count(*) FROM nav_daily").fetchone()[0] == 5
    con.close()
