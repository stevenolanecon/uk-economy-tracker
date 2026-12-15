"""
FAO Food Price Index collector.

Nominal sub-indices (Cereals, Oils, Dairy, Meat, Sugar, Overall):
    CSV linked from the FAO page, currently
    https://www.fao.org/media/docs/worldfoodsituationlibraries/
        wfs-library/food_price_indices_data.csv

Real Food Price Index:
    Monthly Excel linked from the FAO page, currently
    https://www.fao.org/media/docs/worldfoodsituationlibraries/
        wfs-library/ffpi-data-{YYYY}-{MM}.xlsx

In Oct 2026 FAO moved these files from "default-document-library/" to
"wfs-library/" and dropped the month suffix from the CSV name, so links
are now discovered from the FAO page first. If that fails we fall back to
building URLs for the new folder (trying recent months for the xlsx).

Source: https://www.fao.org/worldfoodsituation/foodpricesindex/en
Base period: 2014-2016 = 100
"""

import html
import io
import logging
import re
from datetime import date, timedelta

import pandas as pd
import requests

log = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    )
}

# Column name in the CSV → series_id used in the registry
NOMINAL_COLS = {
    "Food Price Index": "fpi",
    "Cereals":          "cereals",
    "Oils":             "oils",
    "Dairy":            "dairy",
    "Meat":             "meat",
    "Sugar":            "sugar",
}

# In-session cache
_nominal_cache: pd.DataFrame | None = None
_real_cache: pd.DataFrame | None = None


_PAGE_URL = "https://www.fao.org/worldfoodsituation/foodpricesindex/en"
_LIB = "https://www.fao.org/media/docs/worldfoodsituationlibraries/wfs-library/"

_page_links: list[str] | None = None


def _discover_links() -> list[str]:
    """Return absolute .csv/.xlsx links from the FAO FPI page (cached)."""
    global _page_links
    if _page_links is not None:
        return _page_links
    links: list[str] = []
    try:
        resp = requests.get(_PAGE_URL, headers=_HEADERS, timeout=30)
        resp.raise_for_status()
        links = [html.unescape(u) for u in re.findall(
            r'href="(https://www\.fao\.org/media/docs/[^"]+?\.(?:csv|xlsx)[^"]*)"',
            resp.text,
        )]
    except Exception as e:
        log.warning("FAO: could not read page for links: %s", e)
    _page_links = links
    return links


def _get(url: str) -> bytes | None:
    try:
        resp = requests.get(url, headers=_HEADERS, timeout=30)
        if resp.status_code == 200 and resp.content:
            log.info(f"FAO: fetched {url}")
            return resp.content
        log.debug(f"FAO: {resp.status_code} for {url}")
    except Exception as e:
        log.debug(f"FAO: error fetching {url}: {e}")
    return None


def _fetch_file(link_pattern: str, fallback_urls: list[str]) -> bytes:
    """Fetch the first page link matching link_pattern, else try fallbacks."""
    candidates = [u for u in _discover_links() if re.search(link_pattern, u)]
    for url in candidates + fallback_urls:
        content = _get(url)
        if content is not None:
            return content
    raise RuntimeError("FAO: could not fetch data (page links and fallback URLs all failed)")


def _recent_months(n: int = 3) -> list[date]:
    today = date.today().replace(day=1)
    out = []
    for _ in range(n):
        out.append(today)
        today = (today - timedelta(days=1)).replace(day=1)
    return out


def _fetch_csv() -> bytes:
    return _fetch_file(
        r"/food_price_indices_data[^/]*\.csv",
        [_LIB + "food_price_indices_data.csv"],
    )


def _fetch_xlsx() -> bytes:
    return _fetch_file(
        r"/ffpi-data-\d{4}-\d{2}\.xlsx",
        [_LIB + f"ffpi-data-{d:%Y-%m}.xlsx" for d in _recent_months()],
    )


