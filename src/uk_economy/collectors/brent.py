"""
Brent crude oil spot price (USD/barrel) from FRED (St. Louis Fed).

Series: DCOILBRENTEU — daily, back to 1987.
Source: https://fred.stlouisfed.org/series/DCOILBRENTEU
Fetched via collectors/fred.py (official FRED API when FRED_API_KEY is set).
"""

import logging

from . import fred

log = logging.getLogger(__name__)

_SERIES = "DCOILBRENTEU"


def fetch() -> list[tuple[str, float]]:
    """Return (YYYY-MM-DD, USD_per_barrel) tuples for Brent crude spot price."""
    df = fred.fetch_series(_SERIES)
    log.info("Brent: loaded %d daily observations", len(df))
    return [(d.strftime("%Y-%m-%d"), round(float(v), 2)) for d, v in zip(df["date"], df["value"])]
