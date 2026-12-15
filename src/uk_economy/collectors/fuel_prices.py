"""
UK fuel price collector.

Two sources are combined:

1. DESNZ weekly road fuel prices (GOV.UK)
   Weekly average pump prices (pence/litre) for petrol (ULSP/E10) and diesel
   (ULSD/B7) back to 2003. URL is scraped from the GOV.UK statistics page as
   it changes with each weekly release.

2. GOV.UK Fuel Finder API (near real-time)
   National median pump price computed from all reporting forecourts.
   Requires FUEL_FINDER_CLIENT_ID and FUEL_FINDER_CLIENT_SECRET env vars.
   Returns the current snapshot; called once per pipeline run to extend the
   daily time series forward from the DESNZ weekly baseline.

Fuel types:
  petrol  → DESNZ ULSP column  /  Fuel Finder E10
  diesel  → DESNZ ULSD column  /  Fuel Finder B7

series_id values:
  "petrol"        → E10, all stations
  "diesel"        → B7, all stations
  "petrol_ex_mway" → E10, excluding motorway service stations
  "diesel_ex_mway" → B7, excluding motorway service stations
"""

import io
import json
import logging
import os
import re
import statistics
from datetime import date
from pathlib import Path

import pandas as pd
import requests

log = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    )
}

_GOV_STATS_PAGE  = "https://www.gov.uk/government/statistics/weekly-road-fuel-prices"
_HIST_CSV_URL    = (
    "https://assets.publishing.service.gov.uk/media/"
    "68a3326b32d2c63f869343a3/weekly_road_fuel_prices_2003_to_2017.csv"
)
_FF_TOKEN_URL    = "https://www.fuel-finder.service.gov.uk/api/v1/oauth/generate_access_token"
_FF_PRICES_URL   = "https://www.fuel-finder.service.gov.uk/api/v1/pfs/fuel-prices"

_SNAPSHOT_PATH = Path(__file__).parents[3] / "data" / "fuel_snapshot.json"

_SUPERMARKET_KEYWORDS = {"tesco", "sainsbury", "asda", "morrisons", "aldi", "lidl", "co-op", "coop"}
_MOTORWAY_KEYWORDS   = {
    "service area", "services area", "motorway service",
    "welcome break", "moto ", "roadchef", "extra msa",
    "ferrybridge", "hilton park", "charnock richard",
}

# Plausible pump price range in ppl (filter obvious API errors)
_PRICE_MIN = 80.0
_PRICE_MAX = 300.0

# In-session caches
_desnz_cache: pd.DataFrame | None = None
_ff_stations_cache: list | None = None


# ---------------------------------------------------------------------------
# DESNZ weekly data
# ---------------------------------------------------------------------------

def _scrape_desnz_csv_url() -> str | None:
    """Scrape the GOV.UK stats page and return the URL of the current weekly CSV."""
    try:
        r = requests.get(_GOV_STATS_PAGE, headers=_HEADERS, timeout=20)
        r.raise_for_status()
        # Look for any CSV links to assets.publishing.service.gov.uk on this page
        matches = re.findall(
            r'https://assets\.publishing\.service\.gov\.uk/[^\s"\']+\.csv',
            r.text,
        )
        # Deduplicate while preserving order
        seen: set[str] = set()
        matches = [u for u in matches if not (u in seen or seen.add(u))]
        # Prefer the one that does NOT contain "2003_to_2017" (i.e. the current file)
        current = [u for u in matches if "2003_to_2017" not in u]
        if current:
            return current[0]
        if matches:
            return matches[0]
    except Exception as e:
        log.warning("DESNZ: could not scrape stats page: %s", e)
    return None


