# SecOD Product Roadmap

## Phase 1 (Live MVP — Completed)
- **Raspberry Pi Edge Appliance:** Closed-loop NVR RTSP polling (`4s` timeout), `30s` debounce, local `YOLOv8n ONNX` inference, Mini-UPS + Dual-WAN 4G/LTE SIM failover, and `SQLite` store-and-forward.
- **Single-Node ZESA Outage Gate:** Hardware GPIO mains-sense (`ZESA_GRID_DOWN`) + pre-cut `YOLOv8n` person/vehicle check to prevent false armed dispatches during routine power cuts.
- **Zero-Trust Cloud Pipeline (`af-south-1`):** S3 ephemeral vault (`24h` default TTL, `7d` tagged retention on dispatched incidents), SQS FIFO deduplication, DynamoDB TTL heartbeats, and Amazon Bedrock (`Nova Lite`) VLM triage.
- **Closed-Loop Dispatch & Billing:** `HMAC-SHA256` signed HTML action cards and incentive-compatible 3-tier stand-down billing.

## Phase 2 (Commercial Scale Upgrade — As Suburb Density Grows)
- **Collaborative Suburb Blackout Mesh:** DynamoDB GSI (`suburb-index`) correlating `ZESA_GRID_DOWN` Mini-UPS heartbeats across neighboring SecOD edge nodes (`≥2` sites within `120s`) to auto-confirm ZESA feeder outages across a suburb while isolating single-house power sabotage.
- **WhatsApp Cloud API Alerts (AWS End User Messaging Social):** Sub-2-second interactive WhatsApp push notifications with inline Dismiss/Dispatch buttons via a dedicated `+263` WhatsApp Business SIM.
- **Multi-Tenant Control Room Dashboard:** Real-time WebSocket map view for partner response operators.
