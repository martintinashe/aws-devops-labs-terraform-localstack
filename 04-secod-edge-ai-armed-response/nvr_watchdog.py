import os, json, time, uuid, shutil, sqlite3, logging, boto3
from datetime import datetime, timezone
from stage1_capture import capture_frame, CACHE_DIR
from stage2_debounce import capture_neighbor_clip, STAGING_DIR
from edge_ai import EdgeDetector

S3_BUCKET = os.environ["EVIDENCE_BUCKET"]
SQS_URL = os.environ["SQS_FIFO_URL"]
UPLOADED_DIR = "/home/kali/CCTV-Lab/uploaded"
DB_PATH = "/home/kali/CCTV-Lab/buffer.db"
os.makedirs(UPLOADED_DIR, exist_ok=True)
logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

def get_tenant_session(sid):
    role_arn = os.environ.get("SECOD_TENANT_ROLE_ARN")
    if not role_arn:
        return boto3.Session()
    sts = boto3.client("sts")
    creds = sts.assume_role(
        RoleArn=role_arn,
        RoleSessionName=f"edge-{sid}"[:64],
        Tags=[{"Key": "site_id", "Value": sid}],
        DurationSeconds=3600
    )["Credentials"]
    return boto3.Session(
        aws_access_key_id=creds["AccessKeyId"],
        aws_secret_access_key=creds["SecretAccessKey"],
        aws_session_token=creds["SessionToken"]
    )

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
cfg_path = os.path.join(BASE_DIR, "cameras.json")
if not os.path.exists(cfg_path):
    cfg_path = "/home/kali/CCTV-Lab/cameras.json"
if os.path.exists(cfg_path):
    with open(cfg_path) as f:
        cfg = json.load(f)
else:
    cfg = {"site_id": "harare-avondale-01", "cameras": {"cam_01_gate": {"rtsp": "http://127.0.0", "neighbor": "cam_02_driveway"}, "cam_02_driveway": {"rtsp": "http://127.0.0", "neighbor": "cam_01_gate"}}}
site_id = os.environ.get("SITE_ID", cfg["site_id"])
cameras = cfg["cameras"]
if os.environ.get("NVR_RTSP_CAM1") and "cam_01_gate" in cameras:
    cameras["cam_01_gate"]["rtsp"] = os.environ["NVR_RTSP_CAM1"]
if os.environ.get("NVR_RTSP_CAM2") and "cam_02_driveway" in cameras:
    cameras["cam_02_driveway"]["rtsp"] = os.environ["NVR_RTSP_CAM2"]

_sess = get_tenant_session(site_id)
s3, sqs, ddb = _sess.client("s3"), _sess.client("sqs"), _sess.client("dynamodb")
detector = EdgeDetector()
conn = sqlite3.connect(DB_PATH)
conn.execute("CREATE TABLE IF NOT EXISTS q (id INTEGER PRIMARY KEY, did TEXT, body TEXT, files TEXT, st TEXT DEFAULT 'PENDING', up REAL)")
conn.commit()

fail_counts, alerted, last_hb = {}, set(), 0
logging.info(f"SecOD Watchdog LIVE | site={site_id} | bucket={S3_BUCKET}")

while True:
    down, latest_ok = [], None
    for cid, cdata in cameras.items():
        img = os.path.join(CACHE_DIR, f"last_good_{cid}.jpg")
        if capture_frame(cdata["rtsp"], img):
            fail_counts[cid], latest_ok = 0, img
            alerted.discard(cid)
            logging.info(f"[ONLINE] {cid}")
        else:
            fail_counts[cid] = fail_counts.get(cid, 0) + 1
            logging.warning(f"[WARN] {cid} missed poll ({fail_counts[cid]}/2)")
            if fail_counts[cid] >= 2 and cid not in alerted:
                alerted.add(cid)
                down.append(cid)

    if down:
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        did = f"{site_id}-{ts}-{uuid.uuid4().hex[:6]}"
        sev = "CRITICAL - CAM CUT" if len(down) == 1 else "CRITICAL - MULTI CAM"
        files, imgs, mp4s = [], [], []
        for c in down:
            src = os.path.join(CACHE_DIR, f"last_good_{c}.jpg")
            if os.path.exists(src):
                dst = os.path.join(STAGING_DIR, f"precut_{c}_{ts}.jpg")
                shutil.copy2(src, dst)
                imgs.append(dst)
                files.append({"role": "precut_image", "cam_id": c, "path": dst})
        surv = [c for c in cameras if c not in alerted]
        nbrs = cameras[down[0]].get("neighbors", []) if len(down) == 1 else surv[:2]
        for n in [x for x in nbrs if x in surv]:
            mp4 = os.path.join(STAGING_DIR, f"corroborate_{n}_{ts}.mp4")
            if capture_neighbor_clip(cameras[n]["rtsp"], mp4):
                mp4s.append(mp4)
                files.append({"role": "neighbor_clip", "cam_id": n, "path": mp4})
        ai = detector.evaluate_incident(imgs, mp4s)
        body = {"incident_id": did, "site_id": site_id, "severity": sev, "down_cameras": down, "neighbor_motion": ai["neighbor_motion"], "edge_ai": ai, "timestamp": datetime.now(timezone.utc).isoformat()}
        conn.execute("INSERT INTO q (did, body, files) VALUES (?, ?, ?)", (did, json.dumps(body), json.dumps(files)))
        conn.commit()
        logging.info(f"SecOD queued {sev} ({did}) | EdgeAI={ai}")

    for rid, did, bstr, fstr in conn.execute("SELECT id, did, body, files FROM q WHERE st='PENDING'").fetchall():
        try:
            body, refs = json.loads(bstr), []
            for f in json.loads(fstr):
                if os.path.exists(f["path"]):
                    key = f"{site_id}/{body['timestamp'][:10]}/{os.path.basename(f['path'])}"
                    s3.upload_file(f["path"], S3_BUCKET, key)
                    refs.append({"role": f["role"], "cam_id": f["cam_id"], "s3_key": key})
            body["evidence"] = refs
            sqs.send_message(QueueUrl=SQS_URL, MessageBody=json.dumps(body), MessageGroupId=site_id, MessageDeduplicationId=did)
            conn.execute("UPDATE q SET st='UPLOADED', up=? WHERE id=?", (time.time(), rid))
            conn.commit()
            logging.info(f"Synced {did} -> AWS S3 + SQS FIFO!")
        except Exception as e:
            logging.warning(f"Sync retry pending: {e}")

    if time.time() - last_hb >= 60:
        try:
            if latest_ok:
                s3.upload_file(latest_ok, S3_BUCKET, f"{site_id}/latest_heartbeat.jpg")
            ddb.update_item(TableName="secod-nvr-site-heartbeats", Key={"site_id": {"S": site_id}}, UpdateExpression="SET ttl_epoch=:t, latest_s3_key=:k", ExpressionAttributeValues={":t": {"N": str(int(time.time()) + 180)}, ":k": {"S": f"{site_id}/latest_heartbeat.jpg"}})
            logging.info("Heartbeat synced to DynamoDB TTL (180s)")
            last_hb = time.time()
        except Exception as e:
            logging.warning(f"Heartbeat deferred: {e}")

    time.sleep(15)
