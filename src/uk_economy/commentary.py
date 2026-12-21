"""
AI commentary generator for the UK Economy dashboard.

Generates 2-3 sentence commentary for each dashboard section using Claude.
Commentary is only regenerated when the underlying data changes, identified
by a hash of the latest values for all series in that section.

Requires ANTHROPIC_API_KEY environment variable.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import sqlite3
from datetime import date

import pandas as pd

from .db import DB_PATH
from .registry import REGISTRY
from .report import GROUPS

log = logging.getLogger(__name__)

MODEL = "claude-sonnet-4-6"

SYSTEM_PROMPT = """\
You are an economic analyst writing concise commentary for a UK macroeconomic dashboard.
Your commentary is displayed directly below each data section.

Rules:
- Write exactly 2-3 sentences.
- Be analytical, not just descriptive — note what the data means, not just what it shows.
- Flag any notable trends, divergences, or risks where relevant.
- Write in plain English suitable for a policy or business audience.
- Do not use bullet points or headers.
- Do not start with "The data shows" or similar filler phrases.
- Today's date is {today}.
"""


def _load_section_data(con: sqlite3.Connection, codes: list[str]) -> list[dict]:
    """Return latest obs + metadata for each series code in the section."""
    rows = []
    for code in codes:
        cfg = REGISTRY.get(code)
        if not cfg:
            continue
        try:
            series_row = pd.read_sql(
                f"SELECT id, units, sa_flag FROM series WHERE code='{code}'", con
            )
            if series_row.empty:
                continue
            sid = int(series_row.iloc[0]["id"])
            obs = pd.read_sql(
                f"""SELECT date, value FROM observations WHERE series_id={sid}
                    ORDER BY date DESC, vintage_date DESC LIMIT 2""",
                con,
            )
            if obs.empty:
                continue
            latest = obs.iloc[0]
            prev   = obs.iloc[1] if len(obs) > 1 else None
            change = round(latest["value"] - prev["value"], 3) if prev is not None else None
            rows.append({
                "name":   cfg.name,
                "value":  round(latest["value"], 2),
                "units":  cfg.units,
                "date":   latest["date"],
                "change": change,
            })
        except Exception as e:
            log.debug(f"commentary: skipping {code}: {e}")
    return rows


def _make_hash(data: list[dict]) -> str:
    """SHA-256 of the serialised section data."""
    serialised = json.dumps(data, sort_keys=True, default=str)
    return hashlib.sha256(serialised.encode()).hexdigest()


def _get_meta(con: sqlite3.Connection, key: str) -> str | None:
    row = con.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def _set_meta(con: sqlite3.Connection, key: str, value: str) -> None:
    today = date.today().isoformat()
    con.execute(
        "INSERT INTO metadata(key, value, updated_date) VALUES(?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_date=excluded.updated_date",
        (key, value, today),
    )
    con.commit()


def _call_claude(section: str, data: list[dict]) -> str:
    try:
        import anthropic
    except ImportError:
        raise RuntimeError("anthropic package not installed. Run: pip install anthropic")

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY environment variable not set")

    client = anthropic.Anthropic(api_key=api_key, timeout=120, max_retries=2)

    # Format the data into a readable summary for the prompt
    lines = [f"Section: {section}", ""]
    for row in data:
        chg = f", change: {row['change']:+.2f}" if row["change"] is not None else ""
        lines.append(f"- {row['name']}: {row['value']} {row['units']} ({row['date']}{chg})")

    user_msg = "\n".join(lines)

    response = client.messages.create(
        model=MODEL,
        max_tokens=256,
        system=SYSTEM_PROMPT.format(today=date.today().strftime("%-d %B %Y")),
        messages=[{"role": "user", "content": user_msg}],
    )
    return response.content[0].text.strip()


def _is_start_of_week() -> bool:
    """Return True if today is Monday (weekday 0)."""
    return date.today().weekday() == 0


def update_commentary(force: bool = False) -> dict[str, str]:
    """
    For each dashboard section, check if data has changed.
    Commentary is only regenerated on Mondays (or when force=True).
    If data is unchanged since the last run, the API is not called.
    Returns {section_name: commentary_text} for all sections.
    """
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        log.warning("ANTHROPIC_API_KEY not set — skipping commentary update")
        return _load_all_commentary()

    if not force and not _is_start_of_week():
        log.info("Commentary update skipped — not Monday")
        return _load_all_commentary()

    con = sqlite3.connect(DB_PATH)

    # Ensure metadata table exists
    con.execute(
        "CREATE TABLE IF NOT EXISTS metadata "
        "(key TEXT PRIMARY KEY, value TEXT, updated_date TEXT)"
    )
    con.commit()

    results: dict[str, str] = {}

    for section, codes in GROUPS.items():
        data = _load_section_data(con, codes)
        if not data:
            continue

        new_hash = _make_hash(data)
        hash_key = f"commentary_hash_{section}"
        text_key = f"commentary_{section}"

        stored_hash = _get_meta(con, hash_key)
        stored_text = _get_meta(con, text_key)

        if not force and stored_hash == new_hash and stored_text:
            log.info(f"Commentary unchanged: {section}")
            results[section] = stored_text
            continue

        log.info(f"Generating commentary for: {section}")
        try:
            text = _call_claude(section, data)
            _set_meta(con, text_key, text)
            _set_meta(con, hash_key, new_hash)
            results[section] = text
        except Exception as e:
            log.error(f"Commentary failed for {section}: {e}")
            if stored_text:
                results[section] = stored_text  # fall back to previous

    con.close()
    return results


_MARKET_NOTES_PROMPT = """\
You are an economic analyst summarising a UK economics publication for a dashboard.

