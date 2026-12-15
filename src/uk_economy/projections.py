"""
Projections loader for OBR (EFO) and BoE (MPR) forecasts.

Downloads and caches the latest zip files from each institution and extracts
key macroeconomic projections: CPI, GDP growth, unemployment.

Caches zip files in data/projections/. Re-downloads if >60 days old or missing.
"""

from __future__ import annotations

import io
import logging
import re
import zipfile
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

from .db import DATA_DIR

log = logging.getLogger(__name__)

PROJ_DIR = DATA_DIR / "projections"
CACHE_DAYS = 60

_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; uk-economy-tracker/1.0)"}


# ── Download helpers ────────────────────────────────────────────────────────────

def _is_stale(path: Path) -> bool:
    if not path.exists():
        return True
    age = (date.today() - date.fromtimestamp(path.stat().st_mtime)).days
    return age > CACHE_DAYS


def _download(url: str, dest: Path) -> Path:
    log.info(f"Downloading {url}")
    resp = requests.get(url, headers=_HEADERS, timeout=60)
    resp.raise_for_status()
    PROJ_DIR.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(resp.content)
    return dest


def _get_obr_zip() -> Path:
    dest = PROJ_DIR / "obr_efo_latest.zip"
    if not _is_stale(dest):
        return dest
    # Scrape obr.uk/data/ to find the current EFO zip URL
    resp = requests.get("https://obr.uk/data/", headers=_HEADERS, timeout=15)
    resp.raise_for_status()
    m = re.search(
        r'href="(https://obr\.uk/download/[^"]*economic-and-fiscal-outlook[^"]*zip[^"]*)"',
        resp.text, re.IGNORECASE
    )
    if not m:
        raise RuntimeError("Could not find OBR EFO zip URL on obr.uk/data/")
    return _download(m.group(1), dest)


_MPR_MONTHS = ("february", "may", "august", "november")


def _recent_mpr_pages(n: int = 6) -> list[tuple[str, int]]:
    """(month, year) of the n most recent possible MPR months, newest first."""
    today = date.today()
    out = []
    for year in (today.year, today.year - 1, today.year - 2):
        for i in reversed(range(4)):
            month_num = 3 * i + 2           # Feb=2, May=5, Aug=8, Nov=11
            if (year, month_num) <= (today.year, today.month):
                out.append((_MPR_MONTHS[i], year))
    return out[:n]


def _find_boe_zip_url() -> str:
    """
    The generic MPR landing page no longer links to the data zip (its report
    list is rendered client-side), so probe the dated report pages, e.g.
    /monetary-policy-report/2026/november-2026, newest first, and take the
    first one that links a "charts…zip" for that report.
    """
    for month, year in _recent_mpr_pages():
        page = f"https://www.bankofengland.co.uk/monetary-policy-report/{year}/{month}-{year}"
        try:
            resp = requests.get(page, headers=_HEADERS, timeout=20)
        except requests.RequestException as e:
            log.debug(f"BoE MPR: error fetching {page}: {e}")
            continue
        if resp.status_code != 200:
            continue
        m = re.search(
            rf'href="((?:https://www\.bankofengland\.co\.uk)?/[^"]*mpr-{month}-{year}[^"]*charts[^"]*\.zip)"',
            resp.text, re.IGNORECASE,
        )
        if m:
            url = m.group(1)
            return url if url.startswith("http") else "https://www.bankofengland.co.uk" + url
    raise RuntimeError("Could not find BoE MPR zip URL on recent dated MPR pages")


def _get_boe_zip() -> Path:
    dest = PROJ_DIR / "boe_mpr_latest.zip"
    if not _is_stale(dest):
        return dest
    return _download(_find_boe_zip_url(), dest)


# ── OBR parser ──────────────────────────────────────────────────────────────────

