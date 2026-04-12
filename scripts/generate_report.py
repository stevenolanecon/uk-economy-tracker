#!/usr/bin/env python3
"""Generate the static HTML dashboard from the database."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from uk_economy.report import generate

generate()