def _load_nominal() -> pd.DataFrame:
    """Return DataFrame with columns: date (datetime), fpi, cereals, oils, dairy, meat, sugar."""
    global _nominal_cache
    if _nominal_cache is not None:
        return _nominal_cache

    raw = _fetch_csv()
    # First two rows are title/base-period notes; row 3 is headers
    df = pd.read_csv(io.BytesIO(raw), skiprows=2)
    df = df.rename(columns=lambda c: c.strip())

    # Keep only known columns
    keep = {"Date": "date"} | {k: v for k, v in NOMINAL_COLS.items() if k in df.columns}
    df = df[list(keep.keys())].rename(columns=keep)
    df = df.dropna(subset=["date"])
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m")

    # Coerce all value columns to numeric
    for col in NOMINAL_COLS.values():
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.sort_values("date").reset_index(drop=True)
    _nominal_cache = df
    return df


# Mapping from Excel column names (Indices_Monthly_Real sheet) → series_id slugs
REAL_COLS = {
    "Food Price Index":    "real_fpi",
    "Meat Price Index":    "real_meat",
    "Dairy Price Index":   "real_dairy",
    "Cereals Price Index": "real_cereals",
    "Oils Price Index":    "real_oils",
    "Sugar Price Index":   "real_sugar",
}


def _load_real() -> pd.DataFrame:
    """
    Return DataFrame with columns: date, real_fpi, real_meat, real_dairy,
    real_cereals, real_oils, real_sugar.

    Reads from the 'Indices_Monthly_Real' sheet of the monthly Excel file.
    Header structure: rows 0-1 are title/base-period notes, row 2 is column names,
    row 3 is blank, data from row 4 onwards. Date column is labelled 'Month'.
    """
    global _real_cache
    if _real_cache is not None:
        return _real_cache

    raw = _fetch_xlsx()
    xl = pd.ExcelFile(io.BytesIO(raw))

    sheet = "Indices_Monthly_Real"
    if sheet not in xl.sheet_names:
        # Fall back to first sheet if structure changes
        sheet = xl.sheet_names[0]
        log.warning("FAO Excel: 'Indices_Monthly_Real' not found; using '%s'", sheet)

    df = xl.parse(sheet, header=2)   # row index 2 (0-based) is the header row
    df = df.rename(columns=lambda c: str(c).strip())

    # Date column is labelled "Month"
    date_col = next((c for c in df.columns if c.lower() in ("month", "date")), None)
    if date_col is None:
        log.warning("FAO Excel real: no date column found; columns: %s", list(df.columns))
        return pd.DataFrame()

    df = df.rename(columns={date_col: "date"})
    df = df.dropna(subset=["date"])
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"])

    rename = {k: v for k, v in REAL_COLS.items() if k in df.columns}
    keep = ["date"] + list(rename.keys())
    df = df[[c for c in keep if c in df.columns]].rename(columns=rename)

    for col in df.columns:
        if col != "date":
            df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.sort_values("date").reset_index(drop=True)
    _real_cache = df
    return df


def fetch_nominal(series_id: str) -> list[tuple[str, float]]:
    """
    Return (YYYY-MM-DD, value) pairs for the given nominal series_id.
    series_id must be one of: fpi, cereals, oils, dairy, meat, sugar.
    """
    df = _load_nominal()
    if series_id not in df.columns:
        log.warning("FAO nominal: series '%s' not in data; available: %s", series_id, list(df.columns))
        return []
    sub = df[["date", series_id]].dropna()
    return [(row["date"].strftime("%Y-%m-%d"), round(row[series_id], 2)) for _, row in sub.iterrows()]


def fetch_real(series_id: str) -> list[tuple[str, float]]:
    """
    Return (YYYY-MM-DD, value) pairs for the given real series_id.
    series_id must be one of: real_fpi (and real sub-indices if present in Excel).
    """
    df = _load_real()
    if df.empty or series_id not in df.columns:
        log.warning("FAO real: series '%s' not found; available: %s", series_id, list(df.columns) if not df.empty else [])
        return []
    sub = df[["date", series_id]].dropna()
    return [(row["date"].strftime("%Y-%m-%d"), round(row[series_id], 2)) for _, row in sub.iterrows()]
