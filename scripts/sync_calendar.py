#!/usr/bin/env python3
"""
Sync ONS next release dates to Google Calendar.

Usage:
  python scripts/sync_calendar.py                  # adds to primary calendar
  python scripts/sync_calendar.py <calendar-id>    # adds to a specific calendar

To find a calendar ID other than 'primary':
  Go to Google Calendar → Settings → (select calendar) → Integrate calendar
  Copy the Calendar ID (looks like: abc123@group.calendar.google.com)
"""

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from uk_economy.google_calendar import sync

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(message)s",
    datefmt="%H:%M:%S",
)

calendar_id = sys.argv[1] if len(sys.argv) > 1 else "primary"
print(f"Syncing to calendar: {calendar_id}\n")

created, skipped = sync(calendar_id)
print(f"\nDone — {created} event(s) created, {skipped} already existed.")
