"""
Send a macOS notification when the CBI Industrial Trends Survey is published.

Runs daily at 11:00 via launchd. Checks the CBI media centre for a new
ITS article published today. Opens the article if found.
"""

import subprocess
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from uk_economy.collectors.cbi import fetch_latest_its

_FALLBACK_URL = "https://www.cbi.org.uk/media-centre/"


def _notify(title: str, message: str) -> None:
    t = title.replace('"', '\\"')
    m = message.replace('"', '\\"')
    script = f'display notification "{m}" with title "{t}" sound name "Ping"'
    subprocess.run(["osascript", "-e", script], check=False)


def _open_url(url: str) -> None:
    subprocess.run(["open", url], check=False)


def main() -> None:
    its = fetch_latest_its()
    if not its:
        return

    if its["date"] != date.today().isoformat():
        return  # Not published today

    title = its.get("title", "CBI Industrial Trends Survey")
    # Trim to a reasonable length
    if len(title) > 80:
        title = title[:77] + "..."

    _notify(
        title="CBI Industrial Trends Survey",
        message=f"{title} — opening CBI media centre.",
    )
    _open_url(its["url"])


if __name__ == "__main__":
    main()
