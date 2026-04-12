"""
Scraper for Bank of England speeches.

Primary source: https://www.bankofengland.co.uk/rss/speeches (RSS feed)
Speech text:    individual speech pages (abstract-length but sufficient for AI summarisation)

The listing page is JavaScript-rendered so we use the RSS feed instead.
Upcoming speech announcements are not reliably available without JS rendering,
so fetch_upcoming_speech_dates() returns [] unless the BoE publishes them in RSS.
"""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from datetime import date

import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

_BASE     = "https://www.bankofengland.co.uk"
_RSS_URL  = "https://www.bankofengland.co.uk/rss/speeches"
_HEADERS  = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}

# Matches "Title − speech by Speaker Name" or "Title - speech by Speaker Name"
_SPEAKER_RE = re.compile(
    r"[-−–]\s*(?:speech|remarks|address|lecture)\s+by\s+(.+)$",
    re.IGNORECASE,
)


def _parse_rfc2822_date(text: str) -> str:
    """Parse an RFC 2822 date (RSS pubDate) to ISO format. Returns '' on failure."""
    # e.g. "Thu, 26 Mar 2026 16:00:00 Z"
    try:
        from email.utils import parsedate
        t = parsedate(text)
        if t:
            return date(t[0], t[1], t[2]).isoformat()
    except Exception:
        pass
    return ""


def _extract_speaker(title: str) -> tuple[str, str]:
    """
    Split a BoE speech title into (clean_title, speaker).
    E.g. "Stopping for gas − speech by Alan Taylor" → ("Stopping for gas", "Alan Taylor")
    """
    m = _SPEAKER_RE.search(title)
    if m:
        speaker = m.group(1).strip()
        clean   = title[:m.start()].strip().rstrip("–−-:").strip()
        return clean, speaker
    return title, ""


def fetch_recent_speeches(n: int = 6) -> list[dict]:
    """
    Fetch metadata for the n most recent BoE speeches via RSS.

    Returns a list of dicts (sorted newest first):
        {"title": str, "speaker": str, "date": iso_str,
         "url": str, "venue": str}
    Returns [] on failure.
    """
    try:
        resp = requests.get(_RSS_URL, headers=_HEADERS, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        log.error(f"BoE speeches: RSS fetch failed: {e}")
        return []

    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError as e:
        log.error(f"BoE speeches: RSS parse failed: {e}")
        return []

    items = root.findall(".//item")
    speeches: list[dict] = []

    for item in items:
        raw_title = (item.findtext("title") or "").strip()
        url       = (item.findtext("link") or "").strip()
        pub_date  = (item.findtext("pubDate") or "").strip()
        venue     = (item.findtext("description") or "").strip()

        if not raw_title or not url:
            continue

        clean_title, speaker = _extract_speaker(raw_title)
        iso_date = _parse_rfc2822_date(pub_date)

        speeches.append({
            "title":   clean_title or raw_title,
            "speaker": speaker,
            "date":    iso_date,
            "url":     url,
            "venue":   venue,
        })

        if len(speeches) >= n:
            break

    log.info(f"BoE speeches: {len(speeches)} speeches from RSS")
    return speeches


def fetch_speech_text(url: str) -> str | None:
    """
    Fetch the abstract/body text of a single BoE speech page.
    Speech pages return a short abstract (the full text is often PDF-only);
    this is sufficient for AI summarisation alongside venue metadata.
    Returns None on failure or if no usable text is found.
    """
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=20)
        resp.raise_for_status()
    except Exception as e:
        log.error(f"BoE speech page fetch failed ({url}): {e}")
        return None

    soup = BeautifulSoup(resp.text, "html.parser")

    for tag in soup(["script", "style", "nav", "header", "footer", "head"]):
        try:
            tag.decompose()
        except Exception:
            pass

    main = soup.find("main") or soup.find(id=re.compile(r"main|content", re.I))
    if not main:
        return None

    text = main.get_text(separator="\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text if len(text) > 100 else None


def fetch_upcoming_speech_dates() -> list[tuple[str, str]]:
    """
    Attempt to find upcoming BoE speech dates.
    The BoE events/upcoming pages are JavaScript-rendered and yield no usable
    content from a plain HTTP request, so this currently returns [].
    Kept as a hook for future implementation.
    """
    return []
