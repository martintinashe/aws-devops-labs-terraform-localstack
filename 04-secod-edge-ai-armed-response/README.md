# Lab 04: SecOD — AI-Verified Security on Demand

A hybrid Edge-AI and AWS Serverless armed-response verification platform engineered for residential and commercial sites in **Harare, Zimbabwe** (`af-south-1` Cape Town).

---

## 1. Problem Statement & Solution Overview

### The Security Gap in Zimbabwe
Across Harare and major urban centers, thousands of homes and SMEs rely on standalone CCTV systems (Hikvision, Dahua, Uniview) without an active armed-response subscription. Traditional security setups fail these property owners in three ways:
- **Reactive Post-Incident Discovery:** Standalone CCTV acts purely as forensic storage—owners typically discover a theft hours later by scrubbing through raw NVR playback after losses have already occurred.
- **Camera Tampering & Grid Instability:** Intruders cut perimeter camera cables or power before breaching entry points, while frequent ZESA load-shedding and Wi-Fi dips generate false offline alerts that cause alert fatigue.
- **High Retainers & Hardware Lock-In:** Enrolling with a traditional security provider requires rigid monthly retainers for example (\$45–\$80/month), long-term contracts, and complex proprietary alarm panels—leaving existing NVR investments unmonitored.

### The SecOD Solution: Proactive Sub-5-Minute Interception
**SecOD** converts any existing closed-loop NVR into a **proactive, AI-verified armed-response endpoint** with zero camera replacement:
- **Sub-5-Minute Active Interception:** A plug-and-play **Raspberry Pi 4/5 Edge Appliance** polls the local NVR over RTSP, filters ZESA grid outages from real cable cuts using local **YOLOv8n ONNX** inference, triages threats via **Amazon Bedrock**, and mobilizes armed response **in under 5 minutes** while intruders are still on site.
- **Pay-As-You-Need Economics:** Unmonitored CCTV owners pay a low base monitoring tier and incur armed-response fees only when an AI-verified dispatch is triggered, while partner response companies (e.g., SECURICO) gain net-new callout revenue backed by visual proof.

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
- **Dual-WAN 4G/LTE SIM Failover (Econet / NetOne Backup):** Equipped with a USB 4G LTE modem configured with a higher Linux routing metric (`wwan0`/`usb0`) alongside primary Wi-Fi/Ethernet (`eth0`/`wlan0`). If fiber/Wi-Fi is cut or loses ZESA power, the Mini-UPS-backed Raspberry Pi automatically fails over to mobile data to transmit critical pre-cut snapshots and SQS alerts without interruption.
- **SQLite Store-and-Forward Queue (`nvr_watchdog.py`):** Persists incident payloads and evidence paths locally during ISP outages and drains automatically once connectivity returns.
- **Edge Dead-Man's Switch (`deadman_switch.py`):** Publishes 60-second heartbeats to DynamoDB (`180s` TTL) so complete NVR power/router sabotage is detected independently from the cloud.

- **Collaborative Suburb Blackout Correlation (Mini-UPS + 4G SIM + DynamoDB):** During a ZESA blackout, the Raspberry Pi Edge Node remains online via its Mini-UPS and 4G SIM backup, continuously sending heartbeats tagged with `power_status="ZESA_GRID_DOWN"` and `suburb`. AWS correlates heartbeats across neighboring SecOD nodes in the same suburb (`120s` window): if ≥2 peer nodes confirm a grid outage, NVR offline events are downgraded to a **ZESA Blackout Advisory** (preventing false armed dispatches); if only a single property loses power while neighbors remain on mains—or `YOLOv8n ONNX` detected a person pre-cut—it escalates as **Isolated Power Sabotage**.


