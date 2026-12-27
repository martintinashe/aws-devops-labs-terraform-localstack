import os, json, time, hmac, hashlib, boto3
from datetime import datetime
from zoneinfo import ZoneInfo
from botocore.config import Config

ep = "https://" + "s3.af-south-1." + "amazonaws.com"
s3 = boto3.client("s3", region_name="af-south-1", endpoint_url=ep, config=Config(signature_version="s3v4"))
ddb = boto3.client("dynamodb")
ses = boto3.client("ses")

INCIDENTS_TABLE = os.environ["INCIDENTS_TABLE"]
SUBS_TABLE = os.environ["SUBSCRIPTIONS_TABLE"]
BUCKET = os.environ["EVIDENCE_BUCKET"]
SENDER = os.environ["SENDER_EMAIL"]
SECURICO_EMAIL = os.environ["SECURICO_DISPATCH_EMAIL"]
SECURICO_PHONE = os.environ.get("SECURICO_PHONE", "+263242621956")
ACTION_API_URL = os.environ.get("ACTION_API_URL") or (boto3.client("apigatewayv2").get_apis()["Items"][0]["ApiEndpoint"] + "/action")
SECRET = os.environ["ACTION_SECRET"].encode()
URL_TTL = int(os.environ.get("PRESIGNED_URL_TTL", "900"))

def sign(iid, act):
    return hmac.new(SECRET, f"{iid}:{act}".encode(), hashlib.sha256).hexdigest()[:16]

def harare_now():
    return datetime.now(ZoneInfo("Africa/Harare")).strftime("%d %b %Y, %H:%M:%S CAT")

def html_page(code, badge, color, title, msg, extra_html=""):
    body = f"""<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>SecOD | {title}</title></head>
<body style="margin:0;padding:24px;background:#0F172A;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;color:#1E293B;">
<div style="max-width:480px;margin:30px auto;background:#FFFFFF;border-radius:14px;overflow:hidden;box-shadow:0 20px 40px rgba(0,0,0,0.35);">
  <div style="background:#0F172A;padding:18px 24px;border-bottom:3px solid {color};">
    <span style="color:#38BDF8;font-weight:800;font-size:18px;letter-spacing:0.5px;">SecOD</span>
    <span style="color:#94A3B8;font-size:12px;margin-left:8px;">AI-Verified Security on Demand</span>
  </div>
  <div style="padding:28px 24px;">
    <span style="display:inline-block;background:{color};color:#FFFFFF;font-size:11px;font-weight:700;padding:5px 12px;border-radius:999px;letter-spacing:0.6px;text-transform:uppercase;">{badge}</span>
    <h2 style="margin:14px 0 10px;font-size:22px;color:#0F172A;">{title}</h2>
    <p style="margin:0 0 18px;font-size:15px;line-height:1.6;color:#475569;">{msg}</p>
    {extra_html}
    <div style="margin-top:22px;padding-top:14px;border-top:1px solid #E2E8F0;font-size:12px;color:#94A3B8;">Timestamp: {harare_now()}</div>
  </div>
</div></body></html>"""
    return {"statusCode": code, "headers": {"Content-Type": "text/html; charset=utf-8"}, "body": body}

def email_wrap(badge, color, heading, inner_html):
    return f"""<div style="max-width:600px;margin:0 auto;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;background:#F8FAFC;border:1px solid #E2E8F0;border-radius:12px;overflow:hidden;">
  <div style="background:#0F172A;padding:18px 24px;border-bottom:4px solid {color};">
    <div style="color:#38BDF8;font-weight:800;font-size:20px;">SecOD <span style="color:#94A3B8;font-weight:400;font-size:13px;">| AI-Verified Security on Demand</span></div>
  </div>
  <div style="padding:24px;background:#FFFFFF;">
    <span style="display:inline-block;background:{color};color:#FFFFFF;font-size:11px;font-weight:700;padding:4px 10px;border-radius:999px;text-transform:uppercase;">{badge}</span>
    <h2 style="margin:12px 0 14px;color:#0F172A;font-size:20px;">{heading}</h2>
    {inner_html}
  </div>
  <div style="background:#F1F5F9;padding:12px 24px;font-size:11px;color:#64748B;">SecOD Edge-to-Cloud Armed Response Platform &bull; Harare, Zimbabwe</div>
</div>"""

