"""
Bank of England nominal spot gilt yield curve.

Downloads the BoE yield curve ZIP files and extracts monthly end-of-period
yields for a specified maturity (in years) from the "4. spot curve" sheet.

Source: https://www.bankofengland.co.uk/statistics/yield-curves
"""

import io
import logging
import zipfile

import openpyxl
import requests

log = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    )
}

_LATEST_URL = (
    "https://www.bankofengland.co.uk/-/media/boe/files/statistics/"
    "yield-curves/latest-yield-curve-data.zip"
)
_HIST_URL = (
    "https://www.bankofengland.co.uk/-/media/boe/files/statistics/"
    "yield-curves/glcnominalddata.zip"
)

# In-session cache — shared across the 5 gilt series calls in one pipeline run
_cache: dict | None = None


def _fetch_zip(url: str, xlsx_name: str, timeout: int = 60) -> bytes:
    session = requests.Session()
    session.headers.update(_HEADERS)
    resp = session.get(url, timeout=timeout)
    resp.raise_for_status()
    z = zipfile.ZipFile(io.BytesIO(resp.content))
    with z.open(xlsx_name) as f:
        return f.read()


def _parse_spot_sheet(xlsx_bytes: bytes) -> dict[str, dict[float, float]]:
    """
    Parse the "4. spot curve" sheet.
    Returns {date_str: {maturity_years: yield_pct}}.
    Row 4 (index 3) = maturity headers; rows 6+ (index 5+) = daily data.
    """
    wb = openpyxl.load_workbook(
        io.BytesIO(xlsx_bytes), read_only=True, data_only=True
    )
    ws = wb["4. spot curve"]
    rows = list(ws.iter_rows(values_only=True))

    mat_row = rows[3]
    mat_indices: dict[float, int] = {
        float(mat_row[i]): i
        for i in range(len(mat_row))
        if isinstance(mat_row[i], (int, float))
    }

    data: dict[str, dict[float, float]] = {}
    for row in rows[5:]:
        if row[0] is None or not hasattr(row[0], "year"):
            continue
        date_str = row[0].strftime("%Y-%m-%d")
        yields: dict[float, float] = {}
        for mat, idx in mat_indices.items():
            v = row[idx]
            if isinstance(v, (int, float)):
                yields[mat] = round(float(v), 4)
        data[date_str] = yields

    return data


def _load_all() -> dict[str, dict[float, float]]:
    """Download and merge historical + current-month data. Cached for the session."""
    global _cache
    if _cache is not None:
        return _cache

    log.info("Gilts: downloading BoE yield curve data...")
    merged: dict[str, dict[float, float]] = {}

    try:
        hist_bytes = _fetch_zip(
            _HIST_URL,
            "GLC Nominal daily data_2025 to present.xlsx",
            timeout=120,
        )
        merged.update(_parse_spot_sheet(hist_bytes))
        log.info(f"Gilts: loaded {len(merged)} historical trading days")
    except Exception as e:
        log.warning(f"Gilts: historical ZIP failed ({e}); continuing with latest only")

    try:
        latest_bytes = _fetch_zip(
            _LATEST_URL,
            "GLC Nominal daily data current month.xlsx",
        )
        merged.update(_parse_spot_sheet(latest_bytes))
    except Exception as e:
        log.error(f"Gilts: latest ZIP failed: {e}")
        if not merged:
            raise

    _cache = merged
    return merged


def fetch(maturity: str) -> list[tuple[str, float]]:
    """
    Return daily gilt yields for the given maturity (e.g. "10").
    Returns list of (YYYY-MM-DD, yield_pct) tuples, one per trading day.
    """
    mat_f = float(maturity)
    daily_data = _load_all()

    results = []
    for date_str, yields in daily_data.items():
        if mat_f in yields:
            results.append((date_str, yields[mat_f]))

    if not results:
        log.warning(f"Gilts: no data for maturity {mat_f}Y")
        return []

    return sorted(results)
