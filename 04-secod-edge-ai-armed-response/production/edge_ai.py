import os
import cv2
import numpy as np
from motion_check import detect_clip_motion

try:
    import onnxruntime as ort
    ONNX_AVAILABLE = True
except ImportError:
    ONNX_AVAILABLE = False

MODEL_PATH = os.getenv("YOLO_ONNX_PATH", os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "yolov8n.onnx"))
TARGET_CLASSES = {0: "person", 2: "car", 5: "bus", 7: "truck"}

class EdgeDetector:
    def __init__(self):
        self.session = None
        if ONNX_AVAILABLE and os.path.exists(MODEL_PATH):
            self.session = ort.InferenceSession(MODEL_PATH, providers=["CPUExecutionProvider"])

    def scan_image(self, img_path, conf_thresh=0.35):
        if not self.session or not os.path.exists(img_path):
            return []

        img = cv2.imread(img_path)
        if img is None:
            return []

        blob = cv2.resize(img, (640, 640))
        blob = cv2.cvtColor(blob, cv2.COLOR_BGR2RGB).transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        outputs = self.session.run(None, {self.session.get_inputs()[0].name: blob})[0][0].T

        detections = []
        for row in outputs:
            scores = row[4:]
            cls_id = int(np.argmax(scores))
            conf = float(scores[cls_id])
            if cls_id in TARGET_CLASSES and conf >= conf_thresh:
                detections.append({"label": TARGET_CLASSES[cls_id], "confidence": round(conf, 2)})
        return detections[:5]

    def evaluate_incident(self, precut_imgs, neighbor_clips):
        detections = []
        for img_path in precut_imgs:
            detections.extend(self.scan_image(img_path))

        opencv_motion = False
        for mp4_path in neighbor_clips:
            if detect_clip_motion(mp4_path):
                opencv_motion = True
            if self.session:
                cap = cv2.VideoCapture(mp4_path)
                total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                for idx in [0, total // 2, max(0, total - 2)]:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                    ret, frame = cap.read()
                    if ret:
                        tmp = f"{mp4_path}_kf_{idx}.jpg"
                        cv2.imwrite(tmp, frame)
                        detections.extend(self.scan_image(tmp))
                        os.remove(tmp)
                cap.release()

        has_target = len(detections) > 0
        return {
            "engine": "yolov8n-onnx" if self.session else "opencv-motion-fallback",
            "person_or_vehicle": has_target,
            "neighbor_motion": has_target or opencv_motion,
            "detections": detections[:6],
        }

if __name__ == "__main__":
    det = EdgeDetector()
    sdir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "staging")
    imgs = [os.path.join(sdir, f) for f in os.listdir(sdir) if f.endswith(".jpg")]
    mp4s = [os.path.join(sdir, f) for f in os.listdir(sdir) if f.endswith(".mp4")]
    print("Edge AI Evaluation:", det.evaluate_incident(imgs, mp4s))


def check_zesa_mains():
    if os.environ.get("SECOD_ZESA_OUTAGE") == "1":
        return "ZESA_GRID_DOWN"
    try:
        import RPi.GPIO as GPIO
        GPIO.setmode(GPIO.BCM)
        GPIO.setup(17, GPIO.IN, pull_up_down=GPIO.PUD_DOWN)
        return "MAINS_OK" if GPIO.input(17) == GPIO.HIGH else "ZESA_GRID_DOWN"
    except Exception:
        return "MAINS_OK"
