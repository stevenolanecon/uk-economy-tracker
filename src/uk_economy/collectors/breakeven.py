"""
BoE implied breakeven inflation rates.

Breakeven = nominal spot yield − real (index-linked) spot yield.
For the current month the BoE publishes this directly in the same ZIP as the
nominal curve; for the 2025-present history we compute it from the nominal and
real curve historical ZIPs.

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
_NOMINAL_HIST_URL = (
    "https://www.bankofengland.co.uk/-/media/boe/files/statistics/"
    "yield-curves/glcnominalddata.zip"
)
_REAL_HIST_URL = (
    "https://www.bankofengland.co.uk/-/media/boe/files/statistics/"
    "yield-curves/glcrealddata.zip"
)

# In-session cache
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
    """Parse '4. spot curve' sheet. Returns {date_str: {maturity: value}}."""
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), read_only=True, data_only=True)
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
        vals: dict[float, float] = {}
        for mat, idx in mat_indices.items():
            v = row[idx]
            if isinstance(v, (int, float)):
                vals[mat] = round(float(v), 4)
        data[date_str] = vals

    return data


def _load_all() -> dict[str, dict[float, float]]:
    """
    Build daily breakeven series. Cached for the session.

    Strategy:
      1. Nominal history (2025-present) from glcnominalddata.zip
      2. Real history (2025-present) from glcrealddata.zip
      3. Compute breakeven = nominal - real for overlapping dates
      4. Overlay current month with BoE's pre-computed inflation curve
         (from latest-yield-curve-data.zip) which is more precise.
    """
    global _cache
    if _cache is not None:
        return _cache

    log.info("Breakeven: downloading BoE yield curve data...")

    nominal: dict[str, dict[float, float]] = {}
    try:
        nb = _fetch_zip(
            _NOMINAL_HIST_URL,
            "GLC Nominal daily data_2025 to present.xlsx",
            timeout=120,
        )
        nominal.update(_parse_spot_sheet(nb))
        log.info(f"Breakeven: {len(nominal)} nominal historical trading days")
    except Exception as e:
        log.warning(f"Breakeven: nominal history failed ({e})")

    real: dict[str, dict[float, float]] = {}
    try:
        rb = _fetch_zip(
            _REAL_HIST_URL,
            "GLC Real daily data_2025 to present.xlsx",
            timeout=120,
        )
        real.update(_parse_spot_sheet(rb))
        log.info(f"Breakeven: {len(real)} real historical trading days")
    except Exception as e:
        log.warning(f"Breakeven: real history failed ({e})")

    # Compute breakeven = nominal - real for historical dates
    merged: dict[str, dict[float, float]] = {}
    for date_str in set(nominal) & set(real):
        n, r = nominal[date_str], real[date_str]
        bkv = {mat: round(n[mat] - r[mat], 4) for mat in n if mat in r}
        if bkv:
            merged[date_str] = bkv

    # Overlay current month with BoE's own pre-computed breakeven (more accurate)
    try:
        ib = _fetch_zip(_LATEST_URL, "GLC Inflation daily data current month.xlsx")
        current = _parse_spot_sheet(ib)
        merged.update(current)
        log.info(f"Breakeven: overlaid {len(current)} current-month days (pre-computed)")
    except Exception as e:
        log.warning(f"Breakeven: current month pre-computed curve failed ({e})")

    _cache = merged
    return merged


def fetch(maturity: str) -> list[tuple[str, float]]:
    """
    Return daily breakeven inflation rates for the given maturity (e.g. "10").
    Returns list of (YYYY-MM-DD, breakeven_pct) tuples.
    """
    mat_f = float(maturity)
    daily_data = _load_all()

    results = [
        (date_str, vals[mat_f])
        for date_str, vals in daily_data.items()
        if mat_f in vals
    ]

    if not results:
        log.warning(f"Breakeven: no data for maturity {mat_f}Y")
        return []

    return sorted(results)


def fetch_forward(series_id: str) -> list[tuple[str, float]]:
    """
    Compute a forward breakeven rate from two spot maturities.

    series_id format: "near:far"  e.g. "5:10" for the 5yr5yr forward.

    Formula (annually compounded):
        forward = ((1 + be_far/100)^far / (1 + be_near/100)^near)^(1/(far-near)) - 1
        returned as a percentage.
    """
    near, far = (float(x) for x in series_id.split(":"))
    horizon = far - near
    daily_data = _load_all()

    results = []
    for date_str, vals in daily_data.items():
        if near not in vals or far not in vals:
            continue
        be_near = vals[near] / 100
        be_far = vals[far] / 100
        fwd = ((1 + be_far) ** far / (1 + be_near) ** near) ** (1 / horizon) - 1
        results.append((date_str, round(fwd * 100, 4)))

    if not results:
        log.warning(f"Forward breakeven: no data for {series_id}")
        return []

    return sorted(results)
