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

  # List available series
  python scripts/run_pipeline.py --list
"""

import os
import subprocess
import sys
from pathlib import Path

# Allow running from repo root
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from uk_economy.pipeline import main
from uk_economy.registry import REGISTRY

if "--list" in sys.argv:
    print("\nAvailable series:\n")
    for code, config in sorted(REGISTRY.items()):
        print(f"  {code:<30} {config.name}")
    print()
    sys.exit(0)

main()

# After a full (scheduled) run, publish the dashboard to GitHub Pages.
# Partial runs (specific series codes) don't publish. Set PUBLISH_DASHBOARD=0 to skip.
if len(sys.argv) == 1 and os.environ.get("PUBLISH_DASHBOARD", "1") != "0":
    script = Path(__file__).parent / "publish_dashboard.sh"
    try:
        subprocess.run([str(script)], check=True, timeout=180)
    except Exception as e:
        print(f"Dashboard publish failed: {e}", file=sys.stderr)
