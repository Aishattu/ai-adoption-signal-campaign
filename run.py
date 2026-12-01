#!/usr/bin/env python3
"""
News Signal for Sentra – Daily Runner
Runs Tool 1 → Tool 2 → Tool 3 in sequence every day.

Usage:
    python run.py

Cron setup (runs every morning at 7 AM):
    crontab -e
    Add: 0 7 * * * cd ~/News\ Signal\ for\ Sentra && ./.venv/bin/python run.py >> output/run.log 2>&1
"""

import datetime
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).parent

STEPS = [
    ("Tool 1: Scraper         — scrapes all 13 sites", BASE / "tools/scraper.py"),
    ("Tool 2: Extract Companies — pulls company names + domains", BASE / "tools/extract_companies.py"),
    ("Tool 3: Enrich Contacts  — finds CEO/COO + email", BASE / "tools/enrich.py"),
]


def run_step(label: str, script: Path) -> bool:
    print(f"\n{'─' * 55}")
    print(f"  {label}")
    print(f"{'─' * 55}")
    result = subprocess.run([sys.executable, str(script)], cwd=str(BASE))
    return result.returncode == 0


if __name__ == "__main__":
    start = datetime.datetime.now()
    print(f"\n{'═' * 55}")
    print(f"  News Signal for Sentra — Daily Run")
    print(f"  {start.strftime('%Y-%m-%d %H:%M')}")
    print(f"{'═' * 55}")

    for label, script in STEPS:
        if not run_step(label, script):
            print(f"\n[STOPPED] Pipeline failed at: {label}")
            sys.exit(1)

    elapsed = int((datetime.datetime.now() - start).total_seconds() // 60)
    print(f"\n{'═' * 55}")
    print(f"  Done in ~{elapsed}m")
    print(f"  Results → output/master_contacts.csv")
    print(f"{'═' * 55}\n")