def _parse_obr(zip_path: Path) -> dict:
    """
    Returns OBR forecasts:
        {
          "source": "OBR",
          "report": "March 2026 EFO",
          "cpi": {"2025-26": 3.4, "2026-27": 2.0, ...},          # fiscal years
          "gdp": {"2025": 1.4, "2026": 1.1, ...},                 # calendar years, % growth
          "unemployment": {"2025 Q4": 5.1, "2026 Q4": 5.3, ...},  # Q4 values
        }
    """
    result: dict = {"source": "OBR"}

    # Infer report name from filename
    m = re.search(r"((?:march|october|november)\W+\d{4})", str(zip_path.stem), re.IGNORECASE)
    result["report"] = m.group(1).title() + " EFO" if m else "Latest EFO"

    with zipfile.ZipFile(zip_path) as z:
        econ_file = next(n for n in z.namelist() if "economy" in n.lower() and n.endswith(".xlsx"))
        # Infer report name from the economy filename, e.g. "efo-march-2026-..."
        m2 = re.search(r"efo-(\w+-\d{4})", econ_file, re.IGNORECASE)
        if m2:
            result["report"] = m2.group(1).replace("-", " ").title() + " EFO"
        with z.open(econ_file) as f:
            content = f.read()

    # --- CPI (sheet 1.7, col 4 = CPI, fiscal year rows) ---
    df17 = pd.read_excel(io.BytesIO(content), sheet_name="1.7", header=None)
    fy_mask = df17.iloc[:, 1].astype(str).str.match(r"^\d{4}-\d{2}$", na=False)
    fy_rows = df17[fy_mask]
    cpi = {}
    for _, row in fy_rows.iterrows():
        fy = str(row.iloc[1])
        val = pd.to_numeric(row.iloc[4], errors="coerce")
        if pd.notna(val):
            cpi[fy] = round(float(val), 1)
    result["cpi"] = cpi

    # --- GDP growth (sheet 1.1, calendar year, calculate from levels) ---
    df11 = pd.read_excel(io.BytesIO(content), sheet_name="1.1", header=None)
    headers11 = df11.iloc[2].tolist()
    real_gdp_col = next((i for i, h in enumerate(headers11) if "Real GDP" in str(h)), None)
    if real_gdp_col:
        yr_mask = df11.iloc[:, 1].astype(str).str.match(r"^\d{4}$", na=False)
        yr_rows = df11[yr_mask][[1, real_gdp_col]].copy()
        yr_rows.columns = ["year", "level"]
        yr_rows["level"] = pd.to_numeric(yr_rows["level"], errors="coerce")
        yr_rows["growth"] = yr_rows["level"].pct_change() * 100
        gdp = {}
        for _, row in yr_rows.iterrows():
            try:
                yr = int(row["year"])
            except (ValueError, TypeError):
                continue
            if pd.notna(row["growth"]):
                gdp[str(yr)] = round(float(row["growth"]), 1)
        result["gdp"] = gdp

    # --- Unemployment Q4 (sheet 1.6, col 6 = unemployment rate) ---
    df16 = pd.read_excel(io.BytesIO(content), sheet_name="1.6", header=None)
    q4_mask = df16.iloc[:, 1].astype(str).str.match(r"^\d{4}Q4$", na=False)
    q4_rows = df16[q4_mask]
    unemp = {}
    for _, row in q4_rows.iterrows():
        label = str(row.iloc[1])[:4]  # "2026"
        val = pd.to_numeric(row.iloc[6], errors="coerce")
        if pd.notna(val):
            unemp[label] = round(float(val), 1)
    result["unemployment"] = unemp

    return result


# ── BoE parser ──────────────────────────────────────────────────────────────────

