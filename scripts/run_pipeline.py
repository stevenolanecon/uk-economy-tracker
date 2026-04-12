#!/usr/bin/env python3
"""
Run the UK economy data collection pipeline.

Usage:
  # All series
  python scripts/run_pipeline.py

  # Specific series only
  python scripts/run_pipeline.py ons_cpi boe_bank_rate

  # List available series
  python scripts/run_pipeline.py --list
"""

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
