"""Chức năng: tìm lại vật đã chọn khi lớp hiển thị từ chối kết quả AI.
Input: ảnh và ô gốc, các ảnh mới khi mất dấu.
Output: ô xyxy sau khi xác nhận liên tiếp, hoặc None.
Lưu ý: không học từ vật thay thế, không chọn khi có hai vật tương đương.
"""
import cv2
import numpy as np

from src.appearance import prefilter_candidates


def _colors(image):
    # Bỏ viền ô dễ chứa nền và tay cầm, giữ cả màu và độ sáng.
    h, w = image.shape[:2]
    core = image[h // 5:h - h // 5, w // 5:w - w // 5]
    hsv = cv2.cvtColor(core, cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1, 2], None, [12, 4, 4], [0, 180, 0, 256, 0, 256])
    return np.sqrt(hist.ravel() / core.shape[0] / core.shape[1])


def _near(a, b):
    ax, ay, ar, ab = a
    bx, by, br, bb = b
    return (abs(ax + ar - bx - br) < max(ar - ax, br - bx)
            and abs(ay + ab - by - bb) < max(ab - ay, bb - by))


class MotionSearch:
    def __init__(self, frame, box):
        x, y, r, b = map(int, box)
        self.template = frame[max(0, y):b, max(0, x):r].copy()
        self.colors = None
        if min(self.template.shape[:2]) >= 12 and cv2.cvtColor(
                self.template, cv2.COLOR_BGR2GRAY).std() >= 10:
            self.colors = _colors(self.template)
        self.last_seq = None
        self.cooldown = 0
        self.clear()

    def clear(self):
        self.previous = None
        self.hits = 0

    def candidate(self, frame):
        ranked = []
        for box, ncc in prefilter_candidates(
                frame, self.template, top_k=15, scales=(0.7, 0.85, 1., 1.15, 1.3),
                min_score=0.52, with_scores=True):
            x, y, r, b = box
            if r > frame.shape[1] or b > frame.shape[0] or not np.isfinite(ncc):
                continue
            color = float(self.colors @ _colors(frame[y:b, x:r]))
            if color >= 0.70:
                ranked.append((0.5 * (ncc + color), box))
        if not ranked:
            return None
        score, best = max(ranked)
        if any(score - s < 0.06 and not _near(best, box) for s, box in ranked):
            return None
        return best

    def update(self, frame, seq, missing):
        if self.colors is None or seq == self.last_seq:
            return None
        self.last_seq = seq
        if self.cooldown:
            self.cooldown -= 1
            return None
        if not missing:
            self.clear()
            return None
        box = self.candidate(frame)
        if box is None:
            self.clear()
            return None
        self.hits = self.hits + 1 if self.previous and _near(box, self.previous) else 1
        self.previous = box
        if self.hits < 3:
            return None
        self.clear()
        self.cooldown = 8
        return box
