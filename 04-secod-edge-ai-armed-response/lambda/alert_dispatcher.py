import os, json, hmac, hashlib, urllib.parse, boto3
from datetime import datetime, timezone
from botocore.config import Config

REGION = os.environ.get("AWS_REGION", "af-south-1")
s3 = boto3.client("s3", region_name=REGION, endpoint_url=f"https://s3.{REGION}." + "amazonaws.com", config=Config(signature_version="s3v4"))
ddb = boto3.client("dynamodb", region_name=REGION)
ses = boto3.client("ses", region_name=REGION)
bedrock = boto3.client("bedrock-runtime", region_name="us-east-1")

BUCKET = os.environ["EVIDENCE_BUCKET"]
SUBS_TABLE = os.environ["SUBSCRIPTIONS_TABLE"]
INCIDENTS_TABLE = os.environ["INCIDENTS_TABLE"]
SENDER = os.environ["SENDER_EMAIL"]
API_URL = os.environ["ACTION_API_URL"]
SECRET = os.environ["ACTION_SECRET"].encode()

def sign(iid, act):
    return hmac.new(SECRET, f"{iid}:{act}".encode(), hashlib.sha256).hexdigest()[:16]

def presign(key):
    return s3.generate_presigned_url("get_object", Params={"Bucket": BUCKET, "Key": key}, ExpiresIn=900)

def triage(imgs, sev, ai_meta):
    raw_dets = [f"{d['label']}:{d['confidence']}" if isinstance(d, dict) else str(d) for d in ai_meta.get("detections", [])]
    dets = ", ".join(raw_dets) or ("person/vehicle" if ai_meta.get("person_or_vehicle") else "no person or vehicle")
    prompt = (
        f"Security triage for Harare property. Event: {sev}. Edge AI detected: {dets}. "
        "Return ONLY valid JSON with keys: risk_level (HIGH, MEDIUM, or LOW), "
        "suspect_vehicle (clothing colors, headwear, carried items, or vehicle color/type, or 'None visible'), "
        "and summary (2 concise plain-English sentences on visual risk for armed response)."
    )
    try:
        content = [{"text": prompt}]
        for key in imgs[:2]:
            obj = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
            content.append({"image": {"format": "jpeg", "source": {"bytes": obj}}})
        res = bedrock.converse(
            modelId="us.us.amazon.nova-lite-v1:0",
            messages=[{"role": "user", "content": content}],
            inferenceConfig={"maxTokens": 180, "temperature": 0.1}
        )
        txt = res["output"]["message"]["content"][0]["text"].strip()
        clean = txt.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
        try:
            parsed = json.loads(clean)
            risk = parsed.get("risk_level", "HIGH")
            desc = parsed.get("suspect_vehicle", "None visible")
            summ = parsed.get("summary", clean)
            return f"[{risk} RISK] {summ} (Descriptors: {desc})"
        except Exception as e:
        print("Bedrock err:", repr(e))
            return clean
    except Exception as e:
        print("Bedrock triage error:", repr(e))
        return f"Camera alert ({sev}). Edge AI analysis detected: {dets}. Review the attached snapshot and confirm whether to dispatch armed response."

