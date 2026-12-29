import os
import json
import time
import shutil
import subprocess
from datetime import datetime, timezone
from stage1_capture import capture_frame, CACHE_DIR

STAGING_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "staging")
fail_counts = {}
alerted_cams = set()

def capture_neighbor_clip(stream_url, dest_mp4, duration=6):
    cmd = ["ffmpeg", "-y"]
    if stream_url.startswith("rtsp://"):
        cmd += ["-rtsp_transport", "tcp"]
    elif stream_url.startswith("http://"):
        cmd += ["-f", "mjpeg"]
    cmd += [
        "-i", stream_url, "-t", str(duration),
        "-c:v", "libx264", "-preset", "ultrafast",
        "-crf", "28", "-vf", "scale=640:-2", "-an", dest_mp4
    ]
    try:
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20)
        return res.returncode == 0 and os.path.exists(dest_mp4)
    except subprocess.TimeoutExpired:
        return False

def run_poll_loop():
    with open("cameras.json") as f:
        cfg = json.load(f)
    cameras = cfg["cameras"]

    while True:
        newly_down = []
        for cam_id, cdata in cameras.items():
            cache_img = os.path.join(CACHE_DIR, f"last_good_{cam_id}.jpg")
            if capture_frame(cdata["rtsp"], cache_img):
                fail_counts[cam_id] = 0
                alerted_cams.discard(cam_id)
                print(f"[ONLINE] {cam_id}")
            else:
                fail_counts[cam_id] = fail_counts.get(cam_id, 0) + 1
                print(f"[WARN] {cam_id} missed poll ({fail_counts[cam_id]}/2)")
                if fail_counts[cam_id] >= 2 and cam_id not in alerted_cams:
                    alerted_cams.add(cam_id)
                    newly_down.append(cam_id)

        if newly_down:
            ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            surviving = [c for c in cameras if c not in alerted_cams]
            severity = "CRITICAL - CAM CUT" if len(newly_down) == 1 else "CRITICAL - MULTI CAM"
            print(f"\n>>> TRIGGERED [{severity}] for {newly_down} <<<")

            for cam in newly_down:
                cached = os.path.join(CACHE_DIR, f"last_good_{cam}.jpg")
                if os.path.exists(cached):
                    dest = os.path.join(STAGING_DIR, f"precut_{cam}_{ts}.jpg")
                    shutil.copy2(cached, dest)
                    print(f"    Frozen pre-cut image -> {dest}")

            neighbors = cameras[newly_down[0]].get("neighbors", []) if len(newly_down) == 1 else surviving[:2]
            for n_cam in [n for n in neighbors if n in surviving]:
                mp4 = os.path.join(STAGING_DIR, f"corroborate_{n_cam}_{ts}.mp4")
                print(f"    Recording 6s neighbor clip from {n_cam}...")
                if capture_neighbor_clip(cameras[n_cam]["rtsp"], mp4):
                    print(f"    Saved neighbor MP4 -> {mp4}")

        time.sleep(15)

if __name__ == "__main__":
    run_poll_loop()
