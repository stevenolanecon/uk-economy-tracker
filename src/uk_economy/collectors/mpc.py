"""
Scraper for Bank of England MPC meeting dates.

Source: https://www.bankofengland.co.uk/monetary-policy/upcoming-mpc-dates
Returns a list of (iso_date, label) tuples for future meetings.
"""

from __future__ import annotations

import logging
import re
from datetime import date

import requests
from dateutil import parser as dateutil_parser

log = logging.getLogger(__name__)

_URL = "https://www.bankofengland.co.uk/monetary-policy/upcoming-mpc-dates"
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; uk-economy-tracker/1.0)"}

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
}


def _parse_table(table_html: str, year: int) -> list[tuple[str, str]]:
    """Extract (iso_date, label) from one year's MPC table HTML."""
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table_html, re.DOTALL)
    results = []
    for row in rows:
        cells = re.findall(r"<td[^>]*>(.*?)</td>", row, re.DOTALL)
        if not cells:
            continue
        # First cell is the date, e.g. "Thursday&nbsp;30 April" or "Thursday 5 February"
        date_text = re.sub(r"<[^>]+>", " ", cells[0])
        date_text = date_text.replace("&nbsp;", " ").strip()
        # Extract day and month
        m = re.search(r"(\d{1,2})\s+([A-Za-z]+)", date_text)
        if not m:
            continue
        day = int(m.group(1))
        month = _MONTHS.get(m.group(2).lower())
        if not month:
            continue
        iso = date(year, month, day).isoformat()
        # Build label from remaining cells (e.g. "March MPC Summary and minutes")
        label_parts = [re.sub(r"<[^>]+>", " ", c).replace("&nbsp;", " ").strip() for c in cells[1:]]
        label = " ".join(p for p in label_parts if p) or "MPC meeting"
        results.append((iso, label))
    return results


def fetch_mpc_dates() -> list[tuple[str, str]]:
    """
    Return a list of (iso_date, label) for all future MPC meetings found on the
    BoE page. Meetings in the past (before today) are excluded.
    """
    try:
        resp = requests.get(_URL, headers=_HEADERS, timeout=15)
        resp.raise_for_status()
    except requests.RequestException as e:
        log.warning(f"MPC dates request failed: {e}")
        return []

    html = resp.text

    # Find each year block — page has "2026 confirmed dates" and "2027 provisional dates"
    year_table_matches = list(re.finditer(
        r"(20\d\d)\s+(?:confirmed|provisional)[^<]*.*?(<table.*?</table>)",
        html, re.DOTALL | re.IGNORECASE
    ))

    results: list[tuple[str, str]] = []
    for match in year_table_matches:
        year = int(match.group(1))
        table_html = match.group(2)
        results.extend(_parse_table(table_html, year))

    today = date.today().isoformat()
    future = [(d, label) for d, label in results if d >= today]
    return sorted(future, key=lambda x: x[0])
