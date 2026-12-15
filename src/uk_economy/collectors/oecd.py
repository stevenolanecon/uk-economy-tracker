"""
UK CBI Industrial Trends Survey balances (OECD Business Tendency Surveys),
fetched from FRED's mirror of the OECD Main Economic Indicators.

Why FRED: the legacy OECD endpoint (stats.oecd.org MEI_BTS_COS) now redirects
to the new OECD Data Explorer dataflow DSD_STES@DF_BTS, whose UK series stop
at Dec 2021. FRED still carries the same OECD MEI series for the UK, current
to within ~1-2 months (values verified identical for Jan–Apr 2026, Dec 2026).

series_id format (unchanged from the OECD version): "MEASURE:ACTIVITY",
e.g. "XR:C" (export order books) or "BCICP:C" (business confidence).
"""

from __future__ import annotations

import io
import logging

import pandas as pd
import requests

log = logging.getLogger(__name__)

# OECD MEASURE:ACTIVITY → FRED series id
_FRED_IDS = {
    "XR:C":    "BSXRLV02GBM086S",   # Manufacturing: export order books, UK
    "BCICP:C": "BSCICP02GBM460S",   # Manufacturing: composite business confidence, UK
}

_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={fred_id}"
# FRED hangs for browser-style/custom User-Agents (see brent.py) — send none.
_HEADERS: dict[str, str] = {}


def fetch_oecd_bts(series_id: str) -> pd.DataFrame:
    """
    Fetch a UK manufacturing business-tendency series.

    Returns DataFrame with columns [date, value] sorted ascending,
    one row per month (period-end date, last day of month).
    """
    fred_id = _FRED_IDS.get(series_id)
    if fred_id is None:
        raise ValueError(f"OECD BTS: no FRED mapping for '{series_id}'. Known: {list(_FRED_IDS)}")

    resp = requests.get(_URL.format(fred_id=fred_id), headers=_HEADERS, timeout=90)
    resp.raise_for_status()

    df = pd.read_csv(io.StringIO(resp.text), na_values=[".", ""])
    if df.shape[1] != 2:
        raise ValueError(f"OECD BTS: unexpected FRED CSV columns for {fred_id}: {list(df.columns)}")
    df.columns = ["date", "value"]
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna()

    # FRED dates months by their first day; the tracker stores month-end dates.
    df["date"] = df["date"] + pd.offsets.MonthEnd(0)
    df = df.sort_values("date").reset_index(drop=True)

    if not df.empty and (pd.Timestamp.today() - df["date"].iloc[-1]).days > 180:
        log.warning(f"OECD BTS: latest {series_id} ({fred_id}) observation is "
                    f"{df['date'].iloc[-1]:%Y-%m} — source may have stopped updating")

    log.info(f"OECD BTS via FRED {fred_id}: {len(df)} obs to {df['date'].iloc[-1]:%Y-%m}")
    return df[["date", "value"]]
