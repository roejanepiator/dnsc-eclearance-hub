#!/usr/bin/env sh
# Mac/Linux alternative to the Windows task: prints the cron line for the nightly import (10:30 PM).
# Add it with:  crontab -e   and paste the line below.
HUB="$(cd "$(dirname "$0")/.." && pwd)"
echo "30 22 * * * cd \"$HUB\" && python3 scripts/run_imports.py --key starter >> logs/cron.log 2>&1"
