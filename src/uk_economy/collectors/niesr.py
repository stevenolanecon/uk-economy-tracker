"""
Fetches the latest post from the NIESR (National Institute of Economic
and Social Research) blog via RSS. Full article text is included in the feed.
"""

import logging
import re
import xml.etree.ElementTree as ET

import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

_RSS_URL = "https://niesr.ac.uk/feed"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    )
}

# Keywords to prefer when selecting the most relevant recent post
_PREFERRED_KEYWORDS = [
    "economic outlook", "gdp", "inflation", "forecast", "monetary policy",
    "uk economy", "growth", "recession", "interest rate", "fiscal",
]


def fetch() -> dict | None:
    try:
        resp = requests.get(_RSS_URL, headers=_HEADERS, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        log.error(f"NIESR: RSS fetch failed: {e}")
        return None

    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError as e:
        log.error(f"NIESR: RSS parse failed: {e}")
        return None

    ns = {"content": "http://purl.org/rss/1.0/modules/content/"}
    items = root.findall(".//item")
    if not items:
        log.warning("NIESR: no items in RSS feed")
        return None

    # Score items by keyword relevance; fall back to most recent
    def _score(item):
        title = (item.findtext("title") or "").lower()
        desc  = (item.findtext("description") or "").lower()
        return sum(1 for kw in _PREFERRED_KEYWORDS if kw in title or kw in desc)

    best = max(items[:10], key=_score)

    title = best.findtext("title") or "NIESR Blog"
    url   = best.findtext("link") or "https://niesr.ac.uk"

    # Full text is in content:encoded CDATA block
    raw_content = best.find("content:encoded", ns)
    if raw_content is not None and raw_content.text:
        html_text = raw_content.text
    else:
        html_text = best.findtext("description") or ""

    # Strip HTML tags
    soup = BeautifulSoup(html_text, "html.parser")
    text = soup.get_text(separator="\n", strip=True)
    # Collapse excessive whitespace
    text = re.sub(r"\n{3,}", "\n\n", text).strip()

    if not text:
        log.warning("NIESR: no text extracted from RSS item")
        return None

    log.info(f"NIESR: fetched '{title}' ({len(text)} chars)")
    return {"title": title, "text": text, "url": url}
