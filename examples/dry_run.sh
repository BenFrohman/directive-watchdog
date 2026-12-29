#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/watchdog.py scan --tasks examples/tasks.json --now 2026-01-05T15:00:00-06:00
python3 scripts/watchdog.py render --tasks examples/tasks.json --now 2026-01-05T15:00:00-06:00 --mode instant
echo "Chat reminders:"
python3 scripts/watchdog.py render --tasks examples/tasks.json --now 2026-01-05T15:00:00-06:00 --mode chat
echo "Phone escalations:"
python3 scripts/watchdog.py render --tasks examples/tasks.json --now 2026-01-05T15:00:00-06:00 --mode sms