### Cloud Zero-Trust & Governance (`terraform/`)
- **Multi-Tenant Prefix & IAM `PrincipalTag` Isolation (`main.tf`, `nvr_watchdog.py`):** Scales across thousands of customer sites using a single S3 bucket partitioned by `{site_id}/{YYYY-MM-DD}/` prefixes. Each Raspberry Pi edge appliance assumes `secod-edge-node-tenant-role` with an STS session tag (`site_id`), enforcing at the IAM policy layer (`${aws:PrincipalTag/site_id}`) that an edge node can only write to its own prefix and heartbeat partition key while remaining blocked from reading or listing any other tenant's data.
- **Ephemeral S3 Evidence Vault (`main.tf`):** All objects use SSE-S3 encryption, strict public-access blocks, and short-lived (`15m`) regional `s3.af-south-1` presigned URLs. Unconfirmed alerts purge automatically after **24 hours**, while dispatched incidents are tagged `retention=7d` for **7-day** police/insurance preservation.
- **HMAC-SHA256 Signed Webhooks (`action_handler.py`):** Every email button (`DISMISS`, `DISPATCH`, `CONFIRM_DISPATCH`, `CANCEL_DISPATCH`) carries an `HMAC-SHA256` signature verified with constant-time `hmac.compare_digest` to prevent URL tampering or replay attacks.
- **Zero-Touch Field Onboarding (`/onboard`):** PIN-protected serverless web portal (`onboarding_portal.py`) that registers new clients, subscription tiers, and closed NVR RTSP targets in DynamoDB, triggers Amazon SES email verification, and generates a 24-hour `HMAC-SHA256` signed `curl \| sudo bash` bootstrap script to provision Raspberry Pi edge nodes on site in under 60 seconds.
- **Incentive-Compatible Stand-Down Billing:** Encourages homeowners to recall false alarms early (`0–5 min: $0 grace` | `5–15 min: $15 en-route` | `15+ min: $25 late recall` vs. `$35` uncancelled false arrival), tracked atomically in DynamoDB.

---

## 4. Repository Layout

| Path | Responsibility |
| :--- | :--- |
| `nvr_watchdog.py` | Main edge daemon orchestrating RTSP polling, 30s debounce, local AI triage, ZESA power checks, STS `PrincipalTag` sessions, and date-partitioned S3/SQS sync |
| `stage1_capture.py` | HTTP/RTSP frame grabber with 4s socket timeout and rolling last-good snapshot cache |
| `stage2_debounce.py` | Multi-poll failure tracker, severity classifier (`CAM CUT` vs `MULTI CAM`), and deduplicator |
| `edge_ai.py` | Local `YOLOv8n ONNX` object detector (`person`, `car`, `truck`, `motorcycle`) and GPIO/env ZESA mains-sense check (`check_zesa_mains`) |
| `motion_check.py` | Neighbor camera pixel-diff corroboration and 6-second MP4 clip recorder |
| `setup_wizard.py` | First-boot local HTTP setup wizard (port `8085`) generating terminal ASCII and inline SVG QR codes so installers can scan and pair a fresh Raspberry Pi with `/onboard` automatically |
| `run_secod.sh` | Edge launcher resolving SQS FIFO queue URL and environment variables |
| `install_pi.sh` | Plug-and-play Raspberry Pi installer provisioning `/opt/secod`, OpenCV/boto3 dependencies, and `systemd` service |
| `secod.service` | `systemd` unit file ensuring automatic startup and restart resilience on Raspberry Pi OS |
| `ROADMAP.md` | Phase 1 (Live MVP) vs. Phase 2 (Suburb blackout correlation mesh, WhatsApp Cloud API, multi-tenant control room map) |
| `lambda/alert_dispatcher.py` | SQS consumer invoking Amazon Bedrock (`Nova Lite`) VLM for plain-English threat triage and sending Stage 1 SES HTML action cards |
| `lambda/action_handler.py` | API Gateway webhook handler managing `HMAC-SHA256` state transitions, S3 `retention=7d` object tagging, HTML receipt cards, and 3-tier stand-down billing |
| `lambda/onboarding_portal.py` | PIN-protected web portal (`/onboard`) registering clients/NVRs in DynamoDB, triggering SES verification, and generating 24h signed `curl \| sudo bash` Pi bootstrap scripts |
| `lambda/deadman_switch.py` | Scheduled heartbeat monitor detecting total NVR/appliance offline events |
| `terraform/main.tf` | S3 bucket + tag-filtered `24h`/`7d` lifecycle rules, SQS FIFO + DLQ, DynamoDB tables, and `PrincipalTag`-isolated edge IAM role |
| `terraform/lambdas.tf` | Core Lambda functions, HTTP API Gateway v2 routes, and EventBridge Scheduler permissions |
| `terraform/onboarding.tf` | Provisions `secod-nvr-onboarding-portal` Lambda, `GET/POST /onboard` routes, and SES identity verification IAM policy |

