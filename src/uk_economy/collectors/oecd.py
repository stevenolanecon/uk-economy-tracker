"""
OECD MEI Business Tendency Surveys (MEI_BTS_COS) collector.

Fetches UK manufacturing survey data — export order books and business
confidence — from the OECD SDMX-JSON API. No API key required.

series_id format: "MEASURE:ACTIVITY", e.g. "XR:C" or "BCICP:C"
"""

from __future__ import annotations

import logging
from datetime import date

import pandas as pd
import requests

log = logging.getLogger(__name__)

_URL = (
    "https://stats.oecd.org/SDMX-JSON/data/MEI_BTS_COS/"
    "GBR..M/OECD?startTime=2000-01&format=json"
)
_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; uk-economy-tracker/1.0)"}

# Cache the raw response for the session so multiple series share one request
_cache: dict | None = None


def _get_data() -> dict:
    global _cache
    if _cache is not None:
        return _cache
    log.info("Fetching OECD MEI_BTS_COS data for GBR")
    resp = requests.get(_URL, headers=_HEADERS, timeout=30)
    resp.raise_for_status()
    _cache = resp.json()
    return _cache


def fetch_oecd_bts(series_id: str) -> pd.DataFrame:
    """
    Fetch a UK manufacturing BTS series from OECD.

    series_id: "MEASURE:ACTIVITY" — e.g. "XR:C" for export order books,
               "BCICP:C" for business confidence index.

    Returns DataFrame with columns [date, value] sorted ascending,
    one row per month (period-end date, last day of month).
    """
    measure, activity = series_id.split(":")
    data = _get_data()

    structure = data["data"]["structures"][0]
    ds        = data["data"]["dataSets"][0]

    series_dims   = structure["dimensions"]["series"]
    ref_vals      = [v["id"] for v in next(d for d in series_dims if d["id"] == "REF_AREA")["values"]]
    measure_vals  = [v["id"] for v in next(d for d in series_dims if d["id"] == "MEASURE")["values"]]
    activity_vals = [v["id"] for v in next(d for d in series_dims if d["id"] == "ACTIVITY")["values"]]
    time_dim      = next(d for d in structure["dimensions"]["observation"] if d["id"] == "TIME_PERIOD")
    periods       = [p["id"] for p in time_dim["values"]]

    try:
        gbr_idx  = ref_vals.index("GBR")
        meas_idx = measure_vals.index(measure)
        act_idx  = activity_vals.index(activity)
    except ValueError as e:
        raise ValueError(f"OECD BTS: dimension value not found: {e}") from e

    # Find the matching series (only monthly — freq index 0)
    records = []
    for key, s in ds["series"].items():
        parts = key.split(":")
        if (int(parts[0]) == gbr_idx
                and int(parts[1]) == 0          # monthly
                and int(parts[2]) == meas_idx
                and int(parts[4]) == act_idx):
            for obs_key, obs_val in s["observations"].items():
                period = periods[int(obs_key)]   # e.g. "2026-02"
                value  = obs_val[0]
                if value is None:
                    continue
                try:
                    yr, mo = int(period[:4]), int(period[5:7])
                    # Use last day of month as the observation date
                    if mo == 12:
                        end = date(yr + 1, 1, 1)
                    else:
                        end = date(yr, mo + 1, 1)
                    import datetime
                    end = end - datetime.timedelta(days=1)
                    records.append({"date": pd.Timestamp(end), "value": float(value)})
                except (ValueError, IndexError):
                    continue
            break  # stop at first matching series

    if not records:
        log.warning(f"OECD BTS: no data found for GBR {series_id}")
        return pd.DataFrame(columns=["date", "value"])

    df = pd.DataFrame(records).sort_values("date").reset_index(drop=True)
    return df
