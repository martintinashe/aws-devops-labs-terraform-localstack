from botocore.config import Config
import os, json, hmac, hashlib, boto3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

s3, ddb, ses, scheduler = boto3.client("s3", region_name="af-south-1", endpoint_url="https://s3.af-south-1.amazonaws.com", config=Config(signature_version="s3v4")), boto3.client("dynamodb"), boto3.client("ses"), boto3.client("scheduler")
bedrock = boto3.client("bedrock-runtime", region_name="us-east-1")

BUCKET = os.environ["EVIDENCE_BUCKET"]
SUBS_TABLE = os.environ["SUBSCRIPTIONS_TABLE"]
INCIDENTS_TABLE = os.environ["INCIDENTS_TABLE"]
SENDER = os.environ["SENDER_EMAIL"]
SECURICO_EMAIL = os.environ["SECURICO_DISPATCH_EMAIL"]
ACTION_API_URL = os.environ["ACTION_API_URL"]
ACTION_HANDLER_ARN = os.environ["ACTION_HANDLER_ARN"]
SCHEDULER_ROLE_ARN = os.environ["SCHEDULER_ROLE_ARN"]
SECRET = os.environ["ACTION_SECRET"].encode()
URL_TTL = int(os.environ.get("PRESIGNED_URL_TTL", "120"))

def is_armed(s=18, e=6):
    hr = datetime.now(ZoneInfo("Africa/Harare")).hour
    return (hr >= s or hr < e) if s > e else (s <= hr < e)

def triage(keys, sev, ai_meta):
    person = ai_meta.get("person_or_vehicle", False)
    dets = ", ".join([f"{d['label']}:{d['confidence']}" if isinstance(d,dict) else str(d) for d in ai_meta.get("detections",[])]) or ("person/vehicle" if person else "no person or vehicle")
    try:
        prompt = (
            f"You are SecOD, a friendly home and business security assistant in Harare, Zimbabwe. "
            f"A camera alert ({sev}) just triggered. Local edge AI detected: {dets}. "
            f"Look at the attached pre-cut camera snapshot and write a clear, reassuring, plain-English 2-sentence summary for the property owner. "
            f"Start with a bold threat rating (**HIGH THREAT**, **MODERATE THREAT**, or **LOW THREAT**), describe what is visible in the photo in everyday words (no technical jargon or JSON), and advise whether to dispatch SECURICO."
        )
        content = [{"text": prompt}]
        for k in keys[:2]:
            content.append({"image": {"format": "jpeg", "source": {"bytes": s3.get_object(Bucket=BUCKET, Key=k)["Body"].read()}}})
        r = bedrock.converse(modelId="amazon.nova-lite-v1:0", messages=[{"role": "user", "content": content}], inferenceConfig={"maxTokens": 140, "temperature": 0.2})
        return r["output"]["message"]["content"][0]["text"].replace("**", "")
    except Exception:
        if person:
            return f"ELEVATED THREAT: Local camera AI spotted a {dets} right before the camera went offline ({sev}). Check the snapshot below and tap Dispatch SECURICO Now if you do not recognize them."
        return f"LOW-TO-MODERATE THREAT: Camera went offline ({sev}) with no person or vehicle visible in the final frame (possible power/Wi-Fi dip). Check the snapshot below to confirm."

def sign(iid, act):
    return hmac.new(SECRET, f"{iid}:{act}".encode(), hashlib.sha256).hexdigest()[:16]

