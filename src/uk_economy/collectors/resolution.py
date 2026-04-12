"""
Fetches the latest post from the Resolution Foundation blog via RSS.
Focuses on living standards, wages, inequality, housing and public finances.
"""

import logging
import re
import xml.etree.ElementTree as ET

import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

_RSS_URL = "https://www.resolutionfoundation.org/feed/"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    )
}

_PREFERRED_KEYWORDS = [
    "living standards", "wages", "earnings", "inflation", "housing",
    "public finances", "spending", "budget", "inequality", "labour market",
    "uk economy", "gdp", "growth", "energy", "poverty",
]


def fetch() -> dict | None:
    try:
        resp = requests.get(_RSS_URL, headers=_HEADERS, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        log.error(f"Resolution Foundation: RSS fetch failed: {e}")
        return None

    try:
        root = ET.fromstring(resp.content)
    except ET.ParseError as e:
        log.error(f"Resolution Foundation: RSS parse failed: {e}")
        return None

    ns = {"content": "http://purl.org/rss/1.0/modules/content/"}
    items = root.findall(".//item")
    if not items:
        log.warning("Resolution Foundation: no items in RSS feed")
        return None

    def _score(item):
        title = (item.findtext("title") or "").lower()
        desc  = (item.findtext("description") or "").lower()
        return sum(1 for kw in _PREFERRED_KEYWORDS if kw in title or kw in desc)

    best = max(items[:10], key=_score)

    title = best.findtext("title") or "Resolution Foundation"
    url   = best.findtext("link") or "https://www.resolutionfoundation.org"

    raw_content = best.find("content:encoded", ns)
    if raw_content is not None and raw_content.text:
        html_text = raw_content.text
    else:
        html_text = best.findtext("description") or ""

    soup = BeautifulSoup(html_text, "html.parser")
    text = soup.get_text(separator="\n", strip=True)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()

    if not text:
        log.warning("Resolution Foundation: no text extracted from RSS item")
        return None

    log.info(f"Resolution Foundation: fetched '{title}' ({len(text)} chars)")
    return {"title": title, "text": text, "url": url}
