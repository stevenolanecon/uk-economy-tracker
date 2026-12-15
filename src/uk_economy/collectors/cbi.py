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


# ── Release detection without cbi.org.uk ────────────────────────────────────────
# Since late 2026 cbi.org.uk sits behind a Cloudflare bot challenge, so
# fetch_latest_its() above returns None for any automated client. Instead:
#   1. expected_release_date(): ITS is published on a weekday between the
#      19th and 23rd, most often a Thursday (2026: Fri 20 Mar, Thu 23 Apr,
#      Thu 21 May, Tue 23 Jun, Tue 22 Sep, Thu 22 Oct, Thu 19 Nov). We use
#      the Thursday falling in the 19th–25th as the estimate.
#   2. its_news(): Google News RSS search for ITS coverage, which shows up on
#      release day (e.g. Forex Factory / Fibre2Fashion on 19 Nov 2026).

_NEWS_URL = (
    "https://news.google.com/rss/search?"
    "q=%22CBI%22+%22industrial+trends%22+when:14d&hl=en-GB&gl=GB&ceid=GB:en"
)
_NEWS_INCLUDE = ("manufactur", "factory", "industrial trends", "order book", "output")
_NEWS_EXCLUDE = ("calendar", "forex today", "retail", "distributive", "services")


def expected_release_date(year: int, month: int) -> date:
    """Estimated ITS release date for a month: the Thursday in the 19th–25th."""
    # December: assumed earlier (before Christmas) — UNVERIFIED, no Dec date seen yet.
    first_day = 14 if month == 12 else 19
    d = date(year, month, first_day)
    return d + timedelta(days=(3 - d.weekday()) % 7)   # weekday 3 = Thursday


def next_expected_release(today: date | None = None) -> date:
    """Next estimated ITS release on or after today."""
    today = today or date.today()
    d = expected_release_date(today.year, today.month)
    if d >= today:
        return d
    y, m = (today.year + 1, 1) if today.month == 12 else (today.year, today.month + 1)
    return expected_release_date(y, m)


def its_news(days: int = 14) -> list[dict] | None:
    """
    Recent news items about the CBI Industrial Trends Survey, newest first:
    [{"date": "YYYY-MM-DD", "title": ..., "url": ..., "source": ...}].
    Returns None if Google News can't be reached (so callers can fall back).
    """
    import html as _html
    from email.utils import parsedate_to_datetime

    try:
        resp = requests.get(_NEWS_URL, timeout=20)
        resp.raise_for_status()
    except requests.RequestException as e:
        log.warning(f"CBI news feed request failed: {e}")
        return None

    cutoff = date.today() - timedelta(days=days)
    items = []
    for block in re.findall(r"<item>(.*?)</item>", resp.text, re.S):
        def tag(name: str) -> str:
            m = re.search(rf"<{name}[^>]*>(.*?)</{name}>", block, re.S)
            return _html.unescape(m.group(1)).strip() if m else ""
        title = tag("title")
        low = title.lower()
        if "cbi" not in low and "industrial trends" not in low:
            continue
        if not any(k in low for k in _NEWS_INCLUDE) or any(k in low for k in _NEWS_EXCLUDE):
            continue
        try:
            d = parsedate_to_datetime(tag("pubDate")).date()
        except (TypeError, ValueError):
            continue
        if d < cutoff:
            continue
        items.append({"date": d.isoformat(), "title": title,
                      "url": tag("link"), "source": tag("source")})
    items.sort(key=lambda x: x["date"], reverse=True)
    return items
