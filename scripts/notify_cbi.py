"""
Send a macOS notification when the CBI Industrial Trends Survey is published.

Runs daily at 11:00 via launchd. cbi.org.uk now blocks automated access
(Cloudflare), so release detection works like this:

  1. News: if Google News has ITS coverage dated today or yesterday, alert
     "published" with the headline and open the CBI media centre.
  2. Fallback reminder: if nothing was detected by the day after the estimated
     release date (or the news feed is unreachable on that day), alert
     "expected" so you can check the CBI site yourself.

At most one alert per month (tracked in data/cbi_notified.txt).
"""

import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "src"))

from uk_economy.collectors.cbi import expected_release_date, its_news

_CBI_URL = "https://www.cbi.org.uk/media-centre/"
_STATE_FILE = ROOT / "data" / "cbi_notified.txt"   # holds "YYYY-MM" of last alert


def _notify(title: str, message: str) -> None:
    t = title.replace('"', '\\"')
    m = message.replace('"', '\\"')
    script = f'display notification "{m}" with title "{t}" sound name "Ping"'
    subprocess.run(["osascript", "-e", script], check=False)


def _open_url(url: str) -> None:
    subprocess.run(["open", url], check=False)


def _already_notified(month_key: str) -> bool:
    try:
        return _STATE_FILE.read_text().strip() == month_key
    except FileNotFoundError:
        return False


def main() -> None:
    today = date.today()
    month_key = f"{today:%Y-%m}"
    if _already_notified(month_key):
        return

    expected = expected_release_date(today.year, today.month)
    news = its_news(days=2)

    recent = [n for n in (news or [])
              if n["date"] >= (today - timedelta(days=1)).isoformat()
              and n["date"][:7] == month_key]

    if recent:
        headline = recent[-1]["title"]          # earliest of the recent items
        if len(headline) > 90:
            headline = headline[:87] + "..."
        _notify("CBI Industrial Trends Survey published", headline)
    elif (news is not None and today == expected + timedelta(days=1)) or \
         (news is None and today == expected):
        _notify("CBI Industrial Trends Survey expected",
                f"Usually out around {expected:%a %d %b} — not seen in the news yet. "
                "Opening the CBI media centre.")
    else:
        return

    _STATE_FILE.write_text(month_key)
    _open_url(_CBI_URL)


if __name__ == "__main__":
    main()
