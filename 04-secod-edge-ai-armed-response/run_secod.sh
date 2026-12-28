#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
if [ ! -f /opt/secod/.env ] && [ -f ./setup_wizard.py ]; then
  python3 ./setup_wizard.py
fi
[ -f /opt/secod/.env ] && set -a && source /opt/secod/.env && set +a
export AWS_DEFAULT_REGION="${AWS_DEFAULT_REGION:-af-south-1}"
export SITE_ID="${SITE_ID:-harare-avondale-01}"
export EVIDENCE_BUCKET="${EVIDENCE_BUCKET:-secod-nvr-evidence-94f1b426}"
if [ -z "$SQS_FIFO_URL" ]; then
  export SQS_FIFO_URL=$(aws sqs get-queue-url --queue-name secod-nvr-incidents.fifo --region "$AWS_DEFAULT_REGION" --query QueueUrl --output text)
fi
exec python3 ./nvr_watchdog.py
