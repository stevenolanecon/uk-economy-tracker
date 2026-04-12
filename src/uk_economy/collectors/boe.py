"""Bank of England IADB CSV collector.

Endpoint:
  https://www.bankofengland.co.uk/boeapps/iadb/fromshowcolumns.asp
  ?csv.x=yes&Datefrom=01/Jan/1975&Dateto=now&SeriesCodes={code}&CSVF=TN&UsingCodes=Y

Response: CSV with DATE and series code columns.
Date format: "03 Jan 2023" (daily for some series, monthly for others).

Notes:
- Requires a browser User-Agent header (returns 403 without one).
- Bank Rate (IUDBEDR) is published daily. When daily=True in the registry,
  observations are resampled to month-end (last value per calendar month).
"""

import io
import logging

import pandas as pd
import requests

log = logging.getLogger(__name__)

BASE = "https://www.bankofengland.co.uk/boeapps/iadb/fromshowcolumns.asp"
TIMEOUT = 30
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}


def fetch(
    series_code: str,
    from_date: str = "01/Jan/1975",
    daily: bool = False,
) -> list[tuple[str, float]]:
    """
    Fetch all available observations for a BoE IADB series.

    series_code: BoE IADB series code, e.g. "IUDBEDR"
    daily: if True, resample to monthly (last value per month)

    Returns list of (date_str, value) tuples where date_str is YYYY-MM-DD.
    """
    params = {
        "csv.x": "yes",
        "Datefrom": from_date,
        "Dateto": "now",
        "SeriesCodes": series_code,
        "CSVF": "TN",
        "UsingCodes": "Y",
    }
    log.debug(f"GET BoE IADB series={series_code}")

    r = requests.get(BASE, params=params, timeout=TIMEOUT, headers=HEADERS)
    r.raise_for_status()

    if len(r.text.strip()) < 10:
        raise ValueError(f"BoE returned empty response for series: {series_code}")

    df = pd.read_csv(
        io.StringIO(r.text),
        header=0,
        na_values=["", ".", "N/A", "n/a"],
    )

    if df.shape[1] < 2:
        raise ValueError(f"Unexpected BoE CSV format for series: {series_code}")

    date_col = df.columns[0]
    value_col = df.columns[1]

    df[date_col] = pd.to_datetime(df[date_col], dayfirst=True, errors="coerce")
    df = df.dropna(subset=[date_col, value_col])
    df[value_col] = pd.to_numeric(df[value_col], errors="coerce")
    df = df.dropna(subset=[value_col])

    if daily:
        # Resample to monthly: take last observed value per calendar month
        df = df.set_index(date_col)
        df = df.resample("ME")[value_col].last().dropna().reset_index()
        # ME gives month-end dates; normalise to first of month for consistency
        df[date_col] = df[date_col].values.astype("datetime64[M]").astype("datetime64[D]")

    results: list[tuple[str, float]] = []
    for _, row in df.iterrows():
        date_str = pd.Timestamp(row[date_col]).strftime("%Y-%m-%d")
        results.append((date_str, float(row[value_col])))

    return sorted(results, key=lambda x: x[0])
