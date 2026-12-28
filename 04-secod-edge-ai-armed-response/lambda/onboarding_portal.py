import os, json, urllib.parse, boto3

ddb = boto3.client("dynamodb")
ses = boto3.client("ses")

SUBS_TABLE = os.environ["SUBSCRIPTIONS_TABLE"]
BUCKET = os.environ["EVIDENCE_BUCKET"]
SQS_URL = os.environ["SQS_FIFO_URL"]
TENANT_ROLE_ARN = os.environ["TENANT_ROLE_ARN"]
ADMIN_PIN = os.environ["ACTION_SECRET"]

def page(title, body_html, status=200):
    html = f"""<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width,initial-scale=1"><title>SecOD | {title}</title></head>
<body style="margin:0;padding:20px;background:#0F172A;font-family:-apple-system,BlinkMacSystemFont,Segoe UI,Roboto,sans-serif;color:#1E293B;">
<div style="max-width:540px;margin:20px auto;background:#FFFFFF;border-radius:14px;overflow:hidden;box-shadow:0 20px 40px rgba(0,0,0,0.4);">
  <div style="background:#0F172A;padding:18px 24px;border-bottom:3px solid #38BDF8;">
    <span style="color:#38BDF8;font-weight:800;font-size:20px;">SecOD</span>
    <span style="color:#94A3B8;font-size:13px;margin-left:8px;">Client &amp; Edge Appliance Onboarding</span>
  </div>
  <div style="padding:24px;">{body_html}</div>
</div></body></html>"""
    return {"statusCode": status, "headers": {"Content-Type": "text/html; charset=utf-8"}, "body": html}

def render_form(err=""):
    alert = f"<div style='background:#FEE2E2;color:#991B1B;padding:10px 14px;border-radius:8px;margin-bottom:14px;font-size:13px;'><b>Error:</b> {err}</div>" if err else ""
    inp = "width:100%;padding:10px 12px;margin:4px 0 12px;border:1px solid #CBD5E1;border-radius:8px;font-size:14px;box-sizing:border-box;"
    lbl = "font-size:12px;font-weight:700;color:#334155;text-transform:uppercase;"
    form = f"""{alert}<form method="POST" action="/onboard">
      <label style="{lbl}">Site ID (Unique Slug)</label>
      <input name="site_id" placeholder="e.g. harare-borrowdale-02" required style="{inp}">
      <label style="{lbl}">Property Street Address</label>
      <input name="address" placeholder="e.g. 22 Samora Machel Ave, Harare" required style="{inp}">
      <label style="{lbl}">Customer Email (For Alerts &amp; Receipts)</label>
      <input type="email" name="owner_email" placeholder="client@example.com" required style="{inp}">
      <label style="{lbl}">Customer Mobile (+263)</label>
      <input name="owner_phone" placeholder="+263771234567" required style="{inp}">
      <label style="{lbl}">Subscription Tier</label>
      <select name="tier" style="{inp}">
        <option value="1">Tier 1 &mdash; $12/mo (Pay-As-You-Dispatch $35/callout)</option>
        <option value="2">Tier 2 &mdash; $25/mo (Includes 1 Armed Callout + Auto-Escalation)</option>
        <option value="3">Tier 3 &mdash; $55/mo (Commercial Priority + Multi-Cam Immediate Dispatch)</option>
      </select>
      <label style="{lbl}">Technician Onboarding PIN</label>
      <input type="password" name="pin" placeholder="Enter SecOD Admin PIN" required style="{inp}">
      <button type="submit" style="width:100%;background:#0284C7;color:#FFFFFF;border:none;padding:13px;border-radius:8px;font-size:15px;font-weight:700;cursor:pointer;">Register Client &amp; Generate Pi Config</button>
    </form>"""
    return page("Onboard New Site", form)

def lambda_handler(event, context):
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    if method == "GET":
        return render_form()

    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        import base64
        raw = base64.b64decode(raw).decode("utf-8")
    data = {k: v[0].strip() for k, v in urllib.parse.parse_qs(raw).items()}

    if data.get("pin") != ADMIN_PIN:
        return render_form("Invalid Technician Onboarding PIN.")

    sid = data.get("site_id", "").lower().replace(" ", "-")
    addr = data.get("address", "")
    email = data.get("owner_email", "")
    phone = data.get("owner_phone", "")
    tier = int(data.get("tier", "1"))

    ddb.put_item(
        TableName=SUBS_TABLE,
        Item={
            "site_id": {"S": sid},
            "address": {"S": addr},
            "owner_email": {"S": email},
            "owner_phone": {"S": phone},
            "tier": {"N": str(tier)},
            "status": {"S": "ACTIVE"},
            "armed_hours": {"S": "00:00-23:59"},
            "monthly_callouts": {"N": "0"},
            "false_dispatch_count": {"N": "0"},
            "penalty_balance_usd": {"N": "0"}
        }
    )

    ses_note = ""
    try:
        ses.verify_email_identity(EmailAddress=email)
        ses_note = f"An AWS SES verification email has been sent to <b>{email}</b> &mdash; ask the client to click the link to activate alerts."
    except Exception as e:
        ses_note = f"SES check: {e}"

    env_cfg = f"""SITE_ID={sid}
AWS_DEFAULT_REGION=af-south-1
EVIDENCE_BUCKET={BUCKET}
SQS_FIFO_URL={SQS_URL}
SECOD_TENANT_ROLE_ARN={TENANT_ROLE_ARN}"""

    ok_html = f"""<span style="display:inline-block;background:#16A34A;color:#fff;font-size:11px;font-weight:700;padding:4px 10px;border-radius:999px;">SITE ACTIVATED</span>
    <h2 style="margin:12px 0 8px;color:#0F172A;">{sid} Registered</h2>
    <p style="font-size:14px;color:#475569;"><b>Address:</b> {addr}<br><b>Owner:</b> {email} ({phone}) | <b>Tier:</b> Tier {tier}</p>
    <p style="font-size:13px;background:#FEF3C7;color:#92400E;padding:10px 12px;border-radius:8px;">{ses_note}</p>
    <p style="font-size:13px;font-weight:700;color:#0F172A;margin-bottom:4px;">Raspberry Pi Edge Appliance Config (/opt/secod/.env):</p>
    <pre style="background:#0F172A;color:#38BDF8;padding:12px;border-radius:8px;font-size:12px;overflow-x:auto;">{env_cfg}</pre>
    <a href="/onboard" style="display:inline-block;margin-top:12px;color:#0284C7;font-weight:700;text-decoration:none;">&larr; Register Another Site</a>"""
    return page("Site Registered", ok_html)
