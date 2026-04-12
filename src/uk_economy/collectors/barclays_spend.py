"""
Fetches the Barclays Corporate UK Consumer Spend Report.
Single stable URL, updated monthly. Covers ~50% of UK card transactions.
"""

import logging
import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

_URL = "https://www.barclayscorporate.com/insights/industry-expertise/uk-consumer-spending-report/"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    )
}


def fetch() -> dict | None:
    try:
        resp = requests.get(_URL, headers=_HEADERS, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        log.error(f"Barclays spend: fetch failed: {e}")
        return None

    soup = BeautifulSoup(resp.text, "html.parser")

    for tag in soup(["script", "style", "nav", "footer", "head"]):
        tag.decompose()

    title = soup.title.string.strip() if soup.title and soup.title.string else "Barclays UK Consumer Spend Report"

    paras = [p.get_text(strip=True) for p in soup.find_all("p") if len(p.get_text(strip=True)) > 60]
    text = "\n\n".join(paras)

    if not text:
        log.warning("Barclays spend: no meaningful paragraphs found")
        return None

    log.info(f"Barclays spend: fetched '{title}' ({len(text)} chars)")
    return {"title": title, "text": text, "url": _URL}
