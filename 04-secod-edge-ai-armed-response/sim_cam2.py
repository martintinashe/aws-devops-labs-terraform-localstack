#!/usr/bin/env python3
import time, cv2, numpy as np
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

def make_frame():
    img = np.zeros((480, 640, 3), dtype=np.uint8)
    img[:] = (28, 36, 48)
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    cv2.putText(img, "CAM_02_DRIVEWAY (NEIGHBOR FEED)", (20, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.75, (56, 189, 248), 2)
    cv2.putText(img, f"LIVE STREAM: {ts}", (20, 85), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (74, 222, 128), 2)
    _, buf = cv2.imencode(".jpg", img)
    return buf.tobytes()

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/shot.jpg"):
            jpg = make_frame()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(jpg)))
            self.end_headers()
            self.wfile.write(jpg)
            return
        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.end_headers()
        try:
            while True:
                jpg = make_frame()
                self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: " + str(len(jpg)).encode() + b"\r\n\r\n" + jpg + b"\r\n")
                self.wfile.flush()
                time.sleep(0.04)
        except Exception:
            pass
    def log_message(self, *a):
        pass

if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8081), H).serve_forever()