def _parse_desnz_csv(content: bytes) -> pd.DataFrame:
    """
    Parse DESNZ weekly road fuel CSV.
    Returns DataFrame with columns: date, ulsp_ppl, ulsd_ppl.
    """
    # The CSV has a metadata header row before the column names.
    # Try reading with different skiprows until we get a parseable header.
    for skip in (0, 1, 2, 3):
        try:
            df = pd.read_csv(
                io.BytesIO(content),
                skiprows=skip,
                na_values=["", ".", "N/A", "n/a"],
            )
            df.columns = [str(c).strip().lower() for c in df.columns]
            # Find date column and price columns
            date_col  = next((c for c in df.columns if "date" in c), None)
            ulsp_col  = next((c for c in df.columns if "ulsp" in c and "duty" not in c and "vat" not in c), None)
            ulsd_col  = next((c for c in df.columns if "ulsd" in c and "duty" not in c and "vat" not in c), None)
            if date_col and ulsp_col and ulsd_col:
                df = df[[date_col, ulsp_col, ulsd_col]].rename(
                    columns={date_col: "date", ulsp_col: "ulsp_ppl", ulsd_col: "ulsd_ppl"}
                )
                df["date"] = pd.to_datetime(df["date"], dayfirst=True, errors="coerce")
                df = df.dropna(subset=["date"])
                df["ulsp_ppl"] = pd.to_numeric(df["ulsp_ppl"], errors="coerce")
                df["ulsd_ppl"] = pd.to_numeric(df["ulsd_ppl"], errors="coerce")
                df = df.dropna(subset=["ulsp_ppl", "ulsd_ppl"])
                return df.sort_values("date").reset_index(drop=True)
        except Exception:
            continue
    log.warning("DESNZ: could not parse CSV")
    return pd.DataFrame()


def _load_desnz() -> pd.DataFrame:
    """Return combined DESNZ weekly series (2003-present)."""
    global _desnz_cache
    if _desnz_cache is not None:
        return _desnz_cache

    frames = []

    # Historical 2003-2017
    try:
        r = requests.get(_HIST_CSV_URL, headers=_HEADERS, timeout=30)
        r.raise_for_status()
        df = _parse_desnz_csv(r.content)
        if not df.empty:
            frames.append(df)
            log.info("DESNZ: loaded %d historical rows (2003–2017)", len(df))
    except Exception as e:
        log.warning("DESNZ: historical fetch failed: %s", e)

    # Current file (2018-present)
    current_url = _scrape_desnz_csv_url()
    if current_url:
        try:
            r = requests.get(current_url, headers=_HEADERS, timeout=30)
            r.raise_for_status()
            df = _parse_desnz_csv(r.content)
            if not df.empty:
                frames.append(df)
                log.info("DESNZ: loaded %d current rows from %s", len(df), current_url)
        except Exception as e:
            log.warning("DESNZ: current file fetch failed: %s", e)
    else:
        log.warning("DESNZ: could not find current CSV URL")

    if not frames:
        return pd.DataFrame()

    combined = pd.concat(frames).drop_duplicates("date").sort_values("date").reset_index(drop=True)
    _desnz_cache = combined
    return combined


# ---------------------------------------------------------------------------
# Fuel Finder API
# ---------------------------------------------------------------------------

def _ff_token() -> str | None:
    client_id     = os.environ.get("FUEL_FINDER_CLIENT_ID")
    client_secret = os.environ.get("FUEL_FINDER_CLIENT_SECRET")
    if not client_id or not client_secret:
        log.warning("Fuel Finder: FUEL_FINDER_CLIENT_ID / CLIENT_SECRET not set")
        return None
    try:
        r = requests.post(
            _FF_TOKEN_URL,
            json={"client_id": client_id, "client_secret": client_secret},
            headers={**_HEADERS, "Content-Type": "application/json"},
            timeout=20,
        )
        r.raise_for_status()
        data = r.json()
        # Response: {"success": true, "data": {"access_token": "..."}, "message": "..."}
        token = (
            data.get("access_token")
            or data.get("token")
            or (data.get("data") or {}).get("access_token")
        )
        if not token:
            log.warning("Fuel Finder: unexpected token response: %s", list(data.keys()))
        return token
    except Exception as e:
        log.warning("Fuel Finder: token fetch failed: %s", e)
        return None


def _ff_get_stations() -> list:
    """Return cached batch-1 station list from the Fuel Finder API."""
    global _ff_stations_cache
    if _ff_stations_cache is not None:
        return _ff_stations_cache

    token = _ff_token()
    if not token:
        return []
    try:
        r = requests.get(
            _FF_PRICES_URL,
            params={"batch-number": 1},
            headers={**_HEADERS, "Authorization": f"Bearer {token}", "Accept": "application/json"},
            timeout=60,
        )
        r.raise_for_status()
        stations = r.json()
        if not isinstance(stations, list):
            stations = stations.get("data", [])
        _ff_stations_cache = stations
        log.info("Fuel Finder: loaded %d stations", len(stations))
        return stations
    except Exception as e:
        log.warning("Fuel Finder: station fetch failed: %s", e)
        return []


def _station_type(station: dict) -> str:
    """Classify a station as 'motorway', 'supermarket', or 'other' using trading_name."""
    name = (station.get("trading_name") or "").lower()
    if any(kw in name for kw in _MOTORWAY_KEYWORDS):
        return "motorway"
    if any(kw in name for kw in _SUPERMARKET_KEYWORDS):
        return "supermarket"
    return "other"


