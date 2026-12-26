"""Download and parse AMFI's daily NAV file for all Indian mutual-fund schemes."""

from __future__ import annotations

import re
import urllib.request
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

NAV_ALL_URL = "https://www.amfiindia.com/spages/NAVAll.txt"
USER_AGENT = "mf-analytics/0.1 (+https://github.com/manishlalwani0410/mf-analytics)"

# "Open Ended Schemes(Equity Scheme - Large Cap Fund)", "Close Ended Schemes(Income)", "Interval Fund Schemes(...)"
_SECTION_RE = re.compile(r"^(?P<type>.+?) Schemes?\s*\((?P<body>.*)\)\s*$")

# Header names AMFI uses, mapped to our field names. Matching is by name so that a reordered or
# extended header (AMFI has changed it before) still parses.
_HEADER_FIELDS = {
    "scheme code": "scheme_code",
    "isin div payout/ isin growth": "isin_growth",
    "isin div payout/isin growth": "isin_growth",
    "isin div reinvestment": "isin_reinvestment",
    "scheme name": "scheme_name",
    "plan": "plan",
    "option": "option",
    "net asset value": "nav",
    "date": "nav_date",
}
_REQUIRED = ("scheme_code", "scheme_name", "nav", "nav_date")


@dataclass(frozen=True)
class NavRecord:
    scheme_code: int
    scheme_name: str
    nav: Decimal | None
    nav_date: date
    amc: str | None
    scheme_type: str | None
    category: str | None
    sub_category: str | None
    plan: str | None = None
    option: str | None = None
    isin_growth: str | None = None
    isin_reinvestment: str | None = None


class AmfiFormatError(ValueError):
    """Raised when the file does not look like an AMFI NAV file."""


def fetch_nav_all(url: str = NAV_ALL_URL, timeout: float = 60.0) -> str:
    """Download the latest NAV file and return it as text."""
    if not url.startswith("https://"):
        raise ValueError(f"only https URLs are allowed: {url!r}")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310 - https checked above
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
        return resp.read().decode("utf-8-sig", errors="replace")


def _clean(value: str) -> str | None:
    value = value.strip()
    return None if value in ("", "-", "N.A.", "NA") else value


def _parse_nav(value: str) -> Decimal | None:
    value = value.strip().replace(",", "")
    if value in ("", "-", "N.A.", "NA"):
        return None
    try:
        nav = Decimal(value)
    except InvalidOperation:
        return None
    return nav if nav.is_finite() and nav > 0 else None


def _parse_date(value: str) -> date:
    return datetime.strptime(value.strip(), "%d-%b-%Y").date()


def _split_section(line: str) -> tuple[str, str, str | None] | None:
    m = _SECTION_RE.match(line)
    if not m:
        return None
    category, _, sub = m.group("body").partition(" - ")
    return m.group("type").strip(), category.strip(), (sub.strip() or None)


def parse_nav_all(text: str | Iterable[str]) -> Iterator[NavRecord]:
    """Parse AMFI's NAVAll.txt.

    The file is a header line, then groups of: a section line (scheme type and category),
    an AMC name line, and ``;``-separated scheme rows. Blank lines separate the groups. When an
    AMC's schemes continue into the next section, AMFI omits the AMC line, so it carries over.
    Rows with an unparsable date are skipped; a missing or invalid NAV becomes ``None``.
    """
    lines = text.splitlines() if isinstance(text, str) else text
    columns: dict[str, int] | None = None
    scheme_type = category = sub_category = amc = None

    for raw in lines:
        line = raw.strip().lstrip("\ufeff")
        if not line:
            continue
        if columns is None:
            names = [c.strip().lower() for c in line.split(";")]
            columns = {_HEADER_FIELDS[n]: i for i, n in enumerate(names) if n in _HEADER_FIELDS}
            missing = [f for f in _REQUIRED if f not in columns]
            if missing:
                raise AmfiFormatError(f"header is missing {missing}: {line[:120]!r}")
            continue
        if ";" not in line:
            section = _split_section(line)
            if section:
                # The AMC is not reset here: when one AMC's schemes continue into a new section,
                # AMFI omits the AMC line, so the current AMC still applies.
                scheme_type, category, sub_category = section
            else:
                amc = line
            continue

        fields = line.split(";")
        if len(fields) <= max(columns.values()):
            continue
        row = {name: fields[i] for name, i in columns.items()}

        try:
            code = int(row["scheme_code"])
            nav_date = _parse_date(row["nav_date"])
        except ValueError:
            continue
        yield NavRecord(
            scheme_code=code,
            scheme_name=row["scheme_name"].strip(),
            nav=_parse_nav(row["nav"]),
            nav_date=nav_date,
            amc=amc,
            scheme_type=scheme_type,
            category=category,
            sub_category=sub_category,
            plan=_clean(row.get("plan", "")),
            option=_clean(row.get("option", "")),
            isin_growth=_clean(row.get("isin_growth", "")),
            isin_reinvestment=_clean(row.get("isin_reinvestment", "")),
        )
