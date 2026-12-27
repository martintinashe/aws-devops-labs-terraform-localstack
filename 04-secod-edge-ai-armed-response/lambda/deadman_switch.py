from botocore.config import Config
import os
from datetime import datetime
from zoneinfo import ZoneInfo
import boto3
s3 = boto3.client("s3", region_name="af-south-1", endpoint_url="https://s3.af-south-1.amazonaws.com", config=Config(signature_version="s3v4"))
ddb = boto3.client("dynamodb")
ses = boto3.client("ses")
BUCKET = os.environ["EVIDENCE_BUCKET"]
SUBS_TABLE = os.environ["SUBSCRIPTIONS_TABLE"]
SENDER = os.environ["SENDER_EMAIL"]
SECURICO_EMAIL = os.environ["SECURICO_DISPATCH_EMAIL"]
URL_TTL = int(os.environ.get("PRESIGNED_URL_TTL", "120"))
def is_armed_hours(start_hr=18, end_hr=6):
now_harare = datetime.now(ZoneInfo("Africa/Harare"))
hr = now_harare.hour
return hr >= start_hr or hr < end_hr if start_hr > end_hr else start_hr <= hr < end_hr
def lambda_handler(event, context):
for record in event["Records"]:
if record["eventName"] != "REMOVE":
continue
old_img = record["dynamodb"]["OldImage"]
site_id = old_img["site_id"]["S"]
latest_key = old_img.get("latest_s3_key", {}).get("S", "")
sub_resp = ddb.get_item(TableName=SUBS_TABLE, Key={"site_id": {"S": site_id}})
tenant = sub_resp.get("Item", {})
status = tenant.get("status", {}).get("S", "SUSPENDED")
tier = int(tenant.get("tier", {}).get("N", "1"))
owner_email = tenant.get("owner_email", {}).get("S", SENDER)
site_address = tenant.get("address", {}).get("S", site_id)
if status == "SUSPENDED":
continue
armed = is_armed_hours(
int(tenant.get("armed_start", {}).get("N", "18")),
int(tenant.get("armed_end", {}).get("N", "6")),
)
presigned = s3.generate_presigned_url(
"get_object",
Params={"Bucket": BUCKET, "Key": latest_key},
ExpiresIn=URL_TTL,
)
dispatch_securico = (tier in (2, 3) and armed)
recipients = [owner_email]
if dispatch_securico:
recipients.append(SECURICO_EMAIL)
if tier == 2:
ddb.update_item(
TableName=SUBS_TABLE,
Key={"site_id": {"S": site_id}},
UpdateExpression="ADD monthly_callouts :inc",
ExpressionAttributeValues={":inc": {"N": "1"}},
)
ses.send_email(
Source=SENDER,
Destination={"ToAddresses": recipients},
Message={
"Subject": {"Data": f"SecOD | [CRITICAL - SITE BLACKOUT] {site_id} — {'SECURICO DISPATCH' if dispatch_securico else 'Total Power & LTE Loss'}"},
"Body": {
"Html": {
"Data": f"SecOD — AI-Verified Security on Demand"
f"[CRITICAL - SITE BLACKOUT] {site_id} ({site_address})"
f"Edge Raspberry Pi UPS & 4G LTE heartbeat silent for >3 minutes."
f"View Last Known Frame (Expires in 2 mins)"
}
},
},
)
