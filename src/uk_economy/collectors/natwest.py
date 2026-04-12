"""
Fetches and parses the NatWest Chief Economist weekly newsletter.

The URL https://natwestchiefeconomist.newsweaver.com always serves the latest
issue. Published every Monday.
"""

import logging

import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

_URL = "https://natwestchiefeconomist.newsweaver.com"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    )
}


def fetch() -> dict | None:
    """
    Fetch the latest NatWest Chief Economist newsletter.

    Returns:
        {"title": str, "text": str, "url": str} or None on failure.
        text is the full newsletter body, stripped of nav/footer boilerplate.
    """
    try:
        resp = requests.get(_URL, headers=_HEADERS, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        log.error(f"NatWest newsletter: fetch failed: {e}")
        return None

    soup = BeautifulSoup(resp.text, "html.parser")

    title = soup.title.string.strip() if soup.title and soup.title.string else ""

    # Remove nav, footer, script, style elements before extracting text
    for tag in soup(["script", "style", "nav", "footer", "head"]):
        tag.decompose()

    text = soup.get_text(separator="\n", strip=True)

    # The canonical link gives the stable URL for this specific issue
    canonical = soup.find("link", rel="canonical")
    url = canonical["href"] if canonical and canonical.get("href") else _URL

    log.info(f"NatWest newsletter: fetched '{title}' ({len(text)} chars)")
    return {"title": title, "text": text, "url": url}
