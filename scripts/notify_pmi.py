"""
Send a macOS notification for each UK PMI report released today.

Designed to run at 09:30 daily via launchd. Does nothing if today has no
PMI releases.
"""

import subprocess
import sys
from datetime import date
from pathlib import Path

# Allow imports from the project
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from uk_economy.collectors.pmi import fetch_pmi_dates


_PMI_URL = "https://www.pmi.spglobal.com/Public/Release/PressReleases?language=en"


def _notify(title: str, message: str) -> None:
    t = title.replace('"', '\\"')
    m = message.replace('"', '\\"')
    script = f'display notification "{m}" with title "{t}" sound name "Ping"'
    subprocess.run(["osascript", "-e", script], check=False)


def _open_url(url: str) -> None:
    subprocess.run(["open", url], check=False)


def main() -> None:
    today = date.today().isoformat()
    releases = [(d, label) for d, label in fetch_pmi_dates() if d == today]

    if not releases:
        return

    if len(releases) == 1:
        _notify(
            title="PMI Release Today",
            message=f"{releases[0][1]} published — opening S&P Global press releases.",
        )
    else:
        names = ", ".join(label for _, label in releases)
        _notify(
            title=f"{len(releases)} PMI Releases Today",
            message=f"{names} — opening S&P Global press releases.",
        )

    _open_url(_PMI_URL)


if __name__ == "__main__":
    main()
