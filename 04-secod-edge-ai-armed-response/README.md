# Lab 04: SecOD — AI-Verified Security on Demand

A hybrid Edge-AI and AWS Serverless armed-response verification platform engineered for residential and commercial sites in **Harare, Zimbabwe** (`af-south-1` Cape Town).

---

## 1. Problem Statement & Threat Model
Conventional CCTV setups suffer from three operational failures during real break-ins and grid instability:
- **Camera Tampering & Cable Cuts:** Intruders cut power or network cables to perimeter cameras before breaching entry points, leaving traditional motion-only cloud systems blind.
- **High False-Alarm Fatigue:** Frequent ZESA power dips and Wi-Fi drops generate false offline alerts, wasting armed-response fuel or causing homeowners to ignore notifications.
- **Unverified Dispatch Latency:** Control rooms receive unverified alarms without visual context, delaying response prioritization or triggering unnecessary callout fees.

**SecOD** solves this by deploying a dedicated **Raspberry Pi 4/5 Edge Appliance** on the local CCTV VLAN that polls closed-firmware NVRs (Hikvision/Dahua/Uniview) via RTSP and bridges securely to (running local object inference and store-and-forward buffering) with an event-driven, zero-trust AWS serverless pipeline that delivers AI-triaged visual evidence and cryptographically signed one-click dispatch controls.

---

### Target Market: Unmonitored CCTV Owners ("Security on Demand")
Across Zimbabwe, thousands of homeowners and SMEs already operate standalone Hikvision, Dahua, or Uniview CCTV systems without an active armed-response subscription due to high monthly retainers (\$45–\$80/month), rigid contracts, and proprietary alarm hardware lock-in.

**SecOD** unlocks this unmonitored market by turning any existing passive NVR into an **on-demand armed-response endpoint**:
- **Keep Existing Hardware:** A plug-and-play Raspberry Pi edge appliance polls the local NVR over RTSP—no camera replacement or radio transmitter installation required.
- **Pay-As-You-Need Economics:** Property owners pay a low base monitoring fee (Tier 1) and only incur armed-response fees when an AI-verified incident is dispatched, while partner response companies (e.g., SECURICO) gain net-new callout revenue backed by visual proof.

---

### Target Market: Unmonitored CCTV Owners ("Security on Demand")
Across Zimbabwe, thousands of homeowners and SMEs already operate standalone Hikvision, Dahua, or Uniview CCTV systems without an active armed-response subscription due to high monthly retainers for example (\$45–\$80/month), rigid contracts, and proprietary alarm hardware lock-in.

**SecOD** unlocks this unmonitored market by turning any existing passive NVR into an **on-demand armed-response endpoint**:
- **Keep Existing Hardware:** A plug-and-play Raspberry Pi edge appliance polls the local NVR over RTSP—no camera replacement or radio transmitter installation required.
- **Pay-As-You-Need Economics:** Property owners pay a low base monitoring fee (Tier 1) and only incur armed-response fees when an AI-verified incident is dispatched, while partner response companies (e.g., SECURICO) gain net-new callout revenue backed by visual proof.

---

### Proactive Interception vs. Traditional Reactive CCTV
- **Traditional CCTV (Reactive & Complex):** Functions purely as post-incident forensic storage—homeowners and businesses typically discover a theft hours later by scrubbing through hours of NVR footage, while adding legacy armed-response triggers requires complex alarm wiring and fixed retainers.
- **SecOD (Proactive Sub-5-Minute Response):** Converts existing passive cameras into an active real-time perimeter tripwire—detecting camera sabotage, verifying human/vehicle threats via Edge AI + Amazon Bedrock, notifying the owner, and mobilizing armed response **in under 5 minutes** while intruders are still on site.

---

## 2. End-to-End Architecture

```text
[CLOSED NVR] ──RTSP──► [RASPBERRY PI EDGE NODE]                     [AWS CLOUD: af-south-1 Cape Town]
──────────────────────────────                     ─────────────────────────────────
1. IP/RTSP Cameras (15s poll, 4s timeout)
   └─► Rolling cache of last-good frames
                │
2. Camera Cut Detected (2 missed polls = 30s)
   ├─► YOLOv8n ONNX scans pre-cut frame ───┐
   ├─► Neighbor cam records 6s .mp4 clip ──┼─► 3. Amazon S3 Evidence Vault
   └─► SQLite buffer.db (offline-resilient)│      ├─► Default Lifecycle: 24h auto-purge
                │                          │      └─► Dispatched Tag (retention=7d): 7d
                └──────────────────────────┼─► 4. Amazon SQS FIFO Queue
                                           │      └─► Content-based deduplication
                                           │               │
                                           │               ▼
                                           │   5. AWS Lambda: alert_dispatcher
                                           │      ├─► DynamoDB: Verify ACTIVE Tier 1/2/3
                                           │      ├─► Amazon Bedrock (Nova Lite): VLM Triage
                                           │      ├─► EventBridge Scheduler: 60s escalation
                                           │      └─► Amazon SES (Stage 1): Customer Card
                                           │          [Dismiss Alert] | [Dispatch SECURICO]
                                           │                                   │
                                           │   6. HTTP API Gateway (HMAC-SHA256)
                                           │      └─► AWS Lambda: action_handler
                                           │          ├─► Tag S3 objects: retention=7d
                                           │          ├─► DynamoDB: State -> DISPATCHED
                                           │          └─► Amazon SES (Stage 2): Control Room
                                           │              [Confirm Dispatch] | [Call Customer]
                                           │                      │
                                           │   7. Control-Room Confirmation (Stage 3)
                                           │      ├─► DynamoDB: State -> CONFIRMED_EN_ROUTE
                                           │      └─► Amazon SES: Customer En-Route Card
                                           │          [Cancel Dispatch] | [Call Control Room]
                                           │                 │
                                           │   8. Stand-Down & Incentive Billing Engine
                                           │      └─► 0-5m: \$0 | 5-15m: \$15 | 15m+: \$25
```

