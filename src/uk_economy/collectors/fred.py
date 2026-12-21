"""
Shared FRED (St. Louis Fed) series fetcher.

Since Dec 2026 the public fredgraph.csv download sits behind Akamai bot
protection and returns 403 "Access Denied" to scripts. The supported route
is the official FRED API, which needs a free API key:
    https://fredaccount.stlouisfed.org/apikeys
Set it as the FRED_API_KEY environment variable (for the scheduled job, in
the launchd plist's EnvironmentVariables). Without a key we fall back to the
old CSV download, which may be blocked.
"""

from __future__ import annotations

import io
import logging
import os

import pandas as pd
import requests

log = logging.getLogger(__name__)

_API_URL = "https://api.stlouisfed.org/fred/series/observations"
_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"


def fetch_series(series_id: str, timeout: int = 90) -> pd.DataFrame:
    """Return DataFrame [date (datetime), value (float)] sorted ascending, NaNs dropped."""
    api_key = os.environ.get("FRED_API_KEY")
    if api_key:
        resp = requests.get(_API_URL, timeout=timeout, params={
            "series_id": series_id, "api_key": api_key, "file_type": "json",
        })
        if resp.status_code != 200:
            # Don't echo the URL (it contains the key)
            raise RuntimeError(f"FRED API error {resp.status_code} for {series_id}: {resp.text[:200]}")
        obs = resp.json().get("observations", [])
        df = pd.DataFrame(obs, columns=["date", "value"])
    else:
        log.warning("FRED_API_KEY not set — trying the public CSV download (often blocked)")
        # FRED's CSV endpoint hangs for browser-style User-Agents; send no custom headers.
        resp = requests.get(_CSV_URL.format(series_id=series_id), timeout=timeout)
        resp.raise_for_status()
        df = pd.read_csv(io.StringIO(resp.text), na_values=[".", ""])
        if df.shape[1] != 2:
            raise ValueError(f"FRED: unexpected CSV columns for {series_id}: {list(df.columns)}")
        df.columns = ["date", "value"]

    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["value"] = pd.to_numeric(df["value"], errors="coerce")   # "." = missing
    return df.dropna().sort_values("date").reset_index(drop=True)
