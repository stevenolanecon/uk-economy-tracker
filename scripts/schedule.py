#!/usr/bin/env python3
"""
Install, uninstall, or check the launchd schedule for the UK Economy pipeline.

The pipeline runs daily at 08:00 (local time). ONS releases at 07:00 GMT/BST,
so this catches same-day data. launchd will also run the job immediately if the
machine was off or asleep at the scheduled time (next wake-up).

Usage:
  python scripts/schedule.py install    # install and start the schedule
  python scripts/schedule.py uninstall  # stop and remove the schedule
  python scripts/schedule.py status     # show whether the job is loaded
  python scripts/schedule.py run        # trigger a manual run right now
"""

import subprocess
import sys
from pathlib import Path

# ── Paths ──────────────────────────────────────────────────────────────────────
REPO_DIR   = Path(__file__).parent.parent.resolve()
PYTHON     = Path(sys.executable).resolve()
SCRIPT     = REPO_DIR / "scripts" / "run_pipeline.py"
LOG_OUT    = REPO_DIR / "data" / "pipeline.log"
LOG_ERR    = REPO_DIR / "data" / "pipeline_err.log"
AGENTS_DIR = Path.home() / "Library" / "LaunchAgents"
LABEL      = "com.ukeconomy.pipeline"
PLIST_PATH = AGENTS_DIR / f"{LABEL}.plist"

PLIST_TEMPLATE = """\
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN"
  "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{label}</string>

    <key>ProgramArguments</key>
    <array>
        <string>{python}</string>
        <string>{script}</string>
    </array>

    <key>WorkingDirectory</key>
    <string>{repo_dir}</string>

    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key>
        <integer>8</integer>
        <key>Minute</key>
        <integer>0</integer>
    </dict>

    <!-- Run as soon as possible if the machine was off at the scheduled time -->
    <key>RunAtLoad</key>
    <false/>

    <key>StandardOutPath</key>
    <string>{log_out}</string>

    <key>StandardErrorPath</key>
    <string>{log_err}</string>
</dict>
</plist>
"""


def _is_loaded() -> bool:
    result = subprocess.run(
        ["launchctl", "list", LABEL],
        capture_output=True, text=True,
    )
    return result.returncode == 0


def install():
    AGENTS_DIR.mkdir(parents=True, exist_ok=True)
    REPO_DIR.joinpath("data").mkdir(exist_ok=True)

    plist = PLIST_TEMPLATE.format(
        label=LABEL,
        python=PYTHON,
        script=SCRIPT,
        repo_dir=REPO_DIR,
        log_out=LOG_OUT,
        log_err=LOG_ERR,
    )
    PLIST_PATH.write_text(plist)
    print(f"Wrote plist to {PLIST_PATH}")

    if _is_loaded():
        subprocess.run(["launchctl", "unload", str(PLIST_PATH)], check=True)

    subprocess.run(["launchctl", "load", str(PLIST_PATH)], check=True)
    print(f"Loaded — pipeline will run daily at 08:00.")
    print(f"Logs: {LOG_OUT}")


def uninstall():
    if _is_loaded():
        subprocess.run(["launchctl", "unload", str(PLIST_PATH)], check=True)
        print("Unloaded.")
    else:
        print("Job was not loaded.")

    if PLIST_PATH.exists():
        PLIST_PATH.unlink()
        print(f"Removed {PLIST_PATH}")
    else:
        print("Plist file not found.")


def status():
    if _is_loaded():
        result = subprocess.run(
            ["launchctl", "list", LABEL],
            capture_output=True, text=True,
        )
        print(f"Status: LOADED\n{result.stdout}")
        if LOG_OUT.exists():
            print(f"--- Last 10 lines of {LOG_OUT.name} ---")
            lines = LOG_OUT.read_text().splitlines()
            print("\n".join(lines[-10:]))
    else:
        print("Status: NOT LOADED")


def run_now():
    print("Triggering pipeline run...")
    subprocess.run(
        [str(PYTHON), str(SCRIPT)],
        cwd=str(REPO_DIR),
        check=True,
    )


COMMANDS = {"install": install, "uninstall": uninstall, "status": status, "run": run_now}

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in COMMANDS:
        print(__doc__)
        sys.exit(1)
    COMMANDS[cmd]()
