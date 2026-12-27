#!/usr/bin/env bash
set -e
cd /home/kali/CCTV-Lab
export AWS_DEFAULT_REGION=af-south-1
export EVIDENCE_BUCKET=secod-nvr-evidence-94f1b426
export SQS_FIFO_URL=$(aws sqs get-queue-url --queue-name secod-nvr-incidents.fifo --region af-south-1 --query QueueUrl --output text)
echo "Starting SecOD Edge Watchdog -> $EVIDENCE_BUCKET"
python3 /home/kali/CCTV-Lab/nvr_watchdog.py