def btn(url, label, bg):
    return f"<a href='{url}' style='display:inline-block;background:{bg};color:#FFFFFF;text-decoration:none;font-weight:700;font-size:14px;padding:12px 18px;border-radius:8px;margin:6px 8px 6px 0;'>{label}</a>"

def trigger_securico(iid, sid, reason):
    sub = ddb.get_item(TableName=SUBS_TABLE, Key={"site_id": {"S": sid}}).get("Item", {})
    tier = int(sub.get("tier", {}).get("N", "1"))
    addr = sub.get("address", {}).get("S", sid)
    phone = sub.get("owner_phone", {}).get("S", "+263771234567")
    inc = ddb.get_item(TableName=INCIDENTS_TABLE, Key={"incident_id": {"S": iid}}).get("Item", {})
    cur = inc.get("state", {}).get("S", "")
    if cur in ("DISPATCHED", "CONFIRMED_EN_ROUTE", "DISMISSED_BY_OWNER", "STAND_DOWN_BY_OWNER"):
        return html_page(200, "ALREADY PROCESSED", "#64748B", "Incident Already Resolved", f"Incident <b>{iid}</b> is already in state <b>{cur}</b>.")

    ddb.update_item(TableName=INCIDENTS_TABLE, Key={"incident_id": {"S": iid}}, UpdateExpression="SET #st = :s, dispatch_reason = :r, dispatched_at = :t", ExpressionAttributeNames={"#st": "state"}, ExpressionAttributeValues={":s": {"S": "DISPATCHED"}, ":r": {"S": reason}, ":t": {"N": str(int(time.time()))}})

    ev_list = json.loads(inc.get("evidence_json", {}).get("S", "[]"))
    for e in ev_list:
        try:
            s3.put_object_tagging(Bucket=BUCKET, Key=e["s3_key"], Tagging={"TagSet": [{"Key": "retention", "Value": "7d"}]})
        except Exception as tag_err:
            print("Tagging note:", tag_err)
    ai_txt = inc.get("ai_summary", {}).get("S", "See attached evidence links.")
    links = [f"<li style='margin-bottom:6px;'><b>{e['role']} ({e['cam_id']}):</b> <a href='{s3.generate_presigned_url('get_object', Params={'Bucket': BUCKET, 'Key': e['s3_key']}, ExpiresIn=URL_TTL)}' style='color:#2563EB;font-weight:600;'>Open Evidence Upload &rarr;</a></li>" for e in ev_list]
    ev_html = f"<div style='background:#F8FAFC;border-left:4px solid #2563EB;padding:12px 16px;margin:14px 0;border-radius:6px;'><p style='margin:0 0 8px;font-size:14px;'><b>AI Threat Triage:</b> {ai_txt}</p><ul style='margin:0;padding-left:18px;'>{''.join(links)}</ul></div>" if links else ""

    confirm_url = f"{ACTION_API_URL}?incident_id={iid}&site_id={sid}&action=CONFIRM_DISPATCH&token={sign(iid, 'CONFIRM_DISPATCH')}"
    ops_html = f"<div style='margin-top:18px;'>{btn(confirm_url, 'Confirm Dispatch (Mobilize Unit)', '#16A34A')}{btn(f'tel:{phone}', f'Call Customer ({phone})', '#1E293B')}</div>"
    ticket_body = email_wrap("ARMED DISPATCH TICKET", "#DC2626", f"SECURICO Control-Room Dispatch &mdash; {sid}", f"<p style='font-size:15px;color:#334155;'><b>Location:</b> {addr}<br><b>Subscription:</b> Tier {tier} | <b>Trigger:</b> {reason}</p>{ev_html}{ops_html}")

    ses.send_email(Source=SENDER, Destination={"ToAddresses": [SECURICO_EMAIL]}, Message={"Subject": {"Data": f"SecOD | [SECURICO DISPATCH TICKET] {sid} - {reason}"}, "Body": {"Html": {"Data": ticket_body}}})
    return html_page(200, "DISPATCH SENT", "#DC2626", "SECURICO Control Room Alerted", f"An emergency dispatch ticket with your live camera evidence has been sent to <b>SECURICO Control Room</b> for <b>{addr}</b>.", btn(f"tel:{SECURICO_PHONE}", f"Call Control Room ({SECURICO_PHONE})", "#1E293B"))

