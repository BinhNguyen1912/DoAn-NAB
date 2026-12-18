"""Nối vùng phím còn nhìn thấy khi tay che LCD hoặc thân bị cắt ở biên.

Chỉ học từ một thân đã kiểm tra với mẫu gốc. Không dùng ô nối để học
lại, thay đổi SAM2 hay khởi tạo sau khi vật đã rời ảnh.
"""

import cv2
import numpy as np


class VisibleKeys:
    def __init__(self):
        self.reset()

    def reset(self):
        self.bridge = None
        self.candidate = None
        self.sample = None
        self.last = None
        self.repeat = None

    def _observe(self, frame, tracker, now):
        anchor = tracker.anchor
        if not tracker.independent or not anchor or anchor[0] != now:
            return
        pts = anchor[1]
        axis, along = pts[1] - pts[0], pts[3] - pts[0]
        w, h = round(np.linalg.norm(axis)), round(np.linalg.norm(along))
        if w < 38 or not 2.2*w < h < 3.3*w or axis[0] < .988*w:
            self.reset()
            return
        mat = cv2.getAffineTransform(pts[:3], np.float32([[0, 0], [40, 0], [40, 120]]))
        panel = cv2.warpAffine(frame, mat, (40, 120))
        if not tracker._whole_panel(panel):
            return
        x, y = np.rint(pts.mean(0) - [w/2, h/2]).astype(int)
        if y < 0 or y+h > frame.shape[0] or x < 0 or x+w > frame.shape[1]+.17*w:
            return
        if self.sample is not None and np.linalg.norm(self.last[1] - [x,y]) > 2*w:
            self.reset()
        self.sample = now, w, h, cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
        self.last = now, np.float32([x,y])

    def _bridge(self, frame, now):
        """So với mảnh đã khớp trực tiếp. Không lấy mảnh nối làm mẫu mới."""
        if self.bridge is None:
            return None
        stamp, box, patch = self.bridge
        if not 0 < now-stamp <= .50 or now-self.last[0] > .13:
            return None
        x, y, r, b = box
        margin = min(20, (b-y)//4)
        x0, y0 = max(0, x-margin), max(0, y-margin)
        roi = frame[y0:b+margin, x0:r+margin, 1]
        scores = cv2.matchTemplate(roi, patch, cv2.TM_CCOEFF_NORMED)
        _, peak, _, (u, v) = cv2.minMaxLoc(scores)
        if peak < (.93 if r-x < 32 else .72):
            return None
        dx, dy = x0+u-x-3, y0+v-y-10
        if np.hypot(dx, dy) > margin:
            return None
        x, y, r, b = max(0,x+dx), max(0,y+dy), min(frame.shape[1],r+dx), min(frame.shape[0],b+dy)
        if r-x < 15 or b-y < 35:
            return None
        mask = np.zeros(frame.shape[:2], bool)
        mask[y:b, x:r] = True
        result = (x,y,r,b), mask
        self.repeat = now, result
        self.last = now, self.last[1]
        return result

    def update(self, frame, tracker, now, fresh, blocked, hit):
        if blocked:
            self.reset()
            return None
        pending = tracker.return_pending or tracker.pending
        if pending is not None and self.sample is not None:
            _, w, h, _ = self.sample
            expected = self.last[1] + np.float32([w/2, h/2])
            # Mất liên tục hoặc một tâm khác đang chờ xác minh: không nối.
            if now-self.last[0] > .12 or np.linalg.norm(expected - pending[1]) > .48*w:
                self.reset()
                return None
        if not fresh:
            if self.repeat and 0 <= now-self.repeat[0] < .10:
                return self.repeat[1]
            return None
        self.repeat = None
        previous, self.candidate = self.candidate, None
        self._observe(frame, tracker, now)
        if self.sample is None:
            return None
        stamp, w, h, sample = self.sample
        seen, origin = self.last
        if tracker.needs_confirmation(now) and now-seen > .15:
            self.reset()
            return None
        if not 0 <= now-stamp <= 4.4 or not 0 <= now-seen <= .55:
            self.reset()
            return None
        if hit is not None:
            self.bridge = None
            x, y, r, b = hit[0]
            if r-x > 1.65*w or np.linalg.norm(origin - [x,y]) > 2*h:
                self.reset()
                return None
            if b-y >= .78*h:
                self.last = now, np.float32([x,y])
                return None
            if abs(x-origin[0]) < 1.2*w:
                top = min((y, b-h), key=lambda value: abs(value-origin[1]))
                self.last = now, np.float32([x,top])
        height, width = frame.shape[:2]
        right = origin[0]+w > width-.45*w
        left = origin[0] < .45*w
        if right or left:
            # Vẫn phải thấy một phần LCD và nhiều hàng phím ở cùng cạnh.
            band = (1, 3, 13, 100) if right else (27, 3, 39, 100)
            cutoff = .81
        else:
            band = (5, 70, 35, 114)
            cutoff = .69
        x1, y1, x2, y2 = band
        ref = sample[y1:y2, x1:x2]
        if ref.std() < 6:
            return None
        ox, oy = origin
        x0 = max(0, int(ox - 1.35*w))
        y0 = max(0, int(oy + y1*h/120 - .85*w))
        crop = frame[y0:int(oy + y2*h/120 + .85*w), x0:int(ox+2.35*w)]
        if min(crop.shape[:2]) < 24:
            return None
        gray = cv2.cvtColor(cv2.resize(crop, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA),
                            cv2.COLOR_BGR2GRAY)
        best = None
        peaks = []
        for scale in (1., .92, 1.08):
            tw, th = round((x2-x1)*w*scale/80), round((y2-y1)*h*scale/240)
            if tw > gray.shape[1] or th > gray.shape[0]:
                continue
            template = cv2.resize(ref, (tw, th))
            scores = cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED)
            _, peak, _, (u, v) = cv2.minMaxLoc(scores)
            if peak >= cutoff:
                scores[max(0,v-th//2):v+th//2+1, max(0,u-tw//2):u+tw//2+1] = -1
                if scores.max() >= peak - .045:
                    return None
                peaks.append((peak, u, v))
            if peak < cutoff or (best and peak <= best[0]):
                continue
            patch = crop[2*v:2*(v+th), 2*u:2*(u+tw)]
            blue, green, red = cv2.mean(patch)[:3]
            if not 100 < green < 238 or not -32 < red-blue < 10:
                continue
            # Kiểm từng nửa để cạnh đèn hoặc ngón tay không thay thế phím.
            actual = gray[v:v+th, u:u+tw]
            halves = zip(np.array_split(template, 2), np.array_split(actual, 2))
            if any(min(a.std(), b.std()) < 4 or cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)[0,0] < .48
                   for a, b in halves):
                continue
            # Loại đường dọc trên tường và ranh giới sáng tối chỉ có
            # một cạnh, dù tương quan toàn dải cao.
            if not (left or right):
                if (actual.std() > 32 or np.abs(np.diff(actual.astype(np.int16), axis=0)).mean() < 3
                        or min(col.std() for col in np.array_split(actual, 3, axis=1)) < 5):
                    continue
            elif actual.std() > 65 or np.abs(np.diff(actual.astype(np.int16), axis=0)).mean() < 3:
                continue
            pos = np.float32([x0+2*u-x1*w*scale/40, y0+2*v-y1*h*scale/120])
            if np.linalg.norm(pos-origin) > 1.2*w:
                continue
            best = peak, pos, scale, u, v
        if best is None:
            return self._bridge(frame, now)
        score, pos, scale, u, v = best
        if any(p >= score-.045 and np.hypot(i-u, j-v) > .3*w for p,i,j in peaks):
            return None
        x, y = np.rint(pos).astype(int)
        end_x = min(width, x + round(scale*w))
        end_y = min(height, y + round(scale*h))
        if not (left or right):
            # Không vẽ xuyên qua tay nếu chỉ khớp nửa dưới.
            y += round(.53*scale*h)
        x, y = max(0,x), max(0,y)
        if end_x-x < .27*w or end_y-y < .32*h:
            return self._bridge(frame, now)
        if hit is not None:
            a, b, u, v = hit[0]
            if not (left or right) or a >= end_x or u <= x or b >= end_y or v <= y:
                return None
        # Khi có khoảng trống phải khớp hai ảnh mới liên tiếp cùng vị trí.
        # Không đổi trạng thái xác nhận hay mẫu của bộ bám chính.
        if now-seen > .15:
            if (previous is None or not 0 < now-previous[0] <= .15
                    or np.linalg.norm(pos-previous[1]) > .55*w):
                self.candidate = now, pos
                return None
        mask = np.zeros((height, width), bool)
        mask[y:end_y, x:end_x] = True
        self.last = now, pos
        if end_x-x >= 16 and end_y-y >= 48:
            patch = frame[y+10:end_y-6, x+3:end_x-3, 1]
            if patch.std() >= 7:
                self.bridge = now, (x, y, end_x, end_y), patch.copy()
        result = (int(x), int(y), int(end_x), int(end_y)), mask
        self.repeat = now, result
        return result