---

## 5. Deployment & Live Verification

### 1. Provision Cloud Infrastructure (`af-south-1`)
```bash
cd 04-secod-edge-ai-armed-response/terraform
terraform init
terraform apply   -var="sender_email=<VERIFIED_SES_SENDER>"   -var="securico_dispatch_email=<CONTROL_ROOM_EMAIL>"
```

### 2. Zero-Touch Client & Raspberry Pi Edge Appliance Onboarding (`/onboard`)
1. **Portal Registration (`GET/POST /onboard`):** Open **`onboarding_portal_url`** in a browser, enter the client's `site_id`, street address, email, `+263` mobile number, subscription tier (`Tier 1–3`), Raspberry Pi `appliance_id`, closed NVR local IP/RTSP credentials, and Technician Onboarding PIN.
2. **DynamoDB Tenant & Hardware Pairing:** Verify the new active item in `secod-nvr-tenant-subscriptions` containing both billing metadata and paired NVR channel targets (`appliance_id`, `nvr_ip`, `channels`).
3. **Automated SES Client Verification:** Confirm the client's email receives the AWS SES verification link triggered automatically by `ses:VerifyEmailIdentity` upon form submission.
4. **First-Boot QR Code Setup Wizard (`setup_wizard.py`) or 24h Signed Bootstrap:** On a fresh Raspberry Pi appliance without `/opt/secod/.env`, `run_secod.sh` automatically launches `setup_wizard.py` on port `8085`, printing an ASCII QR code in the boot console and rendering an inline SVG QR code in the web UI so the installer can scan it on mobile, register the site, write `/opt/secod/.env`, and transition immediately into `nvr_watchdog.py` (or run the 24h signed `curl \| sudo bash` bootstrap directly): Copy the generated `HMAC-SHA256` signed bootstrap command from the portal confirmation screen and execute it on the Raspberry Pi Edge Appliance to write `/opt/secod/.env` (with `SECOD_TENANT_ROLE_ARN` and RTSP sub-streams) and enable `secod.service`:
   ```bash
   curl -sSL "https://<api-id>.execute-api.af-south-1.amazonaws.com/onboard?bootstrap_site=<SITE_ID>&exp=<EXP>&token=<TOKEN>" | sudo bash
   cd 04-secod-edge-ai-armed-response && chmod +x install_pi.sh && sudo ./install_pi.sh
   ```

### 3. Live Verification Checklist
1. **Heartbeat Sync:** Confirm `[ONLINE]` camera logs and `Heartbeat synced to DynamoDB TTL (180s)`.
2. **Tamper Simulation:** Stop the primary camera stream while stepping into frame; verify 30s debounce, local `YOLOv8n ONNX` detection, and S3/SQS upload.
3. **Closed-Loop Dispatch:** Review the Stage 1 customer HTML alert card, trigger **Dispatch SECURICO Now**, confirm S3 object tag `retention=7d`, and verify Stage 2/Stage 3 control-room and stand-down receipts.

---

## 6. Troubleshooting & Engineering Lessons Learned

