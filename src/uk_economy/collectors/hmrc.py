"""
HMRC tax receipts collector.

Source: HMRC Tax and NICs Receipts for the UK (monthly ODS file)
Page:   https://www.gov.uk/government/statistics/hmrc-tax-and-nics-receipts-for-the-uk
Sheet:  Receipts_Monthly

The ODS URL changes with each update (content-addressed hash in the path).
We scrape the stats page each run to find the current download link.

The file is downloaded once per pipeline run and cached in-process.
"""

from __future__ import annotations

import io
import logging
from datetime import date

import pandas as pd
import requests
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

_STATS_PAGE = "https://www.gov.uk/government/statistics/hmrc-tax-and-nics-receipts-for-the-uk"
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; uk-economy-tracker/1.0)"}
_SHEET = "Receipts_Monthly"
_HEADER_ROW = 5   # 0-indexed row containing column names
_DATE_COL = 0     # column 0 contains "April 2016", "May 2016" etc.

# Map series_id → column index in the sheet
COLUMN_MAP: dict[str, int] = {
    "total_receipts":    2,
    "income_tax":        3,
    "nic":               8,
    "vat":              12,
    "corporation_tax":  13,
    "sdlt":             28,
    "inheritance_tax":  26,
    "fuel_duties":      25,
}

# Module-level cache so the ODS is downloaded only once per process
_cache: pd.DataFrame | None = None


def _find_ods_url() -> str:
    resp = requests.get(_STATS_PAGE, headers=_HEADERS, timeout=15)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.content, "lxml")
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "NS_Table.ods" in href or (href.endswith(".ods") and "hmrc" in href.lower()):
            return href if href.startswith("http") else f"https://www.gov.uk{href}"
    # Fallback: any .ods link on the page
    for a in soup.find_all("a", href=True):
        if a["href"].endswith(".ods"):
            href = a["href"]
            return href if href.startswith("http") else f"https://www.gov.uk{href}"
    raise RuntimeError("Could not find HMRC ODS download link on stats page")


def _load_dataframe() -> pd.DataFrame:
    global _cache
    if _cache is not None:
        return _cache

    ods_url = _find_ods_url()
    log.info(f"HMRC: downloading ODS from {ods_url}")
    resp = requests.get(ods_url, headers=_HEADERS, timeout=30)
    resp.raise_for_status()

    df = pd.read_excel(io.BytesIO(resp.content), engine="odf",
                       sheet_name=_SHEET, header=None)
    _cache = df
    return df


def _parse_date(raw: str) -> str | None:
    """Convert 'April 2016' → '2016-04-01'. Returns None if unparseable."""
    try:
        dt = pd.to_datetime(raw, format="%B %Y")
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return None


def fetch(series_id: str) -> list[tuple[str, float]]:
    """
    Return [(iso_date, value), ...] for the given series_id.
    Values are in £ million as published by HMRC.
    """
    if series_id not in COLUMN_MAP:
        raise ValueError(f"Unknown HMRC series_id '{series_id}'. "
                         f"Valid keys: {list(COLUMN_MAP)}")

    col_idx = COLUMN_MAP[series_id]
    df = _load_dataframe()

    observations = []
    for _, row in df.iloc[_HEADER_ROW + 1:].iterrows():
        raw_date = str(row.iloc[_DATE_COL]).strip()
        if not raw_date or raw_date in ("nan", "End of worksheet"):
            continue
        iso_date = _parse_date(raw_date)
        if iso_date is None:
            continue
        raw_val = row.iloc[col_idx]
        if pd.isna(raw_val):
            continue
        try:
            observations.append((iso_date, float(raw_val)))
        except (ValueError, TypeError):
            continue

    return observations