def _is_motorway(station: dict) -> bool:
    return _station_type(station) == "motorway"


def _ff_national_median(fuel_type: str, exclude_motorway: bool = False) -> float | None:
    """
    Return the national median pump price (ppl) for the given fuel_type.
    If exclude_motorway=True, motorway service stations are excluded.
    Prices outside [_PRICE_MIN, _PRICE_MAX] are treated as API errors and dropped.
    """
    stations = _ff_get_stations()
    if not stations:
        return None

    prices = []
    for station in stations:
        if exclude_motorway and _is_motorway(station):
            continue
        for fp in station.get("fuel_prices", []):
            ft = fp.get("fuel_type", "")
            match = (ft == fuel_type) or (fuel_type == "B7" and ft.startswith("B7"))
            if match:
                val = fp.get("price")
                if val is not None:
                    try:
                        v = float(val)
                        if _PRICE_MIN <= v <= _PRICE_MAX:
                            prices.append(v)
                    except (TypeError, ValueError):
                        pass

    if not prices:
        log.warning("Fuel Finder: no prices for %s (exclude_motorway=%s)", fuel_type, exclude_motorway)
        return None

    median = statistics.median(prices)
    log.info("Fuel Finder: %s median=%.1f ppl from %d prices (exclude_motorway=%s)",
             fuel_type, median, len(prices), exclude_motorway)
    return round(median, 1)


def save_snapshot() -> None:
    """
    Save today's per-station price snapshot to data/fuel_snapshot.json.
    Called once per pipeline run.  Skips silently if Fuel Finder is unavailable.
    """
    stations = _ff_get_stations()
    if not stations:
        return

    records = []
    for station in stations:
        stype = _station_type(station)
        prices_by_fuel: dict[str, float] = {}
        for fp in station.get("fuel_prices", []):
            ft  = fp.get("fuel_type", "")
            val = fp.get("price")
            if val is None:
                continue
            try:
                v = float(val)
            except (TypeError, ValueError):
                continue
            if not (_PRICE_MIN <= v <= _PRICE_MAX):
                continue
            # Normalise fuel type key
            if ft == "E10":
                prices_by_fuel["E10"] = v
            elif ft.startswith("B7"):
                prices_by_fuel["B7"] = v

        if prices_by_fuel:
            records.append({
                "name": station.get("trading_name") or "",
                "type": stype,
                **prices_by_fuel,
            })

    snapshot = {
        "date":     date.today().isoformat(),
        "stations": records,
    }
    try:
        _SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
        _SNAPSHOT_PATH.write_text(json.dumps(snapshot, separators=(",", ":")))
        log.info("Fuel Finder: snapshot saved (%d stations) → %s", len(records), _SNAPSHOT_PATH)
    except Exception as e:
        log.warning("Fuel Finder: could not save snapshot: %s", e)


# ---------------------------------------------------------------------------
# Public fetch functions
# ---------------------------------------------------------------------------

def fetch(series_id: str) -> list[tuple[str, float]]:
    """
    Return (YYYY-MM-DD, pence_per_litre) tuples for the given series_id.

    series_id values:
      "petrol"         → E10, all stations (DESNZ history + Fuel Finder)
      "diesel"         → B7, all stations
      "petrol_ex_mway" → E10, Fuel Finder only, excluding motorway stations
      "diesel_ex_mway" → B7, Fuel Finder only, excluding motorway stations
    """
    exclude_motorway = series_id.endswith("_ex_mway")
    base_id = series_id.replace("_ex_mway", "")

    col     = "ulsp_ppl" if base_id == "petrol" else "ulsd_ppl"
    ff_fuel = "E10"      if base_id == "petrol" else "B7"

    results: list[tuple[str, float]] = []

    # DESNZ history is only meaningful for all-station averages
    if not exclude_motorway:
        desnz = _load_desnz()
        if not desnz.empty and col in desnz.columns:
            sub = desnz[["date", col]].dropna()
            results = [(row["date"].strftime("%Y-%m-%d"), round(float(row[col]), 2))
                       for _, row in sub.iterrows()]

    # Append / replace today's Fuel Finder snapshot
    today_str = date.today().isoformat()
    ff_price = _ff_national_median(ff_fuel, exclude_motorway=exclude_motorway)
    if ff_price is not None:
        results = [(d, v) for d, v in results if d != today_str]
        results.append((today_str, ff_price))
        results.sort()

    return results
