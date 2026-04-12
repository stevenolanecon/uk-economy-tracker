"""ONS website data collector.

Endpoint: GET https://www.ons.gov.uk/{url_path}/data
Returns JSON with keys: months, quarters, years — each a list of {date, value} objects.

The old api.ons.gov.uk endpoint was decommissioned 25 Nov 2024.
url_path for each series is stored in the registry and verified against the live site.

ONS date formats:
  Monthly:   "2024 JAN"
  Quarterly: "2024 Q1"
  Annual:    "2024"
"""

import logging

import requests

log = logging.getLogger(__name__)

BASE = "https://www.ons.gov.uk"
TIMEOUT = 30

_MONTH_MAP = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4,
    "MAY": 5, "JUN": 6, "JUL": 7, "AUG": 8,
    "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}


def _parse_monthly(date_str: str) -> str | None:
    """'2024 JAN' → '2024-01-01'"""
    try:
        year, mon = date_str.strip().split()
        return f"{year}-{_MONTH_MAP[mon]:02d}-01"
    except Exception:
        return None


def _parse_quarterly(date_str: str) -> str | None:
    """'2024 Q1' → '2024-01-01'  (first month of quarter)"""
    try:
        year, q = date_str.strip().split()
        month = {"Q1": 1, "Q2": 4, "Q3": 7, "Q4": 10}[q]
        return f"{year}-{month:02d}-01"
    except Exception:
        return None


def _parse_annual(date_str: str) -> str | None:
    """'2024' → '2024-01-01'"""
    try:
        return f"{date_str.strip()}-01-01"
    except Exception:
        return None


def fetch(url_path: str, frequency: str) -> list[tuple[str, float]]:
    """
    Fetch all available observations for a timeseries from the ONS website.

    url_path: the path segment after www.ons.gov.uk (e.g.
              "economy/inflationandpriceindices/timeseries/d7g7/mm23")
    frequency: "M", "Q", or "A"

    Returns list of (date_str, value) tuples where date_str is YYYY-MM-DD.
    """
    url = f"{BASE}/{url_path}/data"
    log.debug(f"GET {url}")

    r = requests.get(url, timeout=TIMEOUT)
    if r.status_code == 404:
        raise ValueError(f"ONS series not found: {url}")
    r.raise_for_status()

    data = r.json()

    period_key = {"M": "months", "Q": "quarters", "A": "years"}.get(frequency, "months")
    parser = {
        "months": _parse_monthly,
        "quarters": _parse_quarterly,
        "years": _parse_annual,
    }[period_key]

    results: list[tuple[str, float]] = []
    for item in data.get(period_key, []):
        raw_date = item.get("date", "")
        raw_value = item.get("value", "")

        if raw_value in ("", None, ".."):
            continue

        parsed_date = parser(raw_date)
        if parsed_date is None:
            log.warning(f"Could not parse ONS date: {raw_date!r}")
            continue

        try:
            value = float(raw_value)
        except (ValueError, TypeError):
            log.warning(f"Could not parse ONS value: {raw_value!r} for {parsed_date}")
            continue

        results.append((parsed_date, value))

    return sorted(results, key=lambda x: x[0])
