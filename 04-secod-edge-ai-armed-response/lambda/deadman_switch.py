import os, time, hmac, hashlib, urllib.parse, boto3
from datetime import datetime
from zoneinfo import ZoneInfo

REGION = os.environ.get("AWS_REGION", "af-south-1")
ddb = boto3.client("dynamodb", region_name=REGION)
ses = boto3.client("ses", region_name=REGION)
apigw = boto3.client("apigatewayv2", region_name=REGION)

SUBS_TABLE = os.environ["SUBSCRIPTIONS_TABLE"]
HB_TABLE = os.environ.get("HEARTBEATS_TABLE") or os.environ.get("HEARTBEAT_TABLE", "secod-nvr-site-heartbeats")
INCIDENTS_TABLE = os.environ.get("INCIDENTS_TABLE", "secod-nvr-incidents-log")
SENDER = os.environ["SENDER_EMAIL"]
SECRET = os.environ.get("ACTION_SECRET", "94f1b426").encode()

# Next backoff delay (in seconds) after sending alert stage 1, 2, 3, 4 (None = stop after 4th)
BACKOFF_DELAYS = {1: 900, 2: 1200, 3: 1800, 4: None}
STAGE_LABELS = {
    1: "Alert 1 of 4 (2 Missed Heartbeats)",
    2: "Alert 2 of 4 (+15 Min Follow-Up)",
    3: "Alert 3 of 4 (+20 Min Follow-Up)",
    4: "Alert 4 of 4 (Final +30 Min Offline Notice)",
}

def get_api_url():
    u = os.environ.get("ACTION_API_URL", "")
    return u if u else apigw.get_apis()["Items"][0]["ApiEndpoint"].rstrip("/") + "/action"

def sign(iid, act):
    return hmac.new(SECRET, f"{iid}:{act}".encode(), hashlib.sha256).hexdigest()[:16]

def lambda_handler(event, context):
    now_epoch = int(time.time())
    now_harare = datetime.now(ZoneInfo("Africa/Harare")).strftime("%d %b %Y, %H:%M:%S CAT")
    api_url = get_api_url()
    subs = ddb.scan(TableName=SUBS_TABLE).get("Items", [])

    for sub in subs:
        if sub.get("status", {}).get("S") != "ACTIVE":
            continue
        sid = sub["site_id"]["S"]
        addr = sub.get("address", {}).get("S", sid)
        owner = sub.get("owner_email", {}).get("S", SENDER)
        phone = sub.get("owner_phone", {}).get("S", "+263770000000")

        hb = ddb.get_item(TableName=HB_TABLE, Key={"site_id": {"S": sid}}).get("Item", {})
        if not hb:
            continue

        ttl = int(hb.get("ttl_epoch", {}).get("N", "0"))
        stage = int(hb.get("deadman_stage", {}).get("N", "0"))
        next_due = int(hb.get("next_alert_epoch", {}).get("N", "0"))

        if ttl >= now_epoch or stage >= 4:
            continue
        if stage > 0 and now_epoch < next_due:
            continue

        new_stage = stage + 1
        delay = BACKOFF_DELAYS[new_stage]
        new_next = (now_epoch + delay) if delay else 0
        iid = f"{sid}-OFFLINE-S{new_stage}-{now_epoch}"

        ddb.put_item(
            TableName=INCIDENTS_TABLE,
            Item={
                "incident_id": {"S": iid},
                "site_id": {"S": sid},
                "state": {"S": "PENDING_OWNER_ACK"},
                "severity": {"S": f"OFFLINE - {STAGE_LABELS[new_stage]}"},
                "address": {"S": addr},
                "owner_email": {"S": owner},
                "owner_phone": {"S": phone},
                "ai_summary": {"S": f"{STAGE_LABELS[new_stage]}: Edge appliance unreachable. Verify ZESA/ISP status or tap Dispatch if sabotage is suspected."},
                "evidence_json": {"S": "[]"},
                "created_at": {"S": now_harare}
            }
        )
        ddb.update_item(
            TableName=HB_TABLE,
            Key={"site_id": {"S": sid}},
            UpdateExpression="SET deadman_stage = :s, next_alert_epoch = :n",
            ExpressionAttributeValues={":s": {"N": str(new_stage)}, ":n": {"N": str(new_next)}}
        )

        q_dsp = urllib.parse.urlencode({"incident_id": iid, "site_id": sid, "action": "DISPATCH", "token": sign(iid, "DISPATCH")})
        dsp_url = f"{api_url}?{q_dsp}"
        next_note = f"Next reminder in {delay // 60} mins if still offline." if delay else "Final automated offline notice until connectivity resumes."

        subj = f"[SecOD OFFLINE - {STAGE_LABELS[new_stage]}] {addr}"
        html = f"""<div style="max-width:560px;margin:0 auto;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;background:#FFFFFF;border:1px solid #E2E8F0;border-radius:12px;overflow:hidden;">
          <div style="background:#0F172A;padding:18px 24px;border-bottom:4px solid #D97706;">
            <span style="color:#38BDF8;font-weight:800;font-size:20px;">SecOD</span>
            <span style="color:#94A3B8;font-size:12px;margin-left:8px;">Site Connectivity Monitor</span>
          </div>
          <div style="padding:24px;color:#1E293B;">
            <span style="display:inline-block;background:#D97706;color:#FFFFFF;font-size:11px;font-weight:700;padding:4px 10px;border-radius:999px;">{STAGE_LABELS[new_stage]}</span>
            <h2 style="margin:12px 0 8px;font-size:20px;color:#0F172A;">Edge Appliance &amp; NVR Offline</h2>
            <p style="font-size:14px;line-height:1.5;color:#334155;">No heartbeat received from <b>{addr}</b> (<code>{sid}</code>).<br><b>Checked:</b> {now_harare}<br><b>Schedule:</b> {next_note}</p>
            <p style="font-size:13px;color:#475569;background:#F8FAFC;padding:10px 12px;border-radius:6px;"><b>Owner Verification:</b> Confirm whether a prolonged ZESA blackout or ISP drop is affecting the property. No armed unit has been dispatched automatically.</p>
            <a href="{dsp_url}" style="display:block;text-align:center;background:#DC2626;color:#FFFFFF;text-decoration:none;padding:13px 12px;border-radius:8px;font-size:14px;font-weight:800;margin-top:16px;">Suspect Sabotage? Dispatch SECURICO Now</a>
          </div>
        </div>"""
        ses.send_email(
            Source=SENDER,
            Destination={"ToAddresses": [owner]},
            Message={"Subject": {"Data": subj}, "Body": {"Html": {"Data": html}}}
        )
    return {"statusCode": 200}
