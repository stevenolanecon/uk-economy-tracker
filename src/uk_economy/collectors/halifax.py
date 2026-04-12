"""
Halifax House Price Index scraper.

Source: https://www.halifax.co.uk/media-centre/house-price-index.html
Extracts: average house price (£), monthly change (%), annual change (%)

This is a latest-figure-only source — history builds from first run forward.
The page is updated monthly, typically in the first week of the month.
"""

from __future__ import annotations

import logging
import re

import requests
from bs4 import BeautifulSoup
from dateutil import parser as dateutil_parser

log = logging.getLogger(__name__)

_URL = "https://www.halifax.co.uk/media-centre/house-price-index.html"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

# Map series_id → (label in page, regex pattern)
_PATTERNS: dict[str, tuple[str, str]] = {
    "price":  ("Average house price",  r"Average house price\s*£([\d,]+)"),
    "mom":    ("Monthly change",        r"Monthly change\s*([+-]?\d+\.?\d*)%"),
    "annual": ("Annual change",         r"Annual change\s*([+-]?\d+\.?\d*)%"),
}

# Module-level cache so page is fetched once per process
_cache: tuple[str, str] | None = None  # (iso_date, page_text)


def _fetch_page() -> tuple[str, str]:
    """Returns (iso_date, page_text). Cached per process."""
    global _cache
    if _cache is not None:
        return _cache

    resp = requests.get(_URL, headers=_HEADERS, timeout=15)
    resp.raise_for_status()

    soup = BeautifulSoup(resp.content, "lxml")
    text = soup.get_text(" ", strip=True)

    # Extract reference month: "House Price Index – February 2026"
    m = re.search(r"House Price Index\s*[–-]\s*(\w+ 20\d\d)", text)
    if not m:
        raise RuntimeError("Could not find reference month on Halifax HPI page")

    try:
        dt = dateutil_parser.parse(m.group(1))
        iso_date = dt.strftime("%Y-%m-01")
    except Exception as e:
        raise RuntimeError(f"Could not parse date '{m.group(1)}': {e}")

    _cache = (iso_date, text)
    return _cache


def fetch(series_id: str) -> list[tuple[str, float]]:
    """
    Return [(iso_date, value)] for the latest Halifax HPI figure.
    series_id must be one of: 'price', 'mom', 'annual'
    """
    if series_id not in _PATTERNS:
        raise ValueError(f"Unknown Halifax series_id '{series_id}'. "
                         f"Valid: {list(_PATTERNS)}")

    iso_date, text = _fetch_page()
    _, pattern = _PATTERNS[series_id]

    m = re.search(pattern, text)
    if not m:
        log.warning(f"Halifax: could not find '{series_id}' on page")
        return []

    raw = m.group(1).replace(",", "")
    try:
        value = float(raw)
    except ValueError:
        log.warning(f"Halifax: could not parse value '{raw}' for '{series_id}'")
        return []

    log.info(f"Halifax {series_id}: {value} for {iso_date}")
    return [(iso_date, value)]
