"""
Per-series fetch health and staleness.

- record(results): after each pipeline run, update data/series_health.json
  with each series' last success, consecutive failures and last error.
- is_stale(): whether a series' latest observation is older than normal for
  its frequency (allowing for typical publication lags).
- notify_problems(): macOS notification when series newly start failing
  repeatedly, or when a run has an unusually high failure rate.
"""

from __future__ import annotations

import json
import logging
import subprocess
from datetime import date, datetime

from .db import DATA_DIR

log = logging.getLogger(__name__)

HEALTH_FILE = DATA_DIR / "series_health.json"

# A series is "failing" after this many consecutive failed runs (2 runs ≈ 1 day).
FAILING_AFTER = 2
# Alert if more than this share of a run's series fail.
RUN_FAILURE_SHARE = 0.25

# Max age (days) of the latest observation, measured from the START of its
# period, before a series counts as out of date. Generous enough to cover
# normal publication lags (e.g. ONS labour market data is ~3.5 months behind
# just before a release; quarterly GDP ~7 months).
STALE_AFTER_DAYS = {"D": 10, "W": 21, "M": 140, "Q": 250, "A": 550}


# ── Fetch health ────────────────────────────────────────────────────────────────

def load() -> dict:
    try:
        return json.loads(HEALTH_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def record(results, is_retry: bool = False) -> list[str]:
    """
    Update health from a list of pipeline RunResults. Returns the codes that
    have just reached FAILING_AFTER consecutive failures (newly broken).
    A run where every series failed is not recorded (almost always the Mac
    being offline, not a collector problem). With is_retry=True (a same-run
    retry of failed series), a failure doesn't count again; a success resets.
    """
    if not results:
        return []
    if all(r.error for r in results):
        log.warning("Health: every series failed this run — likely offline; not recording")
        return []

    health = load()
    now = datetime.now().isoformat(timespec="seconds")
    newly_failing = []
    for r in results:
        h = health.setdefault(r.code, {"consecutive_failures": 0})
        h["last_attempt"] = now
        if r.error and is_retry:
            h["last_error"] = str(r.error)[:300]
        elif r.error:
            h["consecutive_failures"] = h.get("consecutive_failures", 0) + 1
            h["last_error"] = str(r.error)[:300]
            h.setdefault("failing_since", now)
            if h["consecutive_failures"] == FAILING_AFTER:
                newly_failing.append(r.code)
        else:
            h["consecutive_failures"] = 0
            h["last_success"] = now
            h.pop("last_error", None)
            h.pop("failing_since", None)

    HEALTH_FILE.write_text(json.dumps(health, indent=1, sort_keys=True))
    return newly_failing


def is_failing(entry: dict | None) -> bool:
    return bool(entry) and entry.get("consecutive_failures", 0) >= FAILING_AFTER


# ── Staleness ───────────────────────────────────────────────────────────────────

def _period_start(obs_date: date, frequency: str) -> date:
    if frequency == "M":
        return obs_date.replace(day=1)
    if frequency == "Q":
        return date(obs_date.year, 3 * ((obs_date.month - 1) // 3) + 1, 1)
    if frequency == "A":
        return date(obs_date.year, 1, 1)
    return obs_date


def is_stale(obs_date: date, frequency: str, today: date | None = None) -> bool:
    limit = STALE_AFTER_DAYS.get(frequency)
    if limit is None:
        return False
    today = today or date.today()
    return (today - _period_start(obs_date, frequency)).days > limit


# ── Alerts ──────────────────────────────────────────────────────────────────────

def _notify(title: str, message: str) -> None:
    t = title.replace('"', '\\"')
    m = message.replace('"', '\\"')
    subprocess.run(
        ["osascript", "-e", f'display notification "{m}" with title "{t}" sound name "Basso"'],
        check=False,
    )


def notify_problems(results, newly_failing: list[str]) -> None:
    """Send at most one macOS notification summarising new problems."""
    if not results or all(r.error for r in results):
        return
    n_failed = sum(1 for r in results if r.error)
    lines = []
    if newly_failing:
        shown = ", ".join(newly_failing[:4]) + (f" +{len(newly_failing) - 4} more" if len(newly_failing) > 4 else "")
        lines.append(f"Failing {FAILING_AFTER} runs in a row: {shown}")
    if len(results) >= 10 and n_failed / len(results) > RUN_FAILURE_SHARE:
        lines.append(f"{n_failed} of {len(results)} series failed this run")
    if not lines:
        return
    msg = ". ".join(lines) + ". See data/pipeline_err.log."
    log.warning(f"Health alert: {msg}")
    _notify("UK Economy Tracker: collectors failing", msg)
