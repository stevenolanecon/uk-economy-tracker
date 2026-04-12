"""
Polls the BoE latest yield curve ZIP to find what time today's data becomes available.

Run this once each morning (e.g. 07:00) and leave it running. It checks every 5 minutes
and logs when the date in the ZIP advances to today. After 3 days of data, the typical
release window will be clear.

Usage:
    python3 scripts/poll_boe_release.py
"""

import io
import logging
import time
import zipfile
from datetime import date, datetime

import openpyxl
import requests

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)

_URL = (
    "https://www.bankofengland.co.uk/-/media/boe/files/statistics/"
    "yield-curves/latest-yield-curve-data.zip"
)
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    )
}
_POLL_INTERVAL = 5 * 60  # seconds
_LOG_FILE = "data/boe_release_times.log"


def latest_date_in_zip() -> date | None:
    """Download the BoE ZIP and return the most recent date in the nominal spot sheet."""
    resp = requests.get(_URL, headers=_HEADERS, timeout=30)
    resp.raise_for_status()
    with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
        names = zf.namelist()
        # Nominal curve file contains "nominal" in name
        nominal = next((n for n in names if "nominal" in n.lower()), None)
        if nominal is None:
            log.warning("No nominal file found in ZIP: %s", names)
            return None
        with zf.open(nominal) as f:
            wb = openpyxl.load_workbook(f, read_only=True, data_only=True)
            # Sheet 4 is the spot curve
            sheet = wb.worksheets[3]
            last_date = None
            for row in sheet.iter_rows(min_row=2, max_col=1, values_only=True):
                val = row[0]
                if isinstance(val, datetime):
                    last_date = val.date()
                elif isinstance(val, date):
                    last_date = val
            return last_date


def main():
    today = date.today()
    log.info("Starting BoE release time poll — looking for date %s", today)
    log.info("Polling every %d minutes. Ctrl-C to stop.", _POLL_INTERVAL // 60)

    with open(_LOG_FILE, "a") as fh:
        fh.write(f"\n--- Poll session started {datetime.now().isoformat()} ---\n")

    while True:
        try:
            latest = latest_date_in_zip()
            msg = f"Latest date in ZIP: {latest}"
            log.info(msg)
            with open(_LOG_FILE, "a") as fh:
                fh.write(f"{datetime.now().isoformat()}  {msg}\n")

            if latest == today:
                found_msg = f"TODAY'S DATA NOW AVAILABLE — released at {datetime.now().strftime('%H:%M:%S')}"
                log.info(found_msg)
                with open(_LOG_FILE, "a") as fh:
                    fh.write(f"{datetime.now().isoformat()}  {found_msg}\n")
                break
        except Exception as exc:
            log.warning("Poll failed: %s", exc)

        time.sleep(_POLL_INTERVAL)


if __name__ == "__main__":
    main()
