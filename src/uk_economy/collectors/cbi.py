"""
CBI Industrial Trends Survey — media centre scraper.

Checks the CBI media centre for the latest ITS article and returns
its publication date. Used for schedule display and release detection.

Source: https://www.cbi.org.uk/media-centre/
"""

from __future__ import annotations

import logging
import re
from datetime import date, timedelta

import requests

log = logging.getLogger(__name__)

_MEDIA_URL  = "https://www.cbi.org.uk/media-centre/"
_CBI_ITS_URL = "https://www.cbi.org.uk/media-centre/"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}


def fetch_latest_its() -> dict | None:
    """
    Scrape the CBI media centre for the latest ITS article.

    Returns dict with keys:
        url          — full URL of the article
        date         — ISO date string (YYYY-MM-DD) of publication
        title        — article title

    Returns None if the page is unreachable or no ITS article is found.
    """
    try:
        resp = requests.get(_MEDIA_URL, headers=_HEADERS, timeout=15)
        resp.raise_for_status()
    except requests.RequestException as e:
        log.warning(f"CBI media centre request failed: {e}")
        return None

    # Find the latest ITS article link
    m = re.search(
        r'href="(/media-centre/articles/[^"]*industrial-trends[^"]*)"',
        resp.text, re.IGNORECASE
    )
    if not m:
        log.debug("CBI media centre: no ITS article link found")
        return None

    article_path = m.group(1)
    article_url  = f"https://www.cbi.org.uk{article_path}"

    # Fetch the article page to get its publication date from GTM dataLayer
    try:
        art = requests.get(article_url, headers=_HEADERS, timeout=15)
        art.raise_for_status()
    except requests.RequestException as e:
        log.warning(f"CBI ITS article request failed: {e}")
        return None

    date_m = re.search(r'"page_publication_date"\s*:\s*"(\d{4}-\d{2}-\d{2})"', art.text)
    title_m = re.search(r'<meta name="description" content="([^"]+)"', art.text)

    pub_date = date_m.group(1)  if date_m  else None
    title    = title_m.group(1) if title_m else "CBI Industrial Trends Survey"
    # Strip HTML entities from title
    title = re.sub(r"&#x[0-9A-Fa-f]+;|&[a-z]+;", " ", title).strip()
    title = re.sub(r"\s+", " ", title)

    if not pub_date:
        log.warning("CBI ITS article: could not find publication date")
        return None

    log.info(f"CBI ITS: latest article dated {pub_date}")
    return {"url": article_url, "date": pub_date, "title": title}


def estimate_next_release(last_date: str) -> str:
    """
    Estimate the next ITS release date as approximately 4 weeks
    after the last known release.
    """
    d = date.fromisoformat(last_date)
    return (d + timedelta(weeks=4)).isoformat()
