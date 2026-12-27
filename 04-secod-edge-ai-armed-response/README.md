# SecOD — AI-Verified Security on Demand

Hybrid Edge-to-Cloud CCTV Tamper Detection, Multimodal AI Threat Triage, and Closed-Loop Armed Response Dispatch built for **AWS `af-south-1` (Cape Town)** and Harare residential/commercial deployments.

## Architecture Overview
1. **On-Premises Edge Node (`nvr_watchdog.py` + `edge_ai.py`):**
   - Polls IP/RTSP cameras (`15s` interval, `4s` socket timeout) and caches pre-cut frames.
   - Applies a **30-second (2-poll) debounce** to eliminate false alarms from brief power or Wi-Fi dips.
   - Runs local **YOLOv8n ONNX** inference to detect people/vehicles prior to camera loss and captures a 6-second neighbor camera corroboration clip.
   - Buffers incidents locally in **SQLite (`buffer.db`)** for resilient store-and-forward delivery during internet outages.
2. **Zero-Trust Cloud Vault & Event Pipeline (`terraform/`):**
   - **Amazon S3 (`af-south-1`):** Stores pre-cut snapshots and corroboration clips with `24h` default auto-purge and tag-based **`7-day` (`retention=7d`)** preservation when dispatched.
   - **Amazon SQS FIFO:** Guarantees ordered, exactly-once incident processing via content-based deduplication.
   - **Amazon DynamoDB:** Tracks active tenant subscriptions (`secod-nvr-tenant-subscriptions`), incident lifecycles (`secod-nvr-incidents-log`), dead-man heartbeats (`180s` TTL), and 3-tier stand-down billing.
3. **Multimodal AI Triage & Closed-Loop Dispatch (`lambda/`):**
   - **Amazon Bedrock (`Nova Lite`):** Evaluates pre-cut camera frames and generates plain-English threat assessments.
   - **Amazon SES & API Gateway (HMAC-SHA256):** Delivers branded mobile-responsive HTML alert cards with cryptographic one-click actions (`Dismiss Alert`, `Dispatch SECURICO Now`, `Confirm Dispatch`, `Cancel Dispatch`) and direct tap-to-call dialer links.

## Quick Start
```bash
# 1. Deploy AWS infrastructure
cd terraform && terraform init && terraform apply

# 2. Start the edge watchdog
./run_secod.sh
```
