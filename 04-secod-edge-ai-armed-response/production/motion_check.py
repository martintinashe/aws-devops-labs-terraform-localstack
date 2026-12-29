import cv2

def detect_clip_motion(mp4_path, min_changed_ratio=0.015):
    cap = cv2.VideoCapture(mp4_path)
    ret1, frame1 = cap.read()
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, total_frames - 2))
    ret2, frame2 = cap.read()
    cap.release()

    if not (ret1 and ret2):
        return False

    g1 = cv2.GaussianBlur(cv2.cvtColor(frame1, cv2.COLOR_BGR2GRAY), (21, 21), 0)
    g2 = cv2.GaussianBlur(cv2.cvtColor(frame2, cv2.COLOR_BGR2GRAY), (21, 21), 0)
    diff = cv2.absdiff(g1, g2)
    _, thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
    changed_ratio = cv2.countNonZero(thresh) / float(thresh.size)
    return changed_ratio >= min_changed_ratio
