"""
ONS release calendar scraper.

Uses the ONS release calendar RSS feed to find the next upcoming release date
for a given keyword. Returns ISO date strings (YYYY-MM-DD).

RSS endpoint:
  https://www.ons.gov.uk/releasecalendar?rss&keywords=<kw>&release-type=type-upcoming&limit=50&sort=date-oldest
"""

from __future__ import annotations

import logging
from xml.etree import ElementTree

import requests
from dateutil import parser as dateutil_parser

log = logging.getLogger(__name__)

_RSS_URL = (
    "https://www.ons.gov.uk/releasecalendar"
    "?rss&release-type=type-upcoming&limit=10&sort=date-newest&keywords={keywords}"
)
_RSS_URL_MULTI = (
    "https://www.ons.gov.uk/releasecalendar"
    "?rss&release-type=type-upcoming&limit=50&sort=date-newest&keywords={keywords}"
)

_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; uk-economy-tracker/1.0)"}


def fetch_next_release(keywords: str) -> str | None:
    """
    Return the ISO date (YYYY-MM-DD) of the next upcoming ONS release matching
    *keywords*, or None if nothing is found or the request fails.

    Picks the earliest-dated item whose title contains *keywords* (case-insensitive)
    to avoid false matches from unrelated releases that share a broad keyword.
    """
    url = _RSS_URL_MULTI.format(keywords=requests.utils.quote(keywords))
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=15)
        resp.raise_for_status()
    except requests.RequestException as e:
        log.warning(f"Release calendar request failed for '{keywords}': {e}")
        return None

    try:
        root = ElementTree.fromstring(resp.content)
    except ElementTree.ParseError as e:
        log.warning(f"Release calendar XML parse error for '{keywords}': {e}")
        return None

    # RSS structure: <rss><channel><item><pubDate>...</pubDate></item>...
    kw_lower = keywords.lower()
    candidates: list[tuple] = []
    for item in root.findall(".//item"):
        pub_date_el = item.find("pubDate")
        title_el = item.find("title")
        if pub_date_el is None or not pub_date_el.text:
            continue
        title = (title_el.text or "") if title_el is not None else ""
        if kw_lower not in title.lower():
            continue
        try:
            dt = dateutil_parser.parse(pub_date_el.text).date()
            candidates.append((dt, title))
        except (ValueError, OverflowError):
            continue

    if not candidates:
        log.debug(f"Release calendar: no title-matching upcoming items for '{keywords}'")
        return None

    # Return the soonest matching date
    candidates.sort()
    return candidates[0][0].isoformat()


def fetch_upcoming_dates(keywords: str, from_date: str, to_date: str) -> list[str]:
    """
    Return a sorted list of unique ISO dates for upcoming ONS releases matching
    *keywords* between *from_date* and *to_date* (inclusive, YYYY-MM-DD strings).
    """
    url = _RSS_URL_MULTI.format(keywords=requests.utils.quote(keywords))
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=15)
        resp.raise_for_status()
    except requests.RequestException as e:
        log.warning(f"Release calendar request failed for '{keywords}': {e}")
        return []

    try:
        root = ElementTree.fromstring(resp.content)
    except ElementTree.ParseError:
        return []

    kw_lower = keywords.lower()
    dates: set[str] = set()
    for item in root.findall(".//item"):
        pub_date_el = item.find("pubDate")
        title_el = item.find("title")
        if pub_date_el is None or not pub_date_el.text:
            continue
        title = (title_el.text or "") if title_el is not None else ""
        if kw_lower not in title.lower():
            continue
        try:
            dt = dateutil_parser.parse(pub_date_el.text).date().isoformat()
            if from_date <= dt <= to_date:
                dates.add(dt)
        except (ValueError, OverflowError):
            continue

    return sorted(dates)


def fetch_all(keyword_to_codes: dict[str, list[str]]) -> dict[str, str]:
    """
    Fetch next release dates for a mapping of {keyword: [series_codes]}.
    Returns {series_code: iso_date}.
    """
    result: dict[str, str] = {}
    for keyword, codes in keyword_to_codes.items():
        date_str = fetch_next_release(keyword)
        if date_str:
            log.info(f"Release calendar: '{keyword}' → {date_str} (for {codes})")
            for code in codes:
                result[code] = date_str
        else:
            log.debug(f"Release calendar: no date found for '{keyword}'")
    return result
