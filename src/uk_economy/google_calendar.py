"""
Sync ONS next release dates to Google Calendar.

Setup (one-time):
  1. Go to https://console.cloud.google.com/
  2. Create a project (or select an existing one)
  3. Enable the Google Calendar API
  4. Go to APIs & Services → Credentials → Create Credentials → OAuth client ID
  5. Application type: Desktop app
  6. Download the JSON and save it as:  data/google_credentials.json
  7. Run:  python scripts/sync_calendar.py
     (a browser window will open for consent — approve it)
  8. A token is saved to data/google_token.json for future runs.

Subsequent runs:
  python scripts/sync_calendar.py
  (no browser needed — token auto-refreshes)
"""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

import pandas as pd
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from .db import DB_PATH
from .registry import REGISTRY

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/calendar.events"]

DATA_DIR   = DB_PATH.parent
CREDS_FILE = DATA_DIR / "google_credentials.json"
TOKEN_FILE = DATA_DIR / "google_token.json"


# ── Auth ───────────────────────────────────────────────────────────────────────

def _get_credentials() -> Credentials:
    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)

    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CREDS_FILE.exists():
                raise FileNotFoundError(
                    f"Google credentials file not found at {CREDS_FILE}.\n"
                    "See the setup instructions at the top of google_calendar.py"
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(CREDS_FILE), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_FILE.write_text(creds.to_json())

    return creds


# ── Data ───────────────────────────────────────────────────────────────────────

def _load_releases() -> list[dict]:
    """
    Read next_release_date from DB and group by (keyword, date) so we create
    one calendar event per release, not one per series.
    Returns list of dicts: {summary, date_iso, description, bulletin_url}
    """
    con = sqlite3.connect(DB_PATH)
    df = pd.read_sql(
        "SELECT code, name, next_release_date FROM series WHERE next_release_date IS NOT NULL",
        con,
    )
    con.close()

    groups: dict[tuple, dict] = {}
    for _, row in df.iterrows():
        cfg = REGISTRY.get(row["code"])
        if not cfg or not cfg.release_keywords:
            continue
        key = (cfg.release_keywords, row["next_release_date"])
        if key not in groups:
            groups[key] = {
                "keyword":     cfg.release_keywords,
                "date_iso":    row["next_release_date"],
                "series":      [],
                "bulletin_url": cfg.bulletin_url or "",
            }
        groups[key]["series"].append(row["name"])

    releases = []
    for g in groups.values():
        series_list = "\n".join(f"• {n}" for n in sorted(set(g["series"])))
        description = f"ONS data release\n\nSeries:\n{series_list}"
        if g["bulletin_url"]:
            description += f"\n\nBulletin: {g['bulletin_url']}"
        releases.append({
            "summary":     f"ONS: {g['keyword'].title()}",
            "date_iso":    g["date_iso"],
            "description": description,
        })

    return releases


# ── Calendar helpers ───────────────────────────────────────────────────────────

def _event_exists(service, calendar_id: str, summary: str, date_iso: str) -> bool:
    """Return True if an event with this exact summary already exists on this date."""
    result = service.events().list(
        calendarId=calendar_id,
        timeMin=f"{date_iso}T00:00:00Z",
        timeMax=f"{date_iso}T23:59:59Z",
        q=summary,
        singleEvents=True,
    ).execute()
    # q is a broad search; check for exact summary match
    return any(e.get("summary") == summary for e in result.get("items", []))


# ── Public API ─────────────────────────────────────────────────────────────────

def sync(calendar_id: str = "primary") -> tuple[int, int]:
    """
    Sync ONS next release dates to Google Calendar.
    Returns (n_created, n_skipped).
    """
    creds = _get_credentials()
    service = build("calendar", "v3", credentials=creds)

    releases = _load_releases()
    if not releases:
        log.warning("No release dates found in DB — run the pipeline first.")
        return 0, 0

    created = skipped = 0
    for rel in releases:
        try:
            if _event_exists(service, calendar_id, rel["summary"], rel["date_iso"]):
                log.info(f"Already exists: {rel['summary']} on {rel['date_iso']}")
                skipped += 1
                continue

            event = {
                "summary":     rel["summary"],
                "description": rel["description"],
                "start":       {"date": rel["date_iso"]},
                "end":         {"date": rel["date_iso"]},
                "reminders":   {"useDefault": True},
            }
            service.events().insert(calendarId=calendar_id, body=event).execute()
            log.info(f"Created: {rel['summary']} on {rel['date_iso']}")
            created += 1

        except HttpError as e:
            log.error(f"Failed to create '{rel['summary']}': {e}")

    return created, skipped