| Issue Encountered | Root Cause | Resolution & Architectural Lesson |
| :--- | :--- | :--- |
| **Watchdog Freeze on Mid-Stream Camera Cut** | `urllib.request.urlretrieve()` lacked a socket timeout, hanging indefinitely on half-open TCP connections when a camera dropped mid-frame. | Replaced with `urlopen(..., timeout=4)` in `stage1_capture.py` so cut feeds fail fast and enter the 30s debounce pipeline deterministically. |
| **S3 Presigned URL Signature Errors (`af-south-1`)** | Default global S3 client endpoints caused cross-region redirect mismatches on newly created `af-south-1` buckets. | Configured `boto3.client("s3")` with explicit regional `endpoint_url` (`s3.af-south-1`) and `signature_version="s3v4"`. |
| **S3 IA 30-Day Minimum Billing Trap** | Moving ephemeral 24-hour clips to `S3 Standard-IA` triggers a mandatory 30-day minimum storage duration charge. | Retained `S3 Standard` and implemented tag-filtered S3 Lifecycle rules: **24h** auto-purge by default, upgraded to **7 days** via `retention=7d` object tags upon dispatch. |
| **API Gateway `500` & Drift on `ACTION_API_URL`** | Missing `apigateway` invoke permissions and Terraform environment variable drift caused `KeyError` crashes on webhook clicks. | Codified `ACTION_API_URL` directly in `terraform/lambdas.tf`, verified `apigateway` invoke permissions, and returned mobile HTML receipt cards. |
| **False-Dispatch Behavioral Incentive Flaw** | Penalizing late stand-downs more than uncancelled arrivals would encourage owners to stay silent during false alarms. | Implemented a 3-tier stand-down schedule (`0–5m: $0` | `5–15m: $15` | `15m+: $25` recall vs. `$35` uncancelled false arrival) so cancelling is always cheaper. |
| **SES `AccessDenied` During Automated Tenant Onboarding** | `secod-nvr-lambda-role` only had `ses:SendEmail`, blocking `ses.verify_email_identity()` for newly registered clients. | Added scoped `ses:VerifyEmailIdentity` IAM policy in `terraform/onboarding.tf` so new client emails trigger verification automatically. |
| **Terraform Provider Plugin Startup Timeout** | Disk/CPU contention on virtualized Kali host caused `timeout while waiting for plugin to start` during provider init. | Re-ran `terraform apply` after provider binary caching and kept modular `.tf` files lean for fast state refreshes. |
| **ZESA Load-Shedding False Multi-Cam Alerts** | Mini-UPS keeps the Raspberry Pi online while unbacked NVRs lose power during ZESA grid cuts. | Combined GPIO mains-sense (`ZESA_GRID_DOWN`) with pre-cut `YOLOv8n ONNX` person/vehicle gating to distinguish blackouts from sabotage. |

---

## 7. Architectural Decision Records (ADRs)

