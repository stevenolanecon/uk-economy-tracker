"""
OECD Business Tendency Surveys collector (formerly MEI_BTS_COS, now DF_BTS).

Fetches UK manufacturing survey data — export order books and business
confidence — from the OECD Data Explorer SDMX API (sdmx.oecd.org). No API key required.

series_id format: "MEASURE:ACTIVITY", e.g. "XR:C" or "BCICP:C"
"""

from __future__ import annotations

import logging
from datetime import date

import pandas as pd
import requests

log = logging.getLogger(__name__)

# The legacy stats.oecd.org MEI_BTS_COS endpoint now redirects to the new
# OECD Data Explorer API (dataflow DSD_STES@DF_BTS) and returns every
# country, in a JSON shape with "structure" rather than "structures".
# Query the new API directly, filtered to the UK and the wanted measures.
# Dimension order (DSD_STES 4.0): REF_AREA.FREQ.MEASURE.UNIT_MEASURE.
#   ACTIVITY.ADJUSTMENT.TRANSFORMATION.TIME_HORIZ.METHODOLOGY
_URL = (
    "https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_BTS,/"
    "GBR.M.XR+BCICP..C....?startPeriod=1975-01&dimensionAtObservation=TIME_PERIOD"
)
_HEADERS = {
    "User-Agent": "uk-economy-tracker/1.0 (python-requests)",
    "Accept": "application/vnd.sdmx.data+json; charset=utf-8; version=1.0",
}

# Cache the raw response for the session so multiple series share one request
_cache: dict | None = None


def _get_data() -> dict:
    global _cache
    if _cache is not None:
        return _cache
    log.info("Fetching OECD DF_BTS data for GBR")
    resp = requests.get(_URL, headers=_HEADERS, timeout=60)
    resp.raise_for_status()
    _cache = resp.json()
    return _cache


def _dim_values(dims: list[dict], dim_id: str) -> list[str]:
    d = next((d for d in dims if d["id"] == dim_id), None)
    if d is None:
        raise ValueError(f"OECD BTS: dimension {dim_id} missing from response")
    return [v["id"] for v in (d.get("values") or [])]


def fetch_oecd_bts(series_id: str) -> pd.DataFrame:
    """
    Fetch a UK manufacturing BTS series from OECD.

    series_id: "MEASURE:ACTIVITY" — e.g. "XR:C" for export order books,
               "BCICP:C" for business confidence index.

    Returns DataFrame with columns [date, value] sorted ascending,
    one row per month (period-end date, last day of month).
    """
    measure, activity = series_id.split(":")
    data = _get_data()["data"]

    # SDMX-JSON 1.0 uses "structure"; 2.0 uses "structures": [...]
    structure = data.get("structure") or (data.get("structures") or [None])[0]
    if not structure:
        raise ValueError("OECD BTS: no structure in response")
    ds = data["dataSets"][0]

    series_dims = structure["dimensions"]["series"]
    dim_ids     = [d["id"] for d in series_dims]
    time_dim    = next(d for d in structure["dimensions"]["observation"] if d["id"] == "TIME_PERIOD")
    periods     = [p["id"] for p in time_dim["values"]]

    wanted = {"REF_AREA": "GBR", "FREQ": "M", "MEASURE": measure, "ACTIVITY": activity}
    try:
        wanted_idx = {dim_ids.index(k): _dim_values(series_dims, k).index(v)
                      for k, v in wanted.items()}
    except ValueError as e:
        raise ValueError(f"OECD BTS: dimension value not found: {e}") from e

    records = []
    for key, s in ds.get("series", {}).items():
        parts = [int(x) for x in key.split(":")]
        if any(parts[pos] != idx for pos, idx in wanted_idx.items()):
            continue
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

    if records:
        latest = max(r["date"] for r in records)
        if (pd.Timestamp.today() - latest).days > 180:
            log.warning(f"OECD BTS: latest GBR {series_id} observation is {latest:%Y-%m} "
                        "— OECD may have stopped receiving this series")

    if not records:
        log.warning(f"OECD BTS: no data found for GBR {series_id}")
        return pd.DataFrame(columns=["date", "value"])

    df = pd.DataFrame(records).sort_values("date").reset_index(drop=True)
    return df
