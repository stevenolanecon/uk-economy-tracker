"""
Brent crude oil spot price (USD/barrel) from FRED (St. Louis Fed).

Series: DCOILBRENTEU — daily, back to 1987.
Source: https://fred.stlouisfed.org/series/DCOILBRENTEU
No API key required for public series CSV download.
"""

import io
import logging

import pandas as pd
import requests

log = logging.getLogger(__name__)

_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DCOILBRENTEU"
# FRED hangs (no response → 90 s read timeout) for browser-style or custom
# User-Agents (seen Dec 2026), but answers normally for the default
# python-requests / curl UA. So send NO custom headers here.
_HEADERS: dict[str, str] = {}


def fetch() -> list[tuple[str, float]]:
    """Return (YYYY-MM-DD, USD_per_barrel) tuples for Brent crude spot price."""
    r = requests.get(_URL, headers=_HEADERS, timeout=90)
    r.raise_for_status()

    df = pd.read_csv(io.StringIO(r.text), na_values=[".", ""])
    df.columns = ["date", "value"]
    df["date"]  = pd.to_datetime(df["date"], errors="coerce")
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna().sort_values("date")

    log.info("Brent: loaded %d daily observations", len(df))
    return [(row["date"].strftime("%Y-%m-%d"), round(float(row["value"]), 2))
            for _, row in df.iterrows()]