def lambda_handler(event, context):
    for rec in event.get("Records", []):
        msg = json.loads(rec["body"])
        iid = msg["incident_id"]
        sid = msg["site_id"]
        sev = msg.get("severity", "CRITICAL - CAM CUT")
        if msg.get("power_status") == "ZESA_GRID_DOWN" and not msg.get("edge_ai", {}).get("person_or_vehicle", False):
            sev = "ADVISORY - ZESA GRID OUTAGE"

        sub = ddb.get_item(TableName=SUBS_TABLE, Key={"site_id": {"S": sid}}).get("Item", {})
        if not sub or sub.get("status", {}).get("S") != "ACTIVE":
            continue

        owner_email = sub["owner_email"]["S"]
        owner_phone = sub.get("owner_phone", {}).get("S", "+263770000000")
        addr = sub.get("address", {}).get("S", sid)
        tier = int(sub.get("tier", {}).get("N", "1"))

        imgs, links_html = [], ""
        for ev in msg.get("evidence", []):
            key = ev["s3_key"]
            url = presign(key)
            if ev.get("role") == "precut_image":
                imgs.append(key)
                links_html += f'<a href="{url}" style="display:inline-block;margin:4px 6px 4px 0;padding:8px 12px;background:#1E293B;color:#38BDF8;text-decoration:none;border-radius:6px;font-size:12px;font-weight:700;">View Pre-Cut Frame ({ev.get("cam_id","cam")})</a>'
            else:
                links_html += f'<a href="{url}" style="display:inline-block;margin:4px 0;padding:8px 12px;background:#1E293B;color:#38BDF8;text-decoration:none;border-radius:6px;font-size:12px;font-weight:700;">Watch Neighbor Clip (.mp4)</a>'

        ai_meta = msg.get("edge_ai", {})
        summary = triage(imgs, sev, ai_meta)

        q_dismiss = urllib.parse.urlencode({"incident_id": iid, "site_id": sid, "action": "DISMISS", "token": sign(iid, "DISMISS")})
        q_dispatch = urllib.parse.urlencode({"incident_id": iid, "site_id": sid, "action": "DISPATCH", "token": sign(iid, "DISPATCH")})
        dismiss_url = f"{API_URL}?{q_dismiss}"
        dispatch_url = f"{API_URL}?{q_dispatch}"

        ddb.put_item(
            TableName=INCIDENTS_TABLE,
            Item={
                "incident_id": {"S": iid},
                "site_id": {"S": sid},
                "state": {"S": "PENDING_OWNER_ACK"},
                "severity": {"S": sev},
                "address": {"S": addr},
                "owner_email": {"S": owner_email},
                "owner_phone": {"S": owner_phone},
                "tier": {"N": str(tier)},
                "ai_summary": {"S": summary},
                "evidence_json": {"S": json.dumps(msg.get("evidence", []))},
                "created_at": {"S": datetime.now(timezone.utc).isoformat()}
            }
        )

        badge_bg = "#D97706" if "ADVISORY" in sev else "#DC2626"
        html = f"""<!DOCTYPE html><html><body style="margin:0;padding:16px;background:#0F172A;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;">
<div style="max-width:560px;margin:0 auto;background:#FFFFFF;border-radius:14px;overflow:hidden;box-shadow:0 16px 36px rgba(0,0,0,0.4);">
  <div style="background:#0F172A;padding:18px 24px;border-bottom:3px solid #38BDF8;">
    <span style="color:#38BDF8;font-weight:800;font-size:20px;">SecOD</span>
    <span style="color:#94A3B8;font-size:12px;margin-left:8px;">AI-Verified Security Alert</span>
  </div>
  <div style="padding:24px;color:#1E293B;">
    <span style="display:inline-block;background:{badge_bg};color:#FFFFFF;font-size:11px;font-weight:800;padding:4px 10px;border-radius:999px;letter-spacing:0.5px;">{sev}</span>
    <h2 style="margin:12px 0 6px;font-size:20px;color:#0F172A;">Camera Tamper / Cut Detected</h2>
    <p style="margin:0 0 14px;font-size:13px;color:#475569;"><b>Site:</b> {addr} ({sid})<br><b>Incident ID:</b> {iid}</p>
    <div style="background:#F8FAFC;border-left:4px solid #0284C7;padding:12px 14px;border-radius:6px;margin-bottom:16px;">
      <div style="font-size:11px;font-weight:800;color:#0284C7;text-transform:uppercase;margin-bottom:4px;">AI Visual Triage Summary</div>
      <div style="font-size:14px;line-height:1.45;color:#0F172A;">{summary}</div>
    </div>
    <div style="margin-bottom:20px;">{links_html}</div>
    <table width="100%" cellpadding="0" cellspacing="0"><tr>
      <td width="48%" style="padding-right:6px;">
        <a href="{dismiss_url}" style="display:block;text-align:center;background:#E2E8F0;color:#1E293B;text-decoration:none;padding:13px 10px;border-radius:8px;font-size:14px;font-weight:700;">Dismiss Alert</a>
      </td>
      <td width="52%" style="padding-left:6px;">
        <a href="{dispatch_url}" style="display:block;text-align:center;background:#DC2626;color:#FFFFFF;text-decoration:none;padding:13px 10px;border-radius:8px;font-size:14px;font-weight:800;">Dispatch SECURICO Now</a>
      </td>
    </tr></table>
    <p style="margin:16px 0 0;font-size:11px;color:#64748B;text-align:center;">Evidence links expire in 15 minutes. Clicking Dispatch preserves footage for 7 days and notifies SECURICO Control Room.</p>
  </div>
</div></body></html>"""

        ses.send_email(
            Source=SENDER,
            Destination={"ToAddresses": [owner_email]},
            Message={
                "Subject": {"Data": f"[SecOD ALERT] {sev} at {addr}"},
                "Body": {"Html": {"Data": html}}
            }
        )
    return {"statusCode": 200}
