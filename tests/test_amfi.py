from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from mf_analytics import amfi

SAMPLE = (Path(__file__).parent / "data" / "nav_sample.txt").read_text(encoding="utf-8")


def records():
    return list(amfi.parse_nav_all(SAMPLE))


def test_parses_rows_and_skips_bad_dates():
    rows = records()
    assert [r.scheme_code for r in rows] == [135762, 135763, 119018, 119019, 120166, 101080]


def test_row_fields():
    r = records()[0]
    assert r.scheme_name == "Axis Children's Fund"
    assert r.nav == Decimal("31.4089")
    assert r.nav_date == date(2026, 12, 24)
    assert (r.plan, r.option) == ("Direct Plan", "Growth Option")
    assert r.isin_growth == "INF846K01WO1"
    assert r.isin_reinvestment is None  # "-" means not applicable


def test_section_and_amc_context():
    by_code = {r.scheme_code: r for r in records()}
    axis = by_code[135762]
    assert (axis.scheme_type, axis.category, axis.sub_category, axis.amc) == (
        "Open Ended",
        "Children’s Fund",
        "Childrens' Fund",
        "Axis Mutual Fund",
    )
    assert by_code[119018].amc == "HDFC Mutual Fund"
    # The AMC changes within a section.
    assert (by_code[120166].amc, by_code[120166].sub_category) == ("Kotak Mahindra Mutual Fund", "Large Cap Fund")
    # A section without " - " has no sub-category.
    uti = by_code[101080]
    assert (uti.scheme_type, uti.category, uti.sub_category, uti.amc) == (
        "Close Ended",
        "Income",
        None,
        "UTI Mutual Fund",
    )


def test_missing_nav_is_none():
    by_code = {r.scheme_code: r for r in records()}
    assert by_code[119019].nav is None


@pytest.mark.parametrize("value", ["0", "-1.5", "abc", "", "NaN", "Infinity"])
def test_invalid_navs_are_none(value):
    assert amfi._parse_nav(value) is None


def test_amc_carries_over_into_a_new_section():
    # Real layout: AMFI omits the AMC line when the same AMC continues into the next section.
    text = (
        "Scheme Code;Scheme Name;Net Asset Value;Date\n"
        "Open Ended Schemes(Debt Scheme - Low Duration Fund)\n"
        "Franklin Templeton Mutual Fund\n"
        "147999;Franklin India Low Duration Fund;10.5;11-Sep-2023\n"
        "Open Ended Schemes(Debt Scheme - Medium Duration Fund)\n"
        "118554;Franklin India Income Opportunities Fund;26.5759;12-Dec-2021\n"
    )
    low, medium = amfi.parse_nav_all(text)
    assert (medium.amc, medium.sub_category) == ("Franklin Templeton Mutual Fund", "Medium Duration Fund")
    assert low.sub_category == "Low Duration Fund"


def test_columns_are_matched_by_header_name():
    text = (
        "Date;Scheme Name;Net Asset Value;Scheme Code\n"
        "Open Ended Schemes(Debt Scheme - Liquid Fund)\n"
        "Some Mutual Fund\n"
        "24-Dec-2026;Some Liquid Fund;1000.5;999\n"
    )
    (r,) = amfi.parse_nav_all(text)
    assert (r.scheme_code, r.scheme_name, r.nav, r.plan) == (999, "Some Liquid Fund", Decimal("1000.5"), None)


def test_rejects_unexpected_header():
    with pytest.raises(amfi.AmfiFormatError):
        list(amfi.parse_nav_all("not;an;amfi;file\n1;2;3;4\n"))


def test_accepts_bom_and_crlf():
    (first, *_) = amfi.parse_nav_all("\ufeff" + SAMPLE.replace("\n", "\r\n"))
    assert first.scheme_code == 135762


def test_fetch_rejects_non_https():
    with pytest.raises(ValueError, match="https"):
        amfi.fetch_nav_all("file:///etc/passwd")
