import os, time, boto3
from datetime import datetime
from zoneinfo import ZoneInfo

REGION = os.environ.get("AWS_REGION", "af-south-1")
ddb = boto3.client("dynamodb", region_name=REGION)
ses = boto3.client("ses", region_name=REGION)

SUBS_TABLE = os.environ["SUBSCRIPTIONS_TABLE"]
HB_TABLE = os.environ.get("HEARTBEATS_TABLE") or os.environ.get("HEARTBEAT_TABLE", "secod-nvr-site-heartbeats")
SENDER = os.environ["SENDER_EMAIL"]
SECURICO_EMAIL = os.environ["SECURICO_DISPATCH_EMAIL"]

def lambda_handler(event, context):
    now_epoch = int(time.time())
    now_harare = datetime.now(ZoneInfo("Africa/Harare")).strftime("%d %b %Y, %H:%M:%S CAT")
    subs = ddb.scan(TableName=SUBS_TABLE).get("Items", [])

    for sub in subs:
        if sub.get("status", {}).get("S") != "ACTIVE":
            continue
        sid = sub["site_id"]["S"]
        addr = sub.get("address", {}).get("S", sid)
        owner = sub.get("owner_email", {}).get("S", SENDER)

        hb = ddb.get_item(TableName=HB_TABLE, Key={"site_id": {"S": sid}}).get("Item", {})
        ttl = int(hb.get("ttl_epoch", {}).get("N", "0"))
        if ttl < now_epoch:
            subj = f"[SecOD OFFLINE ALERT] Edge Appliance & NVR Unreachable at {addr}"
            html = f"""<div style="max-width:560px;margin:0 auto;font-family:sans-serif;background:#FFFFFF;border:1px solid #E2E8F0;border-radius:12px;overflow:hidden;">
              <div style="background:#0F172A;padding:18px 24px;border-bottom:4px solid #D97706;">
                <span style="color:#38BDF8;font-weight:800;font-size:20px;">SecOD</span>
                <span style="color:#94A3B8;font-size:12px;margin-left:8px;">Deadman Heartbeat Monitor</span>
              </div>
              <div style="padding:24px;color:#1E293B;">
                <span style="display:inline-block;background:#D97706;color:#FFFFFF;font-size:11px;font-weight:700;padding:4px 10px;border-radius:999px;">HEARTBEAT TIMEOUT</span>
                <h2 style="margin:12px 0 8px;font-size:20px;color:#0F172A;">Total Site Connectivity / Power Loss</h2>
                <p style="font-size:14px;line-height:1.5;color:#334155;">No heartbeat received from <b>{addr}</b> (<code>{sid}</code>) within the 180-second TTL window.<br><b>Checked:</b> {now_harare}</p>
                <p style="font-size:13px;color:#64748B;">Possible causes: prolonged ZESA + Mini-UPS depletion, 4G SIM exhaustion, or physical appliance tampering.</p>
              </div>
            </div>"""
            ses.send_email(
                Source=SENDER,
                Destination={"ToAddresses": [owner, SECURICO_EMAIL]},
                Message={"Subject": {"Data": subj}, "Body": {"Html": {"Data": html}}}
            )
    return {"statusCode": 200}
