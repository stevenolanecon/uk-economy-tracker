"""
FAO Food Price Index collector.

Nominal sub-indices (Cereals, Oils, Dairy, Meat, Sugar, Overall):
    Downloaded from the monthly CSV at:
    https://www.fao.org/media/docs/worldfoodsituationlibraries/
        default-document-library/food_price_indices_data_csv_{mon}.csv
    where {mon} is the 3-letter lowercase month abbreviation (e.g. "mar").

Real Food Price Index:
    Downloaded from the monthly Excel at:
    https://www.fao.org/media/docs/worldfoodsituationlibraries/
        default-document-library/ffpi-data-{YYYY}-{MM}.xlsx

Both URLs encode the release month, so we try the current month and fall
back to the previous month if the file isn't available yet.

Source: https://www.fao.org/worldfoodsituation/foodpricesindex/en
Base period: 2014-2016 = 100
"""

import io
import logging
from datetime import date, timedelta

import pandas as pd
import requests

log = logging.getLogger(__name__)

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    )
}

# Column name in the CSV → series_id used in the registry
NOMINAL_COLS = {
    "Food Price Index": "fpi",
    "Cereals":          "cereals",
    "Oils":             "oils",
    "Dairy":            "dairy",
    "Meat":             "meat",
    "Sugar":            "sugar",
}

# In-session cache
_nominal_cache: pd.DataFrame | None = None
_real_cache: pd.DataFrame | None = None


def _csv_url(dt: date) -> str:
    mon = dt.strftime("%b").lower()
    return (
        "https://www.fao.org/media/docs/worldfoodsituationlibraries/"
        f"default-document-library/food_price_indices_data_csv_{mon}.csv"
    )


def _xlsx_url(dt: date) -> str:
    ym = dt.strftime("%Y-%m")
    return (
        "https://www.fao.org/media/docs/worldfoodsituationlibraries/"
        f"default-document-library/ffpi-data-{ym}.xlsx"
    )


def _try_months(url_fn, attempts: int = 3) -> bytes:
    """Try url_fn(date) for current month, then step back one month at a time."""
    today = date.today()
    for i in range(attempts):
        # step back by ~30 days per attempt
        dt = today - timedelta(days=30 * i)
        # normalise to first of month to avoid day-of-month edge cases
        dt = dt.replace(day=1)
        url = url_fn(dt)
        try:
            resp = requests.get(url, headers=_HEADERS, timeout=30)
            if resp.status_code == 200:
                log.info(f"FAO: fetched {url}")
                return resp.content
            log.debug(f"FAO: {resp.status_code} for {url}")
        except Exception as e:
            log.debug(f"FAO: error fetching {url}: {e}")
    raise RuntimeError("FAO: could not fetch data after trying recent months")


def _load_nominal() -> pd.DataFrame:
    """Return DataFrame with columns: date (datetime), fpi, cereals, oils, dairy, meat, sugar."""
    global _nominal_cache
    if _nominal_cache is not None:
        return _nominal_cache

    raw = _try_months(_csv_url)
    # First two rows are title/base-period notes; row 3 is headers
    df = pd.read_csv(io.BytesIO(raw), skiprows=2)
    df = df.rename(columns=lambda c: c.strip())

    # Keep only known columns
    keep = {"Date": "date"} | {k: v for k, v in NOMINAL_COLS.items() if k in df.columns}
    df = df[list(keep.keys())].rename(columns=keep)
    df = df.dropna(subset=["date"])
    df["date"] = pd.to_datetime(df["date"], format="%Y-%m")

    # Coerce all value columns to numeric
    for col in NOMINAL_COLS.values():
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.sort_values("date").reset_index(drop=True)
    _nominal_cache = df
    return df


# Mapping from Excel column names (Indices_Monthly_Real sheet) → series_id slugs
REAL_COLS = {
    "Food Price Index":    "real_fpi",
    "Meat Price Index":    "real_meat",
    "Dairy Price Index":   "real_dairy",
    "Cereals Price Index": "real_cereals",
    "Oils Price Index":    "real_oils",
    "Sugar Price Index":   "real_sugar",
}


def _load_real() -> pd.DataFrame:
    """
    Return DataFrame with columns: date, real_fpi, real_meat, real_dairy,
    real_cereals, real_oils, real_sugar.

    Reads from the 'Indices_Monthly_Real' sheet of the monthly Excel file.
    Header structure: rows 0-1 are title/base-period notes, row 2 is column names,
    row 3 is blank, data from row 4 onwards. Date column is labelled 'Month'.
    """
    global _real_cache
    if _real_cache is not None:
        return _real_cache

    raw = _try_months(_xlsx_url)
    xl = pd.ExcelFile(io.BytesIO(raw))

    sheet = "Indices_Monthly_Real"
    if sheet not in xl.sheet_names:
        # Fall back to first sheet if structure changes
        sheet = xl.sheet_names[0]
        log.warning("FAO Excel: 'Indices_Monthly_Real' not found; using '%s'", sheet)

    df = xl.parse(sheet, header=2)   # row index 2 (0-based) is the header row
    df = df.rename(columns=lambda c: str(c).strip())

    # Date column is labelled "Month"
    date_col = next((c for c in df.columns if c.lower() in ("month", "date")), None)
    if date_col is None:
        log.warning("FAO Excel real: no date column found; columns: %s", list(df.columns))
        return pd.DataFrame()

    df = df.rename(columns={date_col: "date"})
    df = df.dropna(subset=["date"])
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"])

    rename = {k: v for k, v in REAL_COLS.items() if k in df.columns}
    keep = ["date"] + list(rename.keys())
    df = df[[c for c in keep if c in df.columns]].rename(columns=rename)

    for col in df.columns:
        if col != "date":
            df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df.sort_values("date").reset_index(drop=True)
    _real_cache = df
    return df


def fetch_nominal(series_id: str) -> list[tuple[str, float]]:
    """
    Return (YYYY-MM-DD, value) pairs for the given nominal series_id.
    series_id must be one of: fpi, cereals, oils, dairy, meat, sugar.
    """
    df = _load_nominal()
    if series_id not in df.columns:
        log.warning("FAO nominal: series '%s' not in data; available: %s", series_id, list(df.columns))
        return []
    sub = df[["date", series_id]].dropna()
    return [(row["date"].strftime("%Y-%m-%d"), round(row[series_id], 2)) for _, row in sub.iterrows()]


def fetch_real(series_id: str) -> list[tuple[str, float]]:
    """
    Return (YYYY-MM-DD, value) pairs for the given real series_id.
    series_id must be one of: real_fpi (and real sub-indices if present in Excel).
    """
    df = _load_real()
    if df.empty or series_id not in df.columns:
        log.warning("FAO real: series '%s' not found; available: %s", series_id, list(df.columns) if not df.empty else [])
        return []
    sub = df[["date", series_id]].dropna()
    return [(row["date"].strftime("%Y-%m-%d"), round(row[series_id], 2)) for _, row in sub.iterrows()]
