"""Bám nhãn đậm có đầu sáng, không học lại màu từ dự đoán của SAM2."""
import cv2
import numpy as np


class LabelBottle:
    def __init__(self, hue, box):
        self.hue = hue
        self.size = box[3] - box[1]
        self.last = ((box[0]+box[2])/2, box[3], self.size)
        self.started = False
        self.seen = None
        self.pending = None
        self.box = None

    @classmethod
    def create(cls, patch, box):
        h, w = patch.shape[:2]
        if not 2.0 < h/w < 4.5 or w < 28:
            return None
        core = patch[:, w//4:3*w//4]
        hue, sat, val = cv2.split(cv2.cvtColor(core, cv2.COLOR_BGR2HSV))
        bright = (sat < 35) & (val > 155)
        if bright[h//6:h//3].mean() < .42:
            return None
        band = slice(int(.43*h), int(.91*h))
        ink = (sat > 42) & (val < 155) & (val > 28)
        if ink[band].mean() < .39:
            return None
        tone = int(np.median(hue[band][ink[band]]))
        # Loại tông da ấm và xám.
        if not 46 <= tone <= 161:
            return None
        match = ink & (np.abs(hue.astype(int)-tone) <= 20)
        if min(part.mean() for part in np.array_split(match[band], 2)) < .30:
            return None
        return cls(tone, box)

    def _find(self, frame, near):
        small = cv2.resize(frame, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        ink = cv2.inRange(hsv, (self.hue-21, 43, 24), (self.hue+21, 255, 160))
        bright = cv2.inRange(hsv, (0, 0, 181), (180, 42, 255))
        caps = cv2.morphologyEx(bright, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        candidates = []
        for contour in cv2.findContours(caps, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            x, y, w, h = cv2.boundingRect(contour)
            if h < max(12, .066*self.size) or not .36*h <= w <= 1.13*h:
                continue
            # Chiều dài theo đầu chai, không phụ thuộc vùng tay dính vào mặt nạ.
            height = max(5.55*h, 8*w)
            cx = x + w//2
            radius = round(max(.46*h, .78*w))
            left = max(0, cx-radius)
            label = ink[y+h:y+h+round(1.55*h), left:cx+radius]
            if len(label) < .72*h:
                continue
            rows, cols = np.nonzero(label)
            if len(rows) < .055*label.size:
                continue
            center = left + cols.mean()
            point = (round(cx+center), 2*(y+h)+height*.64, height)
            local = near and self._close(point, self.last)
            if (len(rows) < (.061 if local else .113)*label.size
                    or rows.std() < .18*h or abs(center-cx) > .38*h):
                continue
            # Nền trùng màu thường kéo dài sang cả hai phía của thân.
            if not local and min(half.mean() for half in np.array_split(label, 2)) < 10:
                continue
            sides = (ink[y+h:y+h+len(label), max(0, left-radius):left],
                     ink[y+h:y+h+len(label), cx+radius:cx+2*radius])
            if any(side.size and side.mean() > .85*label.mean() for side in sides):
                continue
            candidates.append(point)
        return candidates[0] if len(candidates) == 1 else None

    @staticmethod
    def _close(p, old):
        return (.62*old[2] < p[2] < 1.54*old[2]
                and abs(p[0]-old[0])+abs(p[1]-old[1]) < .78*old[2])

    def evidence(self, frame, box):
        x, y, r, b = box
        hsv = cv2.cvtColor(frame[y:b, x:r], cv2.COLOR_BGR2HSV)
        mask = np.zeros(frame.shape[:2], bool)
        mask[y:b, x:r] = cv2.inRange(hsv, (self.hue-21, 43, 24), (self.hue+21, 255, 160)) > 0
        return mask

    def update(self, frame, now, fresh, blocked):
        if blocked:
            self.pending = self.box = self.seen = None
            return None
        near = self.seen is not None and 0 <= now-self.seen < .24
        if not fresh:
            return self.box if near else None
        p = self._find(frame, near)
        self.box = None
        if p is None or (not self.started and not self._close(p, self.last)):
            self.pending = self.seen = None
            return None
        local = near and self._close(p, self.last)
        if not local and not (self.pending and 0 < now-self.pending[0] < .24
                              and self._close(p, self.pending[1])):
            self.pending = now, p
            return None
        self.pending = None
        cx, bottom, height = p
        if local:
            height = .68*self.last[2] + .32*height
        self.started = True
        self.seen = now
        self.last = cx, bottom, height
        self.box = (max(0, round(cx-.19*height)), max(0, round(bottom-height)),
                    min(frame.shape[1], round(cx+.19*height)), min(frame.shape[0], round(bottom+.03*height)))
        return self.box
