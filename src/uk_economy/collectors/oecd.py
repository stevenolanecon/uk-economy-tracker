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

import logging

import pandas as pd

from . import fred

log = logging.getLogger(__name__)

# OECD MEASURE:ACTIVITY → FRED series id
_FRED_IDS = {
    "XR:C":    "BSXRLV02GBM086S",   # Manufacturing: export order books, UK
    "BCICP:C": "BSCICP02GBM460S",   # Manufacturing: composite business confidence, UK
}

def fetch_oecd_bts(series_id: str) -> pd.DataFrame:
    """
    Fetch a UK manufacturing business-tendency series.

    Returns DataFrame with columns [date, value] sorted ascending,
    one row per month (period-end date, last day of month).
    """
    fred_id = _FRED_IDS.get(series_id)
    if fred_id is None:
        raise ValueError(f"OECD BTS: no FRED mapping for '{series_id}'. Known: {list(_FRED_IDS)}")

    df = fred.fetch_series(fred_id)

    # FRED dates months by their first day; the tracker stores month-end dates.
    df["date"] = df["date"] + pd.offsets.MonthEnd(0)
    df = df.sort_values("date").reset_index(drop=True)

    if not df.empty and (pd.Timestamp.today() - df["date"].iloc[-1]).days > 180:
        log.warning(f"OECD BTS: latest {series_id} ({fred_id}) observation is "
                    f"{df['date'].iloc[-1]:%Y-%m} — source may have stopped updating")

    log.info(f"OECD BTS via FRED {fred_id}: {len(df)} obs to {df['date'].iloc[-1]:%Y-%m}")
    return df[["date", "value"]]