---

## 3. Core Engineering & Security Controls

### Edge Resilience & False-Alarm Filtering
- **4-Second Socket Timeout & 30-Second Debounce (`stage1_capture.py`, `stage2_debounce.py`):** Prevents half-open TCP hangs and filters out momentary Wi-Fi or inverter switchover blips before raising an alert.
- **On-Premises YOLOv8n ONNX Inference (`edge_ai.py`):** Evaluates the cached pre-cut frame locally for `person` or `vehicle` presence without streaming continuous video to the cloud.
- **SQLite Store-and-Forward Queue (`nvr_watchdog.py`):** Persists incident payloads and evidence paths locally during ISP outages and drains automatically once connectivity returns.
- **Edge Dead-Man's Switch (`deadman_switch.py`):** Publishes 60-second heartbeats to DynamoDB (`180s` TTL) so complete NVR power/router sabotage is detected independently from the cloud.

- **ZESA Grid-Outage Differentiation (Mini-UPS + GPIO + AI Gate):** Because the Raspberry Pi Edge Node runs on a dedicated Mini-UPS while unbacked NVRs lose power during ZESA load-shedding, simultaneous multi-channel drops are cross-checked against (1) a GPIO/USB mains-sense pin (`ZESA_GRID_DOWN`), (2) pre-cut `YOLOv8n ONNX` human/vehicle presence, and (3) multi-site suburb correlation in DynamoDB—preventing false armed dispatches during routine power cuts while still escalating if a person was detected tampering before power loss.


### Cloud Zero-Trust & Governance (`terraform/`)
- **Ephemeral S3 Evidence Vault (`main.tf`):** All objects use SSE-S3 encryption, strict public-access blocks, and short-lived (`15m`) regional `s3.af-south-1` presigned URLs. Unconfirmed alerts purge automatically after **24 hours**, while dispatched incidents are tagged `retention=7d` for **7-day** police/insurance preservation.
- **HMAC-SHA256 Signed Webhooks (`action_handler.py`):** Every email button (`DISMISS`, `DISPATCH`, `CONFIRM_DISPATCH`, `CANCEL_DISPATCH`) carries an `HMAC-SHA256` signature verified with constant-time `hmac.compare_digest` to prevent URL tampering or replay attacks.
- **Incentive-Compatible Stand-Down Billing:** Encourages homeowners to recall false alarms early (`0–5 min: $0 grace` | `5–15 min: $15 en-route` | `15+ min: $25 late recall` vs. `$35` uncancelled false arrival), tracked atomically in DynamoDB.

---

## 4. Repository Layout

| Path | Responsibility |
| :--- | :--- |
| `nvr_watchdog.py` | Main edge daemon orchestrating camera polling, debounce, AI triage, and S3/SQS sync |
| `stage1_capture.py` | HTTP/RTSP frame grabber with 4s timeout and rolling last-good snapshot cache |
| `stage2_debounce.py` | Multi-poll failure tracker, severity classifier (`CAM CUT` vs `MULTI CAM`), and deduplicator |
| `edge_ai.py` | Local YOLOv8n ONNX object detector (`person`, `car`, `truck`, `motorcycle`) |
| `motion_check.py` | Neighbor camera pixel-diff corroboration and 6-second MP4 clip recorder |
| `run_secod.sh` | Single-command launcher resolving SQS FIFO queue URL and environment variables |
| `lambda/alert_dispatcher.py` | SQS consumer invoking Amazon Bedrock Nova Lite VLM and sending Stage 1 SES HTML cards |
| `lambda/action_handler.py` | API Gateway webhook handler managing dispatch state machine, S3 7d tagging, and billing |
| `lambda/deadman_switch.py` | Scheduled heartbeat monitor detecting total NVR offline events |
| `terraform/main.tf` | S3 bucket + dual lifecycle rules, SQS FIFO + DLQ, DynamoDB tables, and IAM roles |
| `terraform/lambdas.tf` | Lambda functions, HTTP API Gateway v2 routes, and EventBridge Scheduler permissions |

---

## 5. Deployment & Live Verification

### 1. Provision Cloud Infrastructure (`af-south-1`)
```bash
cd 04-secod-edge-ai-armed-response/terraform
terraform init
terraform apply   -var="sender_email=<VERIFIED_SES_SENDER>"   -var="securico_dispatch_email=<CONTROL_ROOM_EMAIL>"
```

### 2. Run the Edge Watchdog
```bash
cd 04-secod-edge-ai-armed-response
chmod +x run_secod.sh
./run_secod.sh
```

### 3. Live Verification Checklist
1. **Heartbeat Sync:** Confirm `[ONLINE]` camera logs and `Heartbeat synced to DynamoDB TTL (180s)`.
2. **Tamper Simulation:** Stop the primary camera stream while stepping into frame; verify 30s debounce, local `YOLOv8n ONNX` detection, and S3/SQS upload.
3. **Closed-Loop Dispatch:** Review the Stage 1 customer HTML alert card, trigger **Dispatch SECURICO Now**, confirm S3 object tag `retention=7d`, and verify Stage 2/Stage 3 control-room and stand-down receipts.
