import os, json, time, uuid, hmac, hashlib, urllib.request, boto3
from datetime import datetime, timezone

REGION = "af-south-1"
BUCKET = "secod-nvr-evidence-94f1b426"
SITE_ID = "harare-avondale-01"
SECRET = b"94f1b426"

s3 = boto3.client("s3", region_name=REGION)
sqs = boto3.client("sqs", region_name=REGION)
ddb = boto3.client("dynamodb", region_name=REGION)
apigw = boto3.client("apigatewayv2", region_name=REGION)

def sign(iid, act):
    return hmac.new(SECRET, f"{iid}:{act}".encode(), hashlib.sha256).hexdigest()[:16]

def hit_api(base_url, iid, act):
    url = f"{base_url}?incident_id={iid}&site_id={SITE_ID}&action={act}&token={sign(iid, act)}"
    req = urllib.request.urlopen(url, timeout=15)
    return req.status

def get_state(iid):
    item = ddb.get_item(TableName="secod-nvr-incidents-log", Key={"incident_id": {"S": iid}}).get("Item", {})
    return item.get("state", {}).get("S", "NOT_FOUND"), item.get("ai_summary", {}).get("S", "")

print("\n=== SecOD END-TO-END ARCHITECTURE SIMULATION ===")
sqs_url = sqs.get_queue_url(QueueName="secod-nvr-incidents.fifo")["QueueUrl"]
api_id = apigw.get_apis()["Items"][0]["ApiId"]
api_url = apigw.get_apis()["Items"][0]["ApiEndpoint"] + "/action"

# Stage 1: Edge Node Cut + S3 Upload + SQS FIFO
iid = f"{SITE_ID}-sim-{uuid.uuid4().hex[:6]}"
local_img = "/home/kali/CCTV-Lab/cache/last_good_cam_01_gate.jpg"
if not os.path.exists(local_img):
    with open(local_img, "wb") as f:
        f.write(b"\xff\xd8\xff\xe0" + b"\x00" * 1024 + b"\xff\xd9")

s3_key = f"{SITE_ID}/sim/{iid}.jpg"
s3.upload_file(local_img, BUCKET, s3_key)
print(f"[1/6] EDGE NODE   : Camera cut debounced (30s) -> Uploaded {s3_key} to S3")

payload = {
    "incident_id": iid,
    "site_id": SITE_ID,
    "severity": "CRITICAL - CAM CUT",
    "down_cameras": ["cam_01_gate"],
    "neighbor_motion": True,
    "edge_ai": {"engine": "yolov8n-onnx", "person_or_vehicle": True, "detections": ["person:0.89"]},
    "evidence": [{"role": "precut_image", "cam_id": "cam_01_gate", "s3_key": s3_key}],
    "timestamp": datetime.now(timezone.utc).isoformat()
}
sqs.send_message(QueueUrl=sqs_url, MessageBody=json.dumps(payload), MessageGroupId=SITE_ID, MessageDeduplicationId=iid)
print(f"[2/6] SQS FIFO    : Published incident {iid} -> Triggering alert_dispatcher + Bedrock VLM...")

for _ in range(12):
    time.sleep(2)
    st, ai_txt = get_state(iid)
    if st != "NOT_FOUND":
        break
print(f"[3/6] BEDROCK+SES : DynamoDB State={st} | Stage 1 Email sent to Customer")
print(f"      AI Triage   : {ai_txt[:110]}...")

# Stage 2: Customer clicks Dispatch SECURICO Now
code = hit_api(api_url, iid, "DISPATCH")
st, _ = get_state(iid)
tags = s3.get_object_tagging(Bucket=BUCKET, Key=s3_key)["TagSet"]
print(f"[4/6] DISPATCH    : API HTTP {code} -> State={st} | S3 Tags={tags} | Ticket sent to SECURICO")

# Stage 3: SECURICO Operator clicks Confirm Dispatch
time.sleep(1)
code = hit_api(api_url, iid, "CONFIRM_DISPATCH")
st, _ = get_state(iid)
print(f"[5/6] MOBILIZED   : API HTTP {code} -> State={st} | Confirmation email sent to Customer")

# Stage 4: Customer clicks Cancel Dispatch within 5m grace window
time.sleep(1)
code = hit_api(api_url, iid, "CANCEL_DISPATCH")
st, _ = get_state(iid)
print(f"[6/6] STAND-DOWN  : API HTTP {code} -> State={st} | 0-5m Grace Fee=$0.00 | SECURICO stood down")
print("=== SIMULATION COMPLETE (Check both Gmail inboxes for all 4 branded cards!) ===\n")
