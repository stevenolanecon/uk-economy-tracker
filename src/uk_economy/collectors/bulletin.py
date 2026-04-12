"""
ONS bulletin scraper — fallback when the timeseries API lags a published release.

ONS bulletins contain a "Main points" section in plain prose. Each sentence
describes a headline statistic and its reference period. We find the relevant
sentence, extract the value, and parse the period into a date.

Supports two period formats used by ONS:
  Monthly rolling: "November 2025 to January 2026"  → 2026-01-01 (end month)
  Quarterly:       "Quarter 4 (Oct to Dec) 2025"    → 2025-10-01 (start month)
"""

import logging
import re

import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4,
    "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4,
    "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

_QUARTER_START = {"1": 1, "2": 4, "3": 7, "4": 10}


def _parse_period(text: str) -> str | None:
    """
    Extract a YYYY-MM-DD reference date from a period description.

    "November 2025 to January 2026"  → 2026-01-01
    "Quarter 4 (Oct to Dec) 2025"    → 2025-10-01
    "Q3 2025"                        → 2025-07-01
    "January 2026"                   → 2026-01-01
    """
    t = text.strip().lower()

    # Rolling: "month YYYY to month YYYY"
    m = re.search(r"(\w+)\s+(\d{4})\s+to\s+(\w+)\s+(\d{4})", t)
    if m:
        end_mon = _MONTHS.get(m.group(3))
        end_yr  = int(m.group(4))
        if end_mon:
            return f"{end_yr}-{end_mon:02d}-01"

    # Quarter long: "quarter 4 (oct to dec) 2025" or "quarter 4 2025"
    m = re.search(r"quarter\s+(\d)\D+(\d{4})", t)
    if m:
        start = _QUARTER_START.get(m.group(1))
        yr    = int(m.group(2))
        if start:
            return f"{yr}-{start:02d}-01"

    # Quarter short: "q4 2025"
    m = re.search(r"\bq(\d)\b\s+(\d{4})", t)
    if m:
        start = _QUARTER_START.get(m.group(1))
        yr    = int(m.group(2))
        if start:
            return f"{yr}-{start:02d}-01"

    # Single month: "january 2026"
    m = re.search(r"\b(\w+)\s+(\d{4})\b", t)
    if m:
        mon = _MONTHS.get(m.group(1))
        yr  = int(m.group(2))
        if mon:
            return f"{yr}-{mon:02d}-01"

    return None


def fetch(
    bulletin_url: str,
    search_phrase: str,
    value_pattern: str = r"(\d+\.?\d*)%",
) -> tuple[str, float] | None:
    """
    Scrape a headline figure from an ONS bulletin.

    bulletin_url:   URL of the /latest bulletin page
    search_phrase:  phrase identifying the statistic (case-insensitive),
                    e.g. "unemployment rate"
    value_pattern:  regex to extract the numeric value — group 1 is the number

    Returns (date_str, value) or None if extraction fails.
    """
    try:
        r = requests.get(bulletin_url, headers=HEADERS, timeout=20)
        r.raise_for_status()
    except Exception as e:
        log.warning(f"Bulletin fetch failed: {e}")
        return None

    soup = BeautifulSoup(r.text, "lxml")
    phrase = search_phrase.lower()

    # Collect sentences from "Main points" section first, then fall back to full page
    candidates: list[str] = []

    for heading in soup.find_all(["h2", "h3"]):
        if "main points" in heading.get_text(strip=True).lower():
            sibling = heading.find_next_sibling()
            if sibling:
                candidates += [
                    el.get_text(" ", strip=True)
                    for el in sibling.find_all(["p", "li"])
                ]
            break

    # Full-page fallback
    candidates += [
        el.get_text(" ", strip=True)
        for el in soup.find_all(["p", "li"])
    ]

    # Period patterns (ordered from most to least specific)
    period_patterns = [
        r"\w+\s+\d{4}\s+to\s+\w+\s+\d{4}",           # "Nov 2025 to Jan 2026"
        r"quarter\s+\d[\w\s()]+\d{4}",                  # "Quarter 4 (Oct to Dec) 2025"
        r"\bq\d\b\s+\d{4}",                             # "Q4 2025"
        r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
        r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|"
        r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{4}\b",  # "January 2026"
    ]

    for text in candidates:
        if phrase not in text.lower():
            continue

        val_m = re.search(value_pattern, text, re.IGNORECASE)
        if not val_m:
            continue
        value = float(val_m.group(1))

        for pat in period_patterns:
            per_m = re.search(pat, text, re.IGNORECASE)
            if per_m:
                date_str = _parse_period(per_m.group(0))
                if date_str:
                    log.info(
                        f"Bulletin '{search_phrase}': {value} for {date_str} "
                        f"(from {bulletin_url})"
                    )
                    return date_str, value

    log.warning(f"Bulletin: could not extract '{search_phrase}' from {bulletin_url}")
    return None
