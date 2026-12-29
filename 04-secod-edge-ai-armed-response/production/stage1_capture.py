import os
import json
import subprocess
import urllib.request

CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache")

def capture_frame(stream_url, dest_path):
    os.makedirs(os.path.dirname(dest_path), exist_ok=True)
    tmp = f"{dest_path}.tmp.jpg"
    if stream_url.startswith("http://") and stream_url.endswith(".jpg"):
        try:
            open(tmp,"wb").write(urllib.request.urlopen(stream_url, timeout=4).read())
            if os.path.exists(tmp) and os.path.getsize(tmp) > 1000:
                os.replace(tmp, dest_path)
                return True
        except Exception:
            pass
        return False

    cmd = ["ffmpeg", "-y"]
    if stream_url.startswith("rtsp://"):
        cmd += ["-rtsp_transport", "tcp"]
    cmd += ["-i", stream_url, "-frames:v", "1", "-q:v", "3", tmp]
    try:
        res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8)
        if res.returncode == 0 and os.path.exists(tmp):
            os.replace(tmp, dest_path)
            return True
    except subprocess.TimeoutExpired:
        pass
    return False

if __name__ == "__main__":
    with open("cameras.json") as f:
        cfg = json.load(f)

    for cam_id, cdata in cfg["cameras"].items():
        out_img = os.path.join(CACHE_DIR, f"last_good_{cam_id}.jpg")
        ok = capture_frame(cdata["rtsp"], out_img)
        print(f"[{cam_id}] Capture OK: {ok} -> {out_img if ok else 'FAILED'}")
