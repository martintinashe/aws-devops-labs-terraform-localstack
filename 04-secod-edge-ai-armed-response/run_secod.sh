#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
if [ ! -f /opt/secod/.env ] && [ -f ./setup_wizard.py ]; then
  python3 ./setup_wizard.py
fi
[ -f /opt/secod/.env ] && set -a && source /opt/secod/.env && set +a
exec python3 ./nvr_watchdog.py