def lambda_handler(event, context):
    for rec in event["Records"]:
        msg = json.loads(rec["body"])
        iid, sid, sev = msg["incident_id"], msg["site_id"], msg["severity"]
        motion, ai_meta = bool(msg.get("neighbor_motion", False)), msg.get("edge_ai", {})

        t = ddb.get_item(TableName=SUBS_TABLE, Key={"site_id": {"S": sid}}).get("Item", {})
        status = t.get("status", {}).get("S", "SUSPENDED")
        tier = int(t.get("tier", {}).get("N", "1"))
        owner = t.get("owner_email", {}).get("S", SENDER)
        addr = t.get("address", {}).get("S", sid)
        if status == "SUSPENDED":
            return

        links, imgs, clip = [], [], ""
        for ev in msg.get("evidence", []):
            u = s3.generate_presigned_url("get_object", Params={"Bucket": BUCKET, "Key": ev["s3_key"]}, ExpiresIn=URL_TTL)
            links.append(f"<li style='margin-bottom:6px;'><b>{ev['role']} ({ev['cam_id']}):</b> <a href='{u}' style='color:#2563EB;font-weight:600;'>View Evidence Upload &rarr;</a></li>")
            if ev["role"] == "precut_image":
                imgs.append(ev["s3_key"])
            elif ev["role"] == "neighbor_clip" and not clip:
                clip = ev["s3_key"]

        summary = triage(imgs, sev, ai_meta) if (tier in (2, 3) and imgs) else "Tier 1 Self-Monitored."
        armed = is_armed(int(t.get("armed_start", {}).get("N", "18")), int(t.get("armed_end", {}).get("N", "6")))
        imm = (tier in (2, 3) and armed and sev == "CRITICAL - MULTI CAM")

        ddb.put_item(TableName=INCIDENTS_TABLE, Item={"incident_id": {"S": iid}, "site_id": {"S": sid}, "severity": {"S": sev}, "state": {"S": "DISPATCHED" if imm else "PENDING_OWNER_ACK"}, "neighbor_motion": {"BOOL": motion}, "corroboration_s3_key": {"S": clip}, "evidence_json": {"S": json.dumps(msg.get("evidence", []))}, "ai_summary": {"S": summary}})

        if not imm and tier in (2, 3) and armed and sev == "CRITICAL - CAM CUT":
            fa = (datetime.now(timezone.utc) + timedelta(seconds=60)).strftime("%Y-%m-%dT%H:%M:%S")
            scheduler.create_schedule(Name=f"secod-{iid[:28]}", ScheduleExpression=f"at({fa})", FlexibleTimeWindow={"Mode": "OFF"}, ActionAfterCompletion="DELETE", Target={"Arn": ACTION_HANDLER_ARN, "RoleArn": SCHEDULER_ROLE_ARN, "Input": json.dumps({"source": "scheduler_timeout", "incident_id": iid, "site_id": sid})})

        d1 = f"{ACTION_API_URL}?incident_id={iid}&site_id={sid}&action=DISMISS&token={sign(iid, 'DISMISS')}"
        d2 = f"{ACTION_API_URL}?incident_id={iid}&site_id={sid}&action=DISPATCH&token={sign(iid, 'DISPATCH')}"
        btn_dismiss = f"<a href='{d1}' style='display:inline-block;background:#334155;color:#FFFFFF;text-decoration:none;font-weight:700;font-size:14px;padding:12px 18px;border-radius:8px;margin:6px 8px 6px 0;'>Dismiss Alert (Safe)</a>"
        btn_dispatch = f"<a href='{d2}' style='display:inline-block;background:#DC2626;color:#FFFFFF;text-decoration:none;font-weight:700;font-size:14px;padding:12px 18px;border-radius:8px;margin:6px 8px 6px 0;'>Dispatch SECURICO Now</a>"
        act_html = "<p style='font-weight:700;color:#DC2626;'>STATUS: SecOD Automated SECURICO Dispatch Sent.</p>" if imm else f"<div style='margin-top:18px;'>{btn_dismiss}{btn_dispatch}</div>"
        html = f"<div style='max-width:600px;margin:0 auto;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;background:#F8FAFC;border:1px solid #E2E8F0;border-radius:12px;overflow:hidden;'><div style='background:#0F172A;padding:18px 24px;border-bottom:4px solid #DC2626;'><div style='color:#38BDF8;font-weight:800;font-size:20px;'>SecOD <span style='color:#94A3B8;font-weight:400;font-size:13px;'>| AI-Verified Security on Demand</span></div></div><div style='padding:24px;background:#FFFFFF;'><span style='display:inline-block;background:#DC2626;color:#FFFFFF;font-size:11px;font-weight:700;padding:4px 10px;border-radius:999px;text-transform:uppercase;'>{sev}</span><h2 style='margin:12px 0 10px;color:#0F172A;font-size:20px;'>{sid} &mdash; {addr}</h2><p style='font-size:14px;color:#475569;'><b>Tier:</b> Tier {tier} | <b>Armed Window:</b> {armed} | <b>Neighbor Motion:</b> {motion}</p><div style='background:#F8FAFC;border-left:4px solid #2563EB;padding:12px 16px;margin:14px 0;border-radius:6px;'><p style='margin:0 0 8px;font-size:14px;'><b>AI Threat Triage:</b> {summary}</p><ul style='margin:0;padding-left:18px;'>{''.join(links)}</ul></div>{act_html}</div><div style='background:#F1F5F9;padding:12px 24px;font-size:11px;color:#64748B;'>SecOD Edge-to-Cloud Armed Response Platform &bull; Harare, Zimbabwe</div></div>"

        ses.send_email(Source=SENDER, Destination={"ToAddresses": [owner, SECURICO_EMAIL] if imm else [owner]}, Message={"Subject": {"Data": f"SecOD | [{sev}] {sid}"}, "Body": {"Html": {"Data": html}}})