Rules:
- Start with a single sentence capturing the main theme.
- Follow with exactly 4-5 concise bullet points covering the key economic points.
- Each bullet should be analytical — note implications, not just what happened.
- Be specific: include numbers, policy decisions, or named institutions where relevant.
- Write in plain English suitable for a policy or business audience.
- Do not include headers or bold text — just the opening sentence then the bullets.
- Today's date is {today}.
"""

# Registry of market note sources: key → (display_name, fetch_function_path, fallback_url)
_MARKET_NOTE_SOURCES = {
    "natwest":    ("NatWest Chief Economist",   "collectors.natwest",       "https://natwestchiefeconomist.newsweaver.com"),
    "kpmg":       ("KPMG UK Economic Outlook",  "collectors.kpmg",          "https://kpmg.com/uk/en/insights/economics/uk-economic-outlook.html"),
    "barclays":   ("Barclays Consumer Spend",   "collectors.barclays_spend","https://www.barclayscorporate.com/insights/industry-expertise/uk-consumer-spending-report/"),
    "niesr":      ("NIESR",                     "collectors.niesr",         "https://niesr.ac.uk"),
    "resolution": ("Resolution Foundation",     "collectors.resolution",    "https://www.resolutionfoundation.org"),
}


def _update_source_summary(key: str, force: bool = False) -> dict | None:
    """
    Generic summary updater. Fetches content, hashes it, calls Claude if changed,
    stores result in the metadata table. Returns the summary dict or None.
    """
    display_name, module_path, fallback_url = _MARKET_NOTE_SOURCES[key]

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        log.warning(f"ANTHROPIC_API_KEY not set — skipping {display_name} summary")
        return _load_source_summary(key)

    # Dynamic import of the collector's fetch function
    try:
        import importlib
        mod = importlib.import_module(f".{module_path}", package=__package__)
        content = mod.fetch()
    except Exception as e:
        log.error(f"{display_name}: fetch failed: {e}")
        return _load_source_summary(key)

    if not content:
        return _load_source_summary(key)

    content_hash = hashlib.sha256(content["text"].encode()).hexdigest()

    con = sqlite3.connect(DB_PATH)
    con.execute(
        "CREATE TABLE IF NOT EXISTS metadata "
        "(key TEXT PRIMARY KEY, value TEXT, updated_date TEXT)"
    )
    con.commit()

    stored_hash = _get_meta(con, f"mnote_{key}_hash")

    if not force and stored_hash == content_hash:
        log.info(f"{display_name}: unchanged, skipping summary")
        con.close()
        return _load_source_summary(key)

    log.info(f"{display_name}: new content, generating summary...")
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key, timeout=120, max_retries=2)
        # Truncate to ~12k chars to stay well within token limits
        text_input = content["text"][:12000]
        response = client.messages.create(
            model=MODEL,
            max_tokens=512,
            system=_MARKET_NOTES_PROMPT.format(today=date.today().strftime("%-d %B %Y")),
            messages=[{"role": "user", "content": text_input}],
        )
        summary = response.content[0].text.strip()
    except Exception as e:
        log.error(f"{display_name}: Claude call failed: {e}")
        con.close()
        return _load_source_summary(key)

    today_str = date.today().isoformat()
    _set_meta(con, f"mnote_{key}_hash",    content_hash)
    _set_meta(con, f"mnote_{key}_title",   content["title"])
    _set_meta(con, f"mnote_{key}_summary", summary)
    _set_meta(con, f"mnote_{key}_url",     content.get("url", fallback_url))
    _set_meta(con, f"mnote_{key}_date",    today_str)
    con.close()

    log.info(f"{display_name}: summary saved")
    return {"key": key, "display_name": display_name, "title": content["title"],
            "summary": summary, "url": content.get("url", fallback_url), "date": today_str}


def _load_source_summary(key: str) -> dict | None:
    """Load a stored market note summary from the DB."""
    display_name, _, fallback_url = _MARKET_NOTE_SOURCES[key]
    con = sqlite3.connect(DB_PATH)
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS metadata "
            "(key TEXT PRIMARY KEY, value TEXT, updated_date TEXT)"
        )
        db_keys = [f"mnote_{key}_title", f"mnote_{key}_summary",
                   f"mnote_{key}_url",   f"mnote_{key}_date"]
        rows = {
            row[0]: row[1]
            for row in con.execute(
                f"SELECT key, value FROM metadata WHERE key IN ({','.join('?'*len(db_keys))})",
                db_keys,
            ).fetchall()
        }
    except Exception:
        return None
    finally:
        con.close()

    if f"mnote_{key}_summary" not in rows:
        return None

    return {
        "key":          key,
        "display_name": display_name,
        "title":        rows.get(f"mnote_{key}_title", display_name),
        "summary":      rows[f"mnote_{key}_summary"],
        "url":          rows.get(f"mnote_{key}_url", fallback_url),
        "date":         rows.get(f"mnote_{key}_date", ""),
    }


def update_market_notes(force: bool = False) -> list[dict]:
    """Update summaries for all market note sources. Returns list of summary dicts."""
    results = []
    for key in _MARKET_NOTE_SOURCES:
        result = _update_source_summary(key, force=force)
        if result:
            results.append(result)
    return results


def load_all_market_notes() -> list[dict]:
    """Load all stored market note summaries from the DB."""
    results = []
    for key in _MARKET_NOTE_SOURCES:
        summary = _load_source_summary(key)
        if summary:
            results.append(summary)
    return results


_SPEECH_SUMMARY_PROMPT = """\
You are an economic analyst summarising a Bank of England speech for a dashboard.

