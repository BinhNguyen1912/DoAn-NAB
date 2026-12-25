"""Bám hộp ngược sáng bằng dải sáng và đường phân cách nắp trong ô chọn."""
import cv2
import numpy as np

from src.compact_case import _seam


class ShadedCase:
    reason = 'case_wait'

    def __init__(self, selection, level):
        self.last = tuple(selection)
        x, y, r, b = self.last
        # Kích thước trung bình trên ảnh giảm một nửa. Các ô trả về dùng ảnh gốc.
        self.size = ((r-x)+(b-y))/4
        self.level = level
        self.template = None
        self.anchor = None
        self.seen = self.pending = self.hit = self.verified = None

    @classmethod
    def create(cls, patch, selection):
        h, w = patch.shape[:2]
        if min(w, h) < 32 or not .78 <= w/h <= 1.62:
            return None
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
        level = int(np.median(hsv[:, :, 2]))
        if not 48 <= level <= 178 or not _seam(gray):
            return None
        if cv2.inRange(hsv, (0, 0, level-28), (180, 48, level+36)).mean() < 168:
            return None
        if cv2.Canny(gray, 50, 110).mean() > 16:
            return None
        return cls(selection, level)

    @staticmethod
    def _lid(gray):
        # Khi không còn gợi ý từ mô hình, đòi rãnh dài và ít họa tiết.
        p = cv2.resize(gray, (32, 32), interpolation=cv2.INTER_AREA).astype(np.int16)
        strip = p[:, 5:27]
        dip = np.minimum(strip[:16], strip[8:24])-strip[4:20]
        return (dip > 9).sum(axis=1).max() >= 15 and p[5:-5, 5:-5].std() < 14

    def _find(self, frame, recent, projected, model, now):
        if projected is not None:
            x, y, r, b = projected
            if (.63 <= (r-x)/max(1,b-y) <= 1.68 and .99*self.size < min(r-x,b-y)
                    and max(r-x,b-y) < 3.2*self.size and b < frame.shape[0]-2):
                patch = frame[y:b, x:r]
                hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
                band = cv2.inRange(hsv, (0, 0, self.level-32), (180, 60, self.level+49))
                gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
                if band.mean() > 100 and gray.std() > 6 and (recent or _seam(gray)):
                    return projected
        height, width = frame.shape[:2]
        small = cv2.resize(frame, (width//2, height//2))
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
        if recent and self.template is not None:
            x, y, r, b = (i//2 for i in self.last)
            pad = int(self.size)
            left, top = max(0, x-pad), max(0, y-pad)
            search = gray[top:b+pad, left:r+pad]
            h, w = self.template.shape
            if search.shape[0] >= h and search.shape[1] >= w:
                matches = cv2.matchTemplate(search, self.template, cv2.TM_CCOEFF_NORMED)
                _, strength, _, (a, c) = cv2.minMaxLoc(matches)
                a, c = a+left, c+top
                core = gray[c+h//5:c+h-h//5, a+w//5:a+w-w//5]
                if (strength >= .68 and c+h < gray.shape[0]-2
                        and abs(float(np.median(core))-self.level) < 14 and 5 < core.std() < 21
                        and cv2.inRange(core, self.level-27, self.level+30).mean() > 185):
                    return (2*a, 2*c, 2*(a+w), 2*(c+h))
        band = cv2.inRange(hsv, (0, 0, self.level-25), (180, 49, self.level+36))
        # Tâm đặc của phần thân ít bị ảnh hưởng khi rãnh nắp dính vào nền.
        k = max(3, int(.12*self.size) | 1)
        filled = cv2.morphologyEx(band, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
        dist = cv2.distanceTransform(filled, cv2.DIST_L2, 3)
        peaks = (dist >= .25*self.size) & (dist == cv2.dilate(dist, np.ones((15, 15), np.uint8)))
        x, y, r, b = self.last
        best = []
        for contour in cv2.findContours(peaks.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            u, v = contour[0, 0].tolist()
            radius = float(dist[v, u])
            if radius > .76*self.size:
                continue
            side = round(np.clip(radius*2.24, .79*self.size, 1.32*self.size))
            left, top = u-side//2, v-side//2
            right, bottom = left+side, top+side
            if left < 0 or top < 0 or right >= gray.shape[1] or bottom >= gray.shape[0]:
                continue
            delta = np.hypot(u-(x+r)/4, v-(y+b)/4)/self.size
            if (recent and delta > 1.45) or bottom >= gray.shape[0]-3:
                continue
            roi = gray[top:bottom, left:right]
            density = band[top:bottom, left:right].mean()/255
            if abs(float(np.median(roi))-self.level) > 15:
                continue
            if density < (.57 if recent else .59):
                continue
            if not recent:
                guided = False
                if model is not None:
                    a, c, p, q = model
                    guided = (.67 < (p-a)/max(1,q-c) < 1.65 and max(p-a,q-c) < 3.3*self.size
                              and np.hypot(u-(p+a)/4, v-(q+c)/4) < .7*self.size)
                if guided:
                    if not (_seam(roi) or _seam(roi.T)):
                        continue
                elif (self.anchor is not None and 0 <= now-self.anchor[0] <= 1.6
                      and np.hypot(u-self.anchor[1], v-self.anchor[2]) < self.size):
                    if not _seam(roi) or roi.std() < 16:
                        continue
                elif not self._lid(roi) or roi.std() < 19:
                    continue
            # So sánh vùng bao quanh với lõi để loại các mảng xám phẳng.
            pad = max(3, side//4)
            ring = band[max(0,top-pad):bottom+pad, max(0,left-pad):right+pad]
            outside = (ring.sum()/255-density*roi.size)/(ring.size-roi.size)
            if density-outside < (.31 if recent else .38):
                continue
            if cv2.Canny(roi, 50, 110).mean() > 40 or np.std(roi) < 9:
                continue
            if (top < pad or left < pad or right+pad > gray.shape[1]) and not _seam(roi):
                continue
            score = density - .5*outside - .12*min(delta, 2)*recent
            best.append((score, (2*left, 2*top, 2*right, 2*bottom)))
        best.sort(reverse=True)
        if best and (len(best) == 1 or best[0][0]-best[1][0] > .08):
            return best[0][1]

    def update(self, frame, now, fresh, blocked, projected=None, model=None):
        if blocked or min(frame.shape[:2]) < 32:
            self.pending = self.hit = self.seen = self.verified = None
            self.reason = 'blocked'
            return None
        if not fresh:
            if self.seen is None or not 0 <= now-self.seen <= .2:
                self.hit = None
                self.reason = 'case_missing'
            return self.hit
        recent = (self.hit is not None and self.seen is not None and 0 <= now-self.seen <= .17
                  and self.verified is not None and 0 <= now-self.verified <= .45)
        # Lóa sáng làm mờ rãnh khi lia. Chỉ kéo dài nếu LK vẫn cho ô
        # gọn, gần và có tương phản thật. Không gia hạn mốc xác minh.
        if (not recent and projected is not None and self.hit is not None
                and self.verified is not None and 0 <= now-self.verified <= 1.05
                and 0 <= now-self.seen <= .17):
            x, y, r, b = projected
            recent = (0 < r-x < 2.8*self.size and 0 < b-y < 2.8*self.size
                      and frame[y:b, x:r].std() > 20)
        box = self._find(frame, recent, projected, model, now)
        self.hit = None
        if box is None:
            self.reason = 'case_missing'
            self.pending = None
            return None

        def close(prev):
            x, y, r, b = prev
            return np.hypot(box[0]+box[2]-x-r, box[1]+box[3]-y-b) < 6.6*self.size

        if (recent and close(self.last) or
                self.pending and 0 < now-self.pending[0] <= .2 and close(self.pending[1])):
            self.last = self.hit = box
            x, y, r, b = box
            gray = cv2.cvtColor(frame[y:b, x:r], cv2.COLOR_BGR2GRAY)
            self.template = cv2.resize(gray, ((r-x)//2, (b-y)//2))
            if _seam(gray) or _seam(gray.T):
                self.verified = now
                self.anchor = now, (x+r)/4, (y+b)/4
            self.seen = now
            self.pending = None
            self.reason = 'case_match'
        else:
            self.pending = now, box
            self.reason = 'case_confirm'
        return self.hit