def lambda_handler(event, context):
    if event.get("source") == "scheduler_timeout":
        iid, sid = event["incident_id"], event["site_id"]
        inc = ddb.get_item(TableName=INCIDENTS_TABLE, Key={"incident_id": {"S": iid}}).get("Item", {})
        if inc.get("state", {}).get("S") == "PENDING_OWNER_ACK" and inc.get("neighbor_motion", {}).get("BOOL", False):
            return trigger_securico(iid, sid, "60s Owner Timeout + Neighbor Motion")
        return {"statusCode": 200, "body": "No auto-escalation required."}

    p = event.get("queryStringParameters") or {}
    iid, sid, act, tok = p.get("incident_id", ""), p.get("site_id", ""), p.get("action", "").upper(), p.get("token", "")
    if not hmac.compare_digest(tok, sign(iid, act)):
        return html_page(403, "SECURITY BLOCKED", "#DC2626", "Invalid or Expired Action Token", "This SecOD action link could not be verified. Please use the latest alert email or call the control room directly.")

    if act == "DISMISS":
        ddb.update_item(TableName=INCIDENTS_TABLE, Key={"incident_id": {"S": iid}}, UpdateExpression="SET #st = :s", ExpressionAttributeNames={"#st": "state"}, ExpressionAttributeValues={":s": {"S": "DISMISSED_BY_OWNER"}})
        return html_page(200, "ALERT DISMISSED", "#16A34A", "Alert Dismissed &mdash; No Dispatch Sent", f"Incident <b>{iid}</b> has been marked safe by the property owner. No armed response vehicle was mobilized and <b>$0.00</b> was billed.")

    if act == "DISPATCH":
        return trigger_securico(iid, sid, "Owner Manual Dispatch Request")

    if act == "CONFIRM_DISPATCH":
        sub = ddb.get_item(TableName=SUBS_TABLE, Key={"site_id": {"S": sid}}).get("Item", {})
        addr = sub.get("address", {}).get("S", sid)
        owner = sub.get("owner_email", {}).get("S", SENDER)
        phone = sub.get("owner_phone", {}).get("S", "+263771234567")
        ddb.update_item(TableName=INCIDENTS_TABLE, Key={"incident_id": {"S": iid}}, UpdateExpression="SET #st = :s, confirmed_at = :t", ExpressionAttributeNames={"#st": "state"}, ExpressionAttributeValues={":s": {"S": "CONFIRMED_EN_ROUTE"}, ":t": {"N": str(int(time.time()))}})
        cancel_url = f"{ACTION_API_URL}?incident_id={iid}&site_id={sid}&action=CANCEL_DISPATCH&token={sign(iid, 'CANCEL_DISPATCH')}"
        cust_inner = f"<p style='font-size:15px;color:#334155;'>SECURICO Control Room has confirmed your request for <b>{addr}</b>. An armed response unit is now en route.</p><div style='margin:18px 0;'>{btn(cancel_url, 'Cancel Dispatch (Stand Down Unit)', '#DC2626')}{btn(f'tel:{SECURICO_PHONE}', f'Call Control Room ({SECURICO_PHONE})', '#1E293B')}</div><p style='font-size:12px;color:#64748B;background:#F8FAFC;padding:10px 12px;border-radius:6px;'><b>Stand-Down Policy:</b> Free within 5 mins &bull; $15 USD (5&ndash;15 mins en route) &bull; $25 USD (15+ mins recall) vs. $35 USD uncancelled false-arrival fee.</p>"
        ses.send_email(Source=SENDER, Destination={"ToAddresses": [owner]}, Message={"Subject": {"Data": f"SecOD | [DISPATCH CONFIRMED] SECURICO En Route to {sid}"}, "Body": {"Html": {"Data": email_wrap("UNIT EN ROUTE", "#16A34A", "SECURICO Armed Response Confirmed", cust_inner)}}})
        return html_page(200, "UNIT MOBILIZED", "#16A34A", "Dispatch Confirmed — Customer Notified", f"SECURICO response unit logged as en route to {addr}. A confirmation email with direct control-room contact has been sent to the property owner.", btn(f"tel:{phone}", f"Call Customer ({phone})", "#1E293B"))
    if act == "CANCEL_DISPATCH":
        inc = ddb.get_item(TableName=INCIDENTS_TABLE, Key={"incident_id": {"S": iid}}).get("Item", {})
        if inc.get("state", {}).get("S") not in ("DISPATCHED", "CONFIRMED_EN_ROUTE"):
            return html_page(400, "NO ACTIVE DISPATCH", "#64748B", "No Active Unit to Stand Down", "This incident is not currently dispatched or has already been stood down.")
        disp_ts = int(inc.get("dispatched_at", {}).get("N", "0"))
        elapsed = (int(time.time()) - disp_ts) if disp_ts else 0
        if elapsed <= 300:
            fee, tier_msg = 0, "$0.00 USD (Cancelled within 5-minute free grace window)"
        elif elapsed <= 900:
            fee, tier_msg = 15, "$15.00 USD en-route stand-down fee (5-15 mins after dispatch)"
        else:
            fee, tier_msg = 25, "$25.00 USD late recall fee (15+ mins - saves $35 full false-callout fee)"
        sub = ddb.get_item(TableName=SUBS_TABLE, Key={"site_id": {"S": sid}}).get("Item", {})
        addr = sub.get("address", {}).get("S", sid)
        owner = sub.get("owner_email", {}).get("S", SENDER)
        ddb.update_item(TableName=INCIDENTS_TABLE, Key={"incident_id": {"S": iid}}, UpdateExpression="SET #st = :s, stand_down_fee_usd = :f", ExpressionAttributeNames={"#st": "state"}, ExpressionAttributeValues={":s": {"S": "STAND_DOWN_BY_OWNER"}, ":f": {"N": str(fee)}})
        ddb.update_item(TableName=SUBS_TABLE, Key={"site_id": {"S": sid}}, UpdateExpression="ADD false_dispatch_count :inc, penalty_balance_usd :fee", ExpressionAttributeValues={":inc": {"N": "1"}, ":fee": {"N": str(fee)}})
        sd_inner = f"Property owner cancelled the SECURICO response for {addr} (Incident {iid}). Control room: stand down response unit.<p style='background:#FEF3C7;border-left:4px solid #D97706;padding:12px 14px;border-radius:6px;font-size:14px;color:#92400E;'>Billing Summary: {tier_msg}"
        ses.send_email(Source=SENDER, Destination={"ToAddresses": [SECURICO_EMAIL, owner]}, Message={"Subject": {"Data": f"SecOD | [STAND DOWN - CANCELLED] {sid}"}, "Body": {"Html": {"Data": email_wrap("STAND DOWN ISSUED", "#D97706", "SECURICO Response Cancelled", sd_inner)}}})
        return html_page(200, "STAND DOWN CONFIRMED", "#D97706", "SECURICO Unit Stood Down", f"Control room stood down unit for {addr}. Billing: {tier_msg}")
        return html_page(400, "INVALID REQUEST", "#64748B", "Unsupported Action", "The requested SecOD action is not recognized.")