def _parse_boe(zip_path: Path) -> dict:
    """
    Returns BoE forecasts:
        {
          "source": "BoE",
          "report": "February 2026 MPR",
          "cpi": {"2026 Q2": 2.1, "2026 Q3": 2.0, ...},
          "gdp": {"2026 Q2": 0.8, ...},
          "unemployment": {"2025": 5.1, "2026": 5.3, ...},   # Q4 annual
        }
    """
    result: dict = {"source": "BoE"}

    with zipfile.ZipFile(zip_path) as z:
        # Since Nov 2026 the zip also has "Projections Databank CSV - …csv";
        # we need the Excel workbook.
        db_file = next(n for n in z.namelist()
                       if "Projections Databank" in n and n.lower().endswith((".xlsx", ".xlsm", ".xls")))
        m = re.search(r"((?:February|May|August|November)\s+\d{4})", db_file)
        result["report"] = m.group(1) + " MPR" if m else "Latest MPR"

        with z.open(db_file) as f:
            content = f.read()

    def _latest_row(sheet: str) -> pd.Series:
        df = pd.read_excel(io.BytesIO(content), sheet_name=sheet, header=None)
        data_rows = df.iloc[5:].dropna(how="all")
        return data_rows.iloc[-1]

    def _headers(sheet: str) -> list:
        df = pd.read_excel(io.BytesIO(content), sheet_name=sheet, header=None)
        return df.iloc[4].tolist()

    # --- CPI quarterly ---
    cpi_headers = _headers("1. CPI inflation")
    cpi_row = _latest_row("1. CPI inflation")
    cpi = {}
    for i, h in enumerate(cpi_headers[1:], 1):
        if pd.notna(h) and re.match(r"\d{4} Q\d", str(h)):
            val = pd.to_numeric(cpi_row.iloc[i], errors="coerce")
            if pd.notna(val):
                cpi[str(h)] = round(float(val), 1)
    result["cpi"] = cpi

    # --- GDP quarterly ---
    gdp_headers = _headers("2. GDP growth")
    gdp_row = _latest_row("2. GDP growth")
    gdp = {}
    for i, h in enumerate(gdp_headers[1:], 1):
        if pd.notna(h) and re.match(r"\d{4} Q\d", str(h)):
            val = pd.to_numeric(gdp_row.iloc[i], errors="coerce")
            if pd.notna(val):
                gdp[str(h)] = round(float(val), 1)
    result["gdp"] = gdp

    # --- Unemployment annual (Q4) ---
    unemp_headers = _headers("28. Unemployment rate (Q4)")
    unemp_row = _latest_row("28. Unemployment rate (Q4)")
    unemp = {}
    for i, h in enumerate(unemp_headers[1:], 1):
        if pd.notna(h):
            try:
                yr = str(int(float(h)))
                val = pd.to_numeric(unemp_row.iloc[i], errors="coerce")
                if pd.notna(val):
                    unemp[yr] = round(float(val), 1)
            except (ValueError, TypeError):
                pass
    result["unemployment"] = unemp

    return result


# ── Annual aggregators ──────────────────────────────────────────────────────────

def _quarterly_to_annual(quarterly: dict[str, float]) -> dict[str, float]:
    """Average quarterly values to annual. Keys like '2026 Q2' → '2026'."""
    by_year: dict[str, list[float]] = {}
    for k, v in quarterly.items():
        m = re.match(r"(\d{4}) Q\d", k)
        if m:
            by_year.setdefault(m.group(1), []).append(v)
    return {yr: round(sum(vals) / len(vals), 1) for yr, vals in by_year.items() if vals}


# ── Public API ──────────────────────────────────────────────────────────────────

def _refresh_or_cached(getter, cached: Path, label: str) -> Path:
    """Try to download a fresh zip; if that fails, fall back to the cached copy."""
    try:
        return getter()
    except Exception as e:
        if cached.exists():
            log.warning(f"{label} zip refresh failed ({e}); using cached copy")
            return cached
        raise


def load_projections() -> tuple[dict, dict] | tuple[None, None]:
    """
    Returns (obr_data, boe_data) dicts, or (None, None) on failure.
    Downloads and caches zip files as needed.
    """
    obr, boe = None, None

    try:
        # Use cached zip if available, else download
        obr_zip = PROJ_DIR / "obr_efo_latest.zip"
        if _is_stale(obr_zip):
            obr_zip = _refresh_or_cached(_get_obr_zip, obr_zip, "OBR")
        else:
            log.info("OBR zip: using cached copy")
        obr = _parse_obr(obr_zip)
        log.info(f"OBR projections loaded: {obr['report']}")
    except Exception as e:
        log.warning(f"OBR projections failed: {e}")

    try:
        boe_zip = PROJ_DIR / "boe_mpr_latest.zip"
        if _is_stale(boe_zip):
            boe_zip = _refresh_or_cached(_get_boe_zip, boe_zip, "BoE")
        else:
            log.info("BoE zip: using cached copy")
        boe = _parse_boe(boe_zip)
        log.info(f"BoE projections loaded: {boe['report']}")
    except Exception as e:
        log.warning(f"BoE projections failed: {e}")

    return obr, boe
