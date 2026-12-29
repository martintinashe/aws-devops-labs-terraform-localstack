#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
if [ ! -f /opt/secod/.env ]; then
  echo "[PROD] Appliance unconfigured — launching First-Boot QR Onboarding Wizard on port 8085..."
  python3 ./setup_wizard.py
fi
set -a
source /opt/secod/.env
set +a
exec python3 ./nvr_watchdog.py
