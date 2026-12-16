"""Xác minh vật sáng, gọn có đường phân cách nắp. Không cập nhật mẫu từ vật thay thế."""
import cv2
import numpy as np


def _seam(gray):
    """Tìm rãnh tối dài, hai phía sáng. Dùng nhiều độ nghiêng trên ảnh nhỏ."""
    g = cv2.resize(gray, (40, 32), interpolation=cv2.INTER_AREA).astype(np.int16)
    x = np.arange(5, 35)
    y = np.arange(6, 26)[:, None] + np.rint(
        np.arange(-4, 5, 2)[:, None, None] * (x - 20) / 15
    ).astype(int)
    y = np.clip(y, 4, 27)
    dip = np.minimum(g[y - 4, x], g[y + 4, x]) - g[y, x]
    return (dip > 7).sum(axis=2).max() >= 13


class CompactCase:
    def __init__(self, selection):
        self.last = tuple(selection)
        x, y, r, b = self.last
        self.aspect = (r - x) / (b - y)
        self.pending = None
        self.seen = None
        self.hit = None
        self.lid_ready = False
        self.started = False
        self.verified = None
        self.reason = 'case_wait'

    @classmethod
    def create(cls, patch, selection):
        h, w = patch.shape[:2]
        if min(w, h) < 32 or not .78 <= w / h <= 1.62:
            return None
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        if cv2.inRange(hsv, (0, 0, 185), (180, 48, 255)).mean() < 170:
            return None
        gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
        if _seam(gray) and cv2.Canny(gray, 50, 110).mean() < 15:
            return cls(selection)
        return None

    @staticmethod
    def _near(a, b):
        x, y, r, t = a
        u, v, p, q = b
        size = max(r - x, t - y)
        return (.48 * size <= max(p - u, q - v) <= 1.75 * size
                and np.hypot(x + r - u - p, y + t - v - q) < 1.85 * size)

    def _find(self, frame, recent, continuous, now):
        height, width = frame.shape[:2]
        small = cv2.resize(frame, (width//2, height//2))
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        candidates = []
        for level in ((211, 232, 173) if recent else (211, 232, 185)):
            if level == 185 and not candidates:
                break
            mask = cv2.inRange(hsv, (0, 0, level), (180, 39, 255))
            closed = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
            for contour in cv2.findContours(closed, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
                x, y, w, h = cv2.boundingRect(contour)
                if min(w, h) < 7 or max(w, h) < 19:
                    continue
                box = (2*x, 2*y, 2*(x+w), 2*(y+h))
                near = recent and self._near(self.last, box)
                if not self.started and not self._near(self.last, box):
                    continue
                if level == 173 and not near:
                    continue
                if not (.81 <= w/h <= 1.76 or near and .62 <= w/h <= 3.6):
                    continue
                fill = cv2.contourArea(contour) / (w*h)
                if fill < (.42 if near else .62):
                    continue
                # Màn hình điều khiển lóe sáng có thể là một mảng vuông
                # nhưng phần vỏ cùng màu còn kéo dài ngay bên dưới.
                if level == 232:
                    col = hsv[:, x+w//5:x+w-w//5]
                    pad = max(4, w//3)
                    above = col[max(0, y-pad):y]
                    below = col[y+h:y+h+pad]
                    if any(len(strip) and cv2.inRange(strip, (0, 0, 166), (180, 66, 255)).mean() > 105
                           for strip in (above, below)):
                        continue
                roi = gray[y:y+h, x:x+w]
                if cv2.Canny(cv2.resize(roi, (48, 40)), 55, 115)[6:-6, 7:-7].mean() > 34:
                    continue
                seam = _seam(roi) or _seam(roi.T)
                if not near and (not .81 <= w/h <= 1.65 or not seam):
                    continue
                if near and not continuous and not seam and .92 <= w/h < 1.65:
                    continue
                score = 2*near + int(seam) + fill - abs(w/h - self.aspect)*.16
                if near and not seam:
                    # Không để một mảng trắng tiếp tục gia hạn danh tính vô hạn.
                    # Phần vỏ còn lộ dưới tay thường dẹt hơn hộp nguyên vẹn.
                    limit = 2.5 if w/h > 1.65 else .8
                    if self.verified is None or now - self.verified > limit:
                        continue
                # Ngưỡng thấp chỉ dùng để phát hiện vật thứ hai khi tìm lại.
                candidates.append((score if level != 185 else -1., box, seam))
            if candidates and recent:
                break
        if candidates:
            # Sau khi mất dấu, không tự chọn một trong hai vật tương đương.
            candidates.sort(reverse=True)
            best, first, _ = candidates[0]
            for score, other, _ in candidates[1:]:
                # Một vật có thể xuất hiện ở nhiều ngưỡng sáng.
                if not self._near(first, other) and (not recent or best - score < .2):
                    return None
            _, box, verified = candidates[0]
            x, y, r, b = (i//2 for i in box)
            self.lid_ready = _seam(gray[y:b, x:r])
            if verified:
                self.verified = now
            return box
        if continuous and self.verified is not None and now - self.verified <= 1.6:
            return self._lid(gray, hsv)

    def _lid(self, gray, hsv):
        # Hai vật chạm nhau: tách theo đường nắp có hai phía sáng.
        x, y, r, b = self.last
        width = (r-x)/2
        u, v = (x+r)/4, (y+b)/4
        left, top = max(0, int(u-width)), max(0, int(v-width))
        roi = gray[top:int(v+width), left:int(u+width)].astype(np.int16)
        offset = max(4, int(width*.10))
        if roi.shape[0] <= 2*offset or not roi.size:
            return None
        line = np.minimum(roi[:-2*offset], roi[2*offset:])
        dark = (line > 204) & (line - roi[offset:-offset] > 15)
        sat = hsv[top:int(v+width), left:int(u+width), 1]
        dark &= np.maximum(sat[:-2*offset], sat[2*offset:]) <= 48
        contours = cv2.findContours(dark.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
        for contour in sorted(contours, key=cv2.contourArea, reverse=True):
            a, c, w, h = cv2.boundingRect(contour)
            if not .36*width < w < 1.3*width or h > .72*w:
                continue
            cx, cy = left+a+w/2, top+c+offset+h/2+w*.12
            if np.hypot(cx-u, cy-v) > .62*width:
                continue
            if not self.lid_ready and np.hypot(cx-u, cy-v) > .46*width:
                continue
            lo, hi = int(cx-.24*width), int(cx+.24*width)
            below = gray[int(cy+.55*width):int(cy+.92*width), max(0,lo):hi]
            if below.size and (below > 201).mean() > .60:
                continue
            # Khi bị che, chiều dài phần rãnh nhìn thấy không phải bề rộng hộp.
            size = width
            return (max(0, int(2*cx-size)), max(0, int(2*cy-.85*size)),
                    min(gray.shape[1]*2, int(2*cx+size)), min(gray.shape[0]*2, int(2*cy+.85*size)))

    def update(self, frame, now, fresh, blocked):
        if blocked or min(frame.shape[:2]) < 32:
            self.verified = self.seen = self.pending = self.hit = None
            self.reason = 'blocked'
            return None
        # Ảnh lặp không được tính thêm một lần xác nhận.
        if not fresh:
            if self.seen is None or not 0 <= now - self.seen <= .2:
                self.hit = None
                self.reason = 'case_missing'
            return self.hit
        # Sau che ngắn chỉ mở rộng tìm kiếm gần vị trí cũ. Không giữ
        # nguyên hộp trên ảnh mới khi không có bằng chứng trực tiếp.
        recent = self.seen is not None and 0 <= now - self.seen <= .85
        box = self._find(frame, recent, recent and now - self.seen <= .17, now)
        self.hit = None
        if box is None:
            self.pending = None
            self.reason = 'case_missing'
        elif (recent and now - self.seen <= .18 and self._near(self.last, box) or
              self.pending and 0 < now - self.pending[0] <= .2 and self._near(self.pending[1], box)):
            self.started = True
            self.last = self.hit = box
            self.seen = now
            self.pending = None
            self.reason = 'case_match'
        else:
            self.reason = 'case_confirm'
            self.pending = now, box
        return self.hit
