"""
S&P Global PMI release dates parser.

Downloads and caches the S&P Global UK PMI release dates PDF and extracts
upcoming UK PMI release dates from the annual calendar (page 3).

Source PDF: https://www.pmi.spglobal.com/Public/Home/PDF/UK_Rel_Dates
Local fallback: data/pdfs/UK_Rel_Dates.pdf
Cache: data/pdfs/UK_Rel_Dates.pdf (re-downloaded every 14 days)
"""

from __future__ import annotations

import io
import logging
import re
from datetime import date, timedelta
from pathlib import Path

import requests

from ..db import DATA_DIR

log = logging.getLogger(__name__)

PDF_URL = "https://www.pmi.spglobal.com/Public/Home/PDF/UK_Rel_Dates"
PDF_CACHE = DATA_DIR / "pdfs" / "UK_Rel_Dates.pdf"
CACHE_DAYS = 14

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; uk-economy-tracker/1.0)",
    "Accept": "application/pdf,*/*",
}

_MONTHS = {
    "Jan": 1, "Feb": 2, "Mar": 3, "Apr": 4,
    "May": 5, "Jun": 6, "Jul": 7, "Aug": 8,
    "Sep": 9, "Oct": 10, "Nov": 11, "Dec": 12,
}

# Lines to search for in the annual calendar, keyed by a substring match
_UK_LINES: dict[str, str] = {
    r"UK PMI\\GB\\COM\\OB\\F":         "Flash UK PMI",
    r"UK PMI\\GB\\MAN\\HE":            "UK Manufacturing PMI",
    r"UK PMI\\GB\\SER\\HE":            "UK Services PMI",
    r"UK Construction PMI":             "UK Construction PMI",
    r"UK Report on Jobs":               "UK Report on Jobs",
    r"UK Consumer Sentiment Index":     "UK Consumer Sentiment Index",
    r"UK House Price Index":            "Halifax House Price Index",
    r"UK Regional Growth Tracker":      "UK Regional Growth Tracker",
    r"UK Bellwether Report":            "UK Bellwether Report (IPA)",
}


def _is_stale(path: Path) -> bool:
    if not path.exists():
        return True
    age = (date.today() - date.fromtimestamp(path.stat().st_mtime)).days
    return age > CACHE_DAYS


def _get_pdf() -> bytes | None:
    """Return PDF bytes: download fresh copy if stale, else use cache."""
    if not _is_stale(PDF_CACHE):
        try:
            return PDF_CACHE.read_bytes()
        except OSError:
            pass

    # Try downloading
    try:
        resp = requests.get(PDF_URL, headers=_HEADERS, timeout=20)
        if resp.ok and b"%PDF" in resp.content[:10]:
            PDF_CACHE.parent.mkdir(parents=True, exist_ok=True)
            PDF_CACHE.write_bytes(resp.content)
            log.info("PMI PDF downloaded and cached")
            return resp.content
        else:
            log.warning(f"PMI PDF download returned status {resp.status_code} or non-PDF content")
    except requests.RequestException as e:
        log.warning(f"PMI PDF download failed: {e}")

    # Fall back to local cache even if stale
    if PDF_CACHE.exists():
        log.info("PMI PDF: using stale local cache")
        return PDF_CACHE.read_bytes()

    return None


def _parse_dates_from_text(text: str) -> list[tuple[str, str]]:
    """
    Parse UK PMI release dates from the annual calendar page text.
    Returns list of (iso_date, label) for dates from today onwards.
    """
    today = date.today()
    results: list[tuple[str, str]] = []

    for pattern, label in _UK_LINES.items():
        for line in text.split("\n"):
            if re.search(pattern, line):
                # Extract all "D Mon" or "DD Mon" patterns in the line
                date_matches = re.findall(
                    r"\b(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b",
                    line,
                )
                for day_str, mon_str in date_matches:
                    month = _MONTHS[mon_str]
                    day = int(day_str)
                    # Try current year and next year; keep first future date
                    for yr in [today.year, today.year + 1]:
                        try:
                            d = date(yr, month, day)
                        except ValueError:
                            continue
                        if d >= today:
                            results.append((d.isoformat(), label))
                            break
                break  # only first matching line per pattern

    # Deduplicate and sort
    seen: set[tuple[str, str]] = set()
    out = []
    for item in sorted(results):
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def fetch_pmi_dates() -> list[tuple[str, str]]:
    """
    Return list of (iso_date, label) for upcoming UK PMI releases.
    Returns [] if PDF is unavailable or unparseable.
    """
    try:
        import pdfplumber
    except ImportError:
        log.warning("pdfplumber not installed — PMI dates unavailable")
        return []

    pdf_bytes = _get_pdf()
    if pdf_bytes is None:
        log.warning("PMI PDF not available")
        return []

    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            if len(pdf.pages) < 3:
                log.warning("PMI PDF has fewer than 3 pages — unexpected format")
                return []
            text = pdf.pages[2].extract_text() or ""
        return _parse_dates_from_text(text)
    except Exception as e:
        log.warning(f"PMI PDF parse error: {e}")
        return []