Rules:
- Start with a single sentence identifying the speaker and the main economic argument.
- Follow with exactly 4-5 concise bullet points covering the key policy signals or economic points.
- Each bullet should be analytical — note implications for rates, inflation, or growth where relevant.
- Be specific: include numbers, forward guidance, or named risks where mentioned.
- Write in plain English suitable for a policy or business audience.
- Do not include headers or bold text — just the opening sentence then the bullets.
- Today's date is {today}.
"""


def _speech_key(url: str) -> str:
    """Return a short stable key for a speech URL."""
    return hashlib.sha256(url.encode()).hexdigest()[:12]


def _update_single_speech(meta: dict, force: bool = False) -> dict | None:
    """
    Fetch and summarise a single speech. meta must have keys: title, speaker, date, url.
    Returns a summary dict or None. Falls back to stored summary on fetch/API failure.
    """
    from .collectors.boe_speeches import fetch_speech_text

    url = meta["url"]
    key = _speech_key(url)

    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return _load_single_speech_summary(key, meta)

    text = fetch_speech_text(url)
    if not text:
        log.warning(f"Speech: no text fetched for {url}")
        return _load_single_speech_summary(key, meta)

    content_hash = hashlib.sha256(text.encode()).hexdigest()

    con = sqlite3.connect(DB_PATH)
    con.execute(
        "CREATE TABLE IF NOT EXISTS metadata "
        "(key TEXT PRIMARY KEY, value TEXT, updated_date TEXT)"
    )
    con.commit()

    stored_hash = _get_meta(con, f"speech_{key}_hash")
    if not force and stored_hash == content_hash:
        log.info(f"Speech unchanged, skipping summary: {meta['title'][:60]}")
        con.close()
        return _load_single_speech_summary(key, meta)

    log.info(f"Speech: generating summary for: {meta['title'][:60]}")
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key, timeout=120, max_retries=2)
        text_input = text[:12000]
        response = client.messages.create(
            model=MODEL,
            max_tokens=512,
            system=_SPEECH_SUMMARY_PROMPT.format(today=date.today().strftime("%-d %B %Y")),
            messages=[{"role": "user", "content": text_input}],
        )
        summary = response.content[0].text.strip()
    except Exception as e:
        log.error(f"Speech: Claude call failed for {url}: {e}")
        con.close()
        return _load_single_speech_summary(key, meta)

    today_str = date.today().isoformat()
    _set_meta(con, f"speech_{key}_hash",    content_hash)
    _set_meta(con, f"speech_{key}_summary", summary)
    _set_meta(con, f"speech_{key}_title",   meta["title"])
    _set_meta(con, f"speech_{key}_speaker", meta.get("speaker", ""))
    _set_meta(con, f"speech_{key}_date",    meta.get("date", today_str))
    _set_meta(con, f"speech_{key}_url",     url)
    con.close()

    return {
        "key": key, "title": meta["title"], "speaker": meta.get("speaker", ""),
        "date": meta.get("date", today_str), "url": url, "summary": summary,
    }


def _load_single_speech_summary(key: str, meta: dict | None = None) -> dict | None:
    """Load a stored speech summary from the DB by key."""
    con = sqlite3.connect(DB_PATH)
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS metadata "
            "(key TEXT PRIMARY KEY, value TEXT, updated_date TEXT)"
        )
        db_keys = [f"speech_{key}_summary", f"speech_{key}_title",
                   f"speech_{key}_speaker", f"speech_{key}_date", f"speech_{key}_url"]
        rows = {
            row[0]: row[1]
            for row in con.execute(
                f"SELECT key, value FROM metadata WHERE key IN ({','.join('?'*len(db_keys))})",
                db_keys,
            ).fetchall()
        }
    except Exception:
        return None
    finally:
        con.close()

    if f"speech_{key}_summary" not in rows:
        return None

    return {
        "key":     key,
        "title":   rows.get(f"speech_{key}_title",   meta["title"] if meta else ""),
        "speaker": rows.get(f"speech_{key}_speaker", meta.get("speaker", "") if meta else ""),
        "date":    rows.get(f"speech_{key}_date",    meta.get("date", "") if meta else ""),
        "url":     rows.get(f"speech_{key}_url",     meta.get("url", "") if meta else ""),
        "summary": rows[f"speech_{key}_summary"],
    }


def update_speech_summaries(force: bool = False) -> list[dict]:
    """
    Fetch the last 6 BoE speeches, generate AI summaries for any that are new
    or changed, and persist the ordered index to the DB.
    Returns a list of summary dicts (newest first).
    """
    from .collectors.boe_speeches import fetch_recent_speeches

    speeches_meta = fetch_recent_speeches(n=6)
    if not speeches_meta:
        log.warning("Speech update: no speeches fetched, loading stored data")
        return load_all_speech_summaries()

    # Persist the index (order + metadata) so we can reconstruct on load
    index_json = json.dumps(
        [{"key": _speech_key(m["url"]), "title": m["title"],
          "speaker": m.get("speaker", ""), "date": m.get("date", ""),
          "url": m["url"]}
         for m in speeches_meta]
    )
    con = sqlite3.connect(DB_PATH)
    con.execute(
        "CREATE TABLE IF NOT EXISTS metadata "
        "(key TEXT PRIMARY KEY, value TEXT, updated_date TEXT)"
    )
    con.commit()
    _set_meta(con, "speeches_index", index_json)
    con.close()

    results = []
    for meta in speeches_meta:
        result = _update_single_speech(meta, force=force)
        if result:
            results.append(result)

    return results


def load_all_speech_summaries() -> list[dict]:
    """
    Load all stored BoE speech summaries from the DB in index order.
    Returns a list of summary dicts (newest first).
    """
    con = sqlite3.connect(DB_PATH)
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS metadata "
            "(key TEXT PRIMARY KEY, value TEXT, updated_date TEXT)"
        )
        index_json = _get_meta(con, "speeches_index")
    except Exception:
        return []
    finally:
        con.close()

    if not index_json:
        return []

    try:
        index = json.loads(index_json)
    except Exception:
        return []

    results = []
    for entry in index:
        summary = _load_single_speech_summary(entry["key"], entry)
        if summary:
            results.append(summary)
    return results


# Legacy shims so existing pipeline call still works
def update_natwest_summary(force: bool = False) -> dict | None:
    return _update_source_summary("natwest", force=force)


def _load_all_commentary() -> dict[str, str]:
    """Load all stored commentary from DB without generating anything."""
    con = sqlite3.connect(DB_PATH)
    try:
        con.execute(
            "CREATE TABLE IF NOT EXISTS metadata "
            "(key TEXT PRIMARY KEY, value TEXT, updated_date TEXT)"
        )
        rows = con.execute(
            "SELECT key, value FROM metadata WHERE key LIKE 'commentary_%' "
            "AND key NOT LIKE 'commentary_hash_%'"
        ).fetchall()
        return {
            row[0].replace("commentary_", "", 1): row[1]
            for row in rows
        }
    except Exception:
        return {}
    finally:
        con.close()
