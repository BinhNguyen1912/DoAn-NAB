"""Kiểm tra trôi SAM2 trên chính ảnh suy luận, không dùng ô hiển thị cũ."""
import time

import cv2
import numpy as np

from src.pen_ends import PenEnds


class PenRecovery:
    """Chỉ luồng suy luận cập nhật. Không học từ mask SAM2 bị lệch."""

    def __init__(self, ends, selection):
        self.detector = PenEnds(ends.length, ends.hue, ends.sat, selection)
        self.detector.band_ratio = ends.band_ratio
        # Chỉ áp dụng cho các cặp đầy đủ ở nhịp suy luận CPU.
        self.detector.pair_interval = self.detector.confirm_interval = .5
        self.previous = self.last_pair = self.points = None
        self.last_time = None
        self.bad = 0
        self.cooldown = 0.
        self.disagree = None

    def update(self, frame, seq, missing):
        now = time.monotonic()
        self.points = None
        self.disagree = None
        if (self.previous is not None and frame.shape == self.previous.shape
                and cv2.norm(self.previous, frame, cv2.NORM_INF) == 0):
            return None
        self.previous = frame.copy()
        obj = self.detector
        box = obj.update(frame, now, True, False)
        if box is None or obj.reason != 'ends_pair' or obj.hits < 2:
            self.bad = 0
            self.last_pair = None
            return None
        self.points = obj.cached.copy()
        p, q = self.points
        span = np.linalg.norm(q-p)
        if self.last_pair is not None:
            a, b = self.last_pair
            if (now-self.last_time > obj.pair_interval or np.linalg.norm((a+b-p-q)/2) > .43*span
                    or abs((a-b) @ (p-q)) < .8*np.linalg.norm(a-b)*span
                    or abs(np.linalg.norm(a-b)-span) > .22*span):
                self.bad = 0
        self.last_pair = self.points
        self.last_time = now
        if self.bad < 2 or now < self.cooldown or obj.hits < 3:
            return None
        # Né vùng chéo quá rộng (có thể chứa tay hoặc vật giao nhau).
        if min(abs(q-p)) > .36*span:
            return None
        self.cooldown = now + 1.2
        self.bad = 0
        pad = max(4, round(.065*span))
        edge = (q-p)*.12
        lo = np.maximum(0, np.floor(np.minimum(p-edge, q+edge)-pad)).astype(int)
        hi = np.minimum(frame.shape[1::-1], np.ceil(np.maximum(p-edge, q+edge)+pad)).astype(int)
        return tuple(map(int, (*lo, *hi)))

    def observe(self, result, face):
        if face:
            self.bad = 0
            self.last_pair = None
            return
        if self.points is None:
            return
        p, q = self.points
        span = np.linalg.norm(p-q)
        pad = max(3, round(.065*span))
        mask = result.mask
        covered = 0
        body = 0
        if mask is not None:
            for i, (x, y) in enumerate(np.linspace(p, q, 5).astype(int)):
                region = mask[max(0, y-pad):y+pad+1, max(0, x-pad):x+pad+1]
                if region.size and np.count_nonzero(region) >= .08*region.size:
                    if i in (0, 4):
                        covered += 1
                    else:
                        body += 1
        lo, hi = np.reshape(result.bbox, (2, 2))
        self.disagree = bool((covered == 0 and body < 2) or (covered < 2 and (
            np.linalg.norm(lo+hi-p-q) > .60*span or max(hi-lo) > 1.95*span)))
        self.bad = self.bad+1 if self.disagree else 0