| Architectural Decision | Alternative Rejected | Engineering & Commercial Reasoning |
| :--- | :--- | :--- |
| **Raspberry Pi Edge Appliance Polling Closed NVRs via RTSP** | NVR firmware modification or rip-and-replace cloud cameras | Commercial NVRs run locked firmware. An external Raspberry Pi bridge protects existing customer CCTV investments, requires zero inbound firewall ports, and runs local `YOLOv8n ONNX` + `SQLite` store-and-forward during ISP outages. |
| **Dual-WAN Wi-Fi + 4G/LTE SIM Failover (`eth0` + `wwan0`)** | Single Wi-Fi/fiber uplink or pure offline queuing | Intruders or ZESA outages frequently take down residential routers; automatic Linux route-metric failover to a local Econet/NetOne 4G SIM ensures critical alerts reach AWS even when home internet is dead. |
| **AWS Cape Town (`af-south-1`) Primary Region** | `us-east-1` / `eu-west-1` | Lowest network latency to Harare, Zimbabwe (~50 ms vs. ~200 ms), accelerating S3 evidence uploads and maintaining Southern African data residency. |
| **30s Debounce + Local `YOLOv8n ONNX` Inference** | 24/7 cloud video streaming (Kinesis Video Streams) | Filters brief Wi-Fi/inverter switchover drops at the edge and avoids continuous upstream bandwidth consumption on residential links. |
| **Amazon SQS FIFO Ingestion Buffer** | Synchronous API Gateway calls from the edge node | Guarantees ordered, exactly-once incident processing via deduplication IDs when the edge SQLite queue drains after an internet outage. |
| **Single S3 Bucket with `{site_id}/{YYYY-MM-DD}/` Prefixes & IAM `PrincipalTag` Isolation** | Separate S3 bucket per customer site | Avoids AWS per-account bucket limits and the 1,000-rule lifecycle cap; a single bucket with STS `site_id` session tags (`${aws:PrincipalTag/site_id}`) cryptographically isolates tenant writes while two tag-filtered lifecycle rules govern all customers. |
| **S3 Standard Dual-TTL (`24h` Default / `7d` Dispatched Tag)** | `S3 Standard-IA` or indefinite retention | Avoids `S3 Standard-IA`'s 30-day minimum storage billing penalty; automatically purges unconfirmed noise in 24h while preserving dispatched evidence for 7 days via `retention=7d` object tags. |
| **Stateless `HMAC-SHA256` Signed Action Links** | Mobile app login / Cognito session flow | Eliminates authentication friction during a live break-in—owners and control-room operators execute verified state transitions (`DISPATCH`, `CONFIRM`, `STAND_DOWN`) in one tap. |
| **Serverless `/onboard` Portal + 24h Signed `curl \| bash` Pi Bootstrap** | Manual SSH `.env` editing or static IAM user keys on Raspberry Pi | Eliminates field-installer config typos, avoids storing static IAM keys on edge SD cards, and provisions tenant DynamoDB records + RTSP targets in <60s. |
| **SES HTML Cards (Phase 1) → WhatsApp Cloud API (Phase 2)** | `+263` SMS (`SNS`) or unofficial WhatsApp scripts | Avoids ~$0.15/SMS carrier costs and account-ban risks while keeping the notification channel decoupled for official Meta WhatsApp Business API integration in Phase 2. |

## Recent Production Hardening & Architecture Updates

* **PoC vs. Production Isolation (`production/` & `sim_cam2.py`):** The root folder preserves the Galaxy S25 FE (`:8080`) + 25 FPS simulated neighbor camera (`sim_cam2.py` on `:8081`) Proof-of-Concept setup, while `production/` provides a clean commercial Raspberry Pi bundle enforcing mandatory `/onboard` QR provisioning and real `NVR_RTSP_CAM1` / `NVR_RTSP_CAM2` streams.
* **Customer-First 4-Stage Closed Loop:** Stage 1 alerts always route to the property owner first with dual presigned S3 evidence links (`precut_image` + `neighbor_clip`), **Dismiss Alert**, and **Dispatch SECURICO Now**; Stage 2 sends the priority ticket to SECURICO Control Room; Stage 3 delivers **Unit En Route** confirmation with the **\$0 / \$15 / \$25** false-alarm stand-down penalty schedule.
* **Structured Bedrock VLM Triage with Fast-Fail Relay:** `alert_dispatcher.py` invokes `us.amazon.nova-lite-v1:0` (`max_attempts=1`) to extract structured risk ratings and suspect/vehicle descriptors (clothing colors, headwear, vehicle type), falling back in `<200 ms` to local `YOLOv8n ONNX` detections if throttled.
* **Owner-Only 4-Stage Progressive Deadman Switch:** `deadman_switch.py` notifies only the homeowner during extended ZESA/ISP outages on a progressive cadence (`2 missed beats -> +15m -> +20m -> +30m`, max 4 notices) with an optional one-tap **Suspect Sabotage? Dispatch SECURICO Now** button, resetting automatically when heartbeats recover.
