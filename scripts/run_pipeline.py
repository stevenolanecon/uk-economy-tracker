#!/usr/bin/env python3
"""
Run the UK economy data collection pipeline.

Usage:
  # All series
  python scripts/run_pipeline.py

  # Specific series only
  python scripts/run_pipeline.py ons_cpi boe_bank_rate

  # Full runs also publish dashboard.html to GitHub Pages (gh-pages branch);
  # set PUBLISH_DASHBOARD=0 to skip.

  # As launched by launchd (08:00, 12:00, on wake after a missed slot, and at login):
  python scripts/run_pipeline.py --scheduled
  #   - skips if a full run already succeeded since the latest 08:00/12:00 slot
  #   - waits up to 10 minutes for the network (the Mac may have just woken)
  #   - retries any failed series once, after checking the network is back
  #   - only marks the slot done if at most 25% of series failed

  # List available series
  python scripts/run_pipeline.py --list
"""

import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).parent.parent
# Allow running from repo root
sys.path.insert(0, str(ROOT / "src"))

from uk_economy import health
from uk_economy.pipeline import generate_dashboard, main, print_summary, run
from uk_economy.registry import REGISTRY

SLOT_HOURS = (8, 12)                       # keep in sync with the launchd plist
LAST_RUN_FILE = ROOT / "data" / "last_full_run.txt"
NETWORK_WAIT_SECONDS = 600
NETWORK_TEST_HOSTS = ("www.ons.gov.uk", "github.com")
# A full run only counts as done (no catch-up needed) if at most this share failed.
MAX_FAILED_SHARE = 0.25


def _log(msg: str) -> None:
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} run_pipeline: {msg}", file=sys.stderr, flush=True)


def _latest_slot(now: datetime) -> datetime:
    """Most recent scheduled slot (08:00 or 12:00) at or before `now`."""
    for day in (now.date(), now.date() - timedelta(days=1)):
        for hour in sorted(SLOT_HOURS, reverse=True):
            slot = datetime(day.year, day.month, day.day, hour)
            if slot <= now:
                return slot
    raise AssertionError("unreachable")


def _already_ran_since_slot(now: datetime) -> bool:
    try:
        last = datetime.fromisoformat(LAST_RUN_FILE.read_text().strip())
    except (FileNotFoundError, ValueError):
        return False
    return last >= _latest_slot(now)


def _wait_for_network() -> bool:
    deadline = time.monotonic() + NETWORK_WAIT_SECONDS
    waited = False
    while True:
        try:
            for host in NETWORK_TEST_HOSTS:
                socket.getaddrinfo(host, 443)
            if waited:
                _log("network is up")
            return True
        except OSError:
            if time.monotonic() >= deadline:
                return False
            if not waited:
                _log("network not up yet (Mac may have just woken) — waiting")
                waited = True
            time.sleep(15)


if "--list" in sys.argv:
    print("\nAvailable series:\n")
    for code, config in sorted(REGISTRY.items()):
        print(f"  {code:<30} {config.name}")
    print()
    sys.exit(0)

scheduled = "--scheduled" in sys.argv
if scheduled:
    sys.argv.remove("--scheduled")
    if _already_ran_since_slot(datetime.now()):
        _log("full run already done since the latest scheduled slot — skipping")
        sys.exit(0)
    if not _wait_for_network():
        _log(f"no network after {NETWORK_WAIT_SECONDS // 60} minutes — skipping this run")
        sys.exit(1)

full_run = len(sys.argv) == 1
results = main(notify=not scheduled)

if scheduled and full_run:
    # The Mac may have slept or lost Wi-Fi part-way through. Retry every failed
    # series once the network is back: several collectors report a network
    # outage only as "No observations returned", so we can't reliably tell
    # network failures from real ones by the message.
    net_failed = [r.code for r in results if r.error]
    if net_failed:
        _log(f"{len(net_failed)} series failed — waiting for network, then retrying them once")
        if _wait_for_network():
            time.sleep(30)      # let DNS/Wi-Fi settle
            retry = {r.code: r for r in run(net_failed, extras=False, notify=False, is_retry=True)}
            results = [retry.get(r.code, r) for r in results]
            _log(f"retry: {sum(1 for r in retry.values() if not r.error)} of {len(retry)} recovered")
            print("\n(after retrying network failures)")
            print_summary(results)
            generate_dashboard()
    # Alert once, on the final outcome
    current = health.load()
    newly_failing = [r.code for r in results if r.error
                     and current.get(r.code, {}).get("consecutive_failures") == health.FAILING_AFTER]
    health.notify_problems(results, newly_failing)

n_failed = sum(1 for r in results if r.error)
if full_run and results and n_failed / len(results) <= MAX_FAILED_SHARE:
    LAST_RUN_FILE.write_text(datetime.now().isoformat(timespec="seconds"))
elif full_run:
    _log(f"{n_failed} of {len(results)} series failed — not marking this slot as done "
         "(the next trigger will try again)")

# After a full run, publish the dashboard to GitHub Pages.
# Partial runs (specific series codes) don't publish. Set PUBLISH_DASHBOARD=0 to skip.
if full_run and os.environ.get("PUBLISH_DASHBOARD", "1") != "0":
    script = Path(__file__).parent / "publish_dashboard.sh"
    try:
        subprocess.run([str(script)], check=True, timeout=180)
    except Exception as e:
        print(f"Dashboard publish failed: {e}", file=sys.stderr)
