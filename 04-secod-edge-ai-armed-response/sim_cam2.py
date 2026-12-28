#!/usr/bin/env python3
import os, cv2, numpy as np
from http.server import HTTPServer, BaseHTTPRequestHandler

def make_frame():
    img = np.zeros((480, 640, 3), dtype=np.uint8)
    img[:] = (28, 36, 48)
    cv2.putText(img, "CAM_02_DRIVEWAY (NEIGHBOR SIM)", (20, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (56, 189, 248), 2)
    cv2.putText(img, "STATUS: ONLINE | INDEPENDENT FEED", (20, 85), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (74, 222, 128), 2)
    _, buf = cv2.imencode(".jpg", img)
    return buf.tobytes()

FRAME = make_frame()

class H(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "image/jpeg")
        self.send_header("Content-Length", str(len(FRAME)))
        self.end_headers()
        self.wfile.write(FRAME)
    def log_message(self, *a):
        pass

if __name__ == "__main__":
    HTTPServer(("127.0.0.1", 8081), H).serve_forever()
