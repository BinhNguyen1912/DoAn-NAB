"""Bám nhãn đậm có đầu sáng, không học lại màu từ dự đoán của SAM2."""
import cv2
import numpy as np


class LabelBottle:
    def __init__(self, hue, box):
        self.hue = hue
        self.min_value = 45
        self.size = box[3] - box[1]
        self.last = ((box[0]+box[2])/2, box[3], self.size)
        self.ambiguous = False
        self.oriented_at = None
        self.fragment = None
        self.full_at = self.label_anchor = None
        self.initial_strip = None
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
        obj = cls(tone, box)
        obj.min_value = max(45, .65*np.median(val[band][match[band]]))
        return obj

    @classmethod
    def off_center(cls, patch, box):
        """Chỉ thử trong ô chọn khi nhãn lệch hẳn về một bên."""
        h, w = patch.shape[:2]
        if w < 48 or not 2.6 < h/w < 4.1:
            return None
        # Hai dải phải cùng nằm trong ô kéo. Không tìm sang vật ngoài ô.
        span = round(.30*w)
        candidates = []
        for left in (0, w-span):
            strip = patch[:, left:left+span]
            sample = cv2.resize(strip, (w, h), interpolation=cv2.INTER_LINEAR)
            obj = cls.create(sample, box)
            if obj is None:
                continue
            hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
            ink = cv2.inRange(hsv, (obj.hue-17, 43, 28), (obj.hue+17, 255, 155))
            label = ink[round(.43*h):round(.91*h)]
            if min(part.mean() for part in np.array_split(label, 2)) >= 25:
                obj.initial_strip = box[0]+left, box[0]+left+span, box[1], box[3]
                candidates.append(obj)
        return candidates[0] if len(candidates) == 1 else None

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
            if not self.started and self.initial_strip is not None:
                lo, hi, top, bottom = self.initial_strip
                inside = ((2*(cols+left) >= lo) & (2*(cols+left) < hi)
                          & (2*(rows+y+h) >= top) & (2*(rows+y+h) < bottom))
                if inside.mean() < .12:
                    continue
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
        self.ambiguous = len(candidates) > 1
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

    def _visible_label(self, frame, now):
        """Chỉ nối từ một chai đã xác minh, không dùng mảnh nhãn để khởi tạo."""
        if self.full_at is None or not 0 <= now-self.full_at < 7:
            return None
        stamp, cx, cy, length = self.label_anchor
        if not 0 <= now-stamp < .60:
            return None
        small = cv2.resize(frame, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        ink = cv2.inRange(hsv, (self.hue-19, 48, 40), (self.hue+19, 255, 160))
        merged = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((7, 9), np.uint8))
        matches = []
        for contour in cv2.findContours(merged, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            x, y, w, h = cv2.boundingRect(contour)
            edge = x == 0 or x+w == ink.shape[1]
            narrow = edge and .025*length <= w < .92*h and .20*length < h < .36*length
            if not narrow and not (.14*length < h < .49*length and .21*h < w < .92*h):
                continue
            px, py = 2*x+w, 2*y+h
            if np.hypot(px-cx, py-cy) > .57*length:
                continue
            crop = ink[y:y+h, x:x+w]
            if min(part.mean() for part in np.array_split(crop, 2)) < 54:
                continue
            rows, cols = np.nonzero(crop)
            samples = hsv[y:y+h, x:x+w][crop > 0]
            if np.median(samples[:, 2]) < self.min_value or np.median(samples[:, 1]) < 55:
                continue
            if (rows.std() < .21*h or cols.std() < .15*w
                    or hsv[y:y+h, x:x+w, 2].std() < 12):
                continue
            if (x == 0 or x+w == ink.shape[1]) and now-stamp > .22:
                continue
            matches.append((px, py, w, h))
        if len(matches) != 1:
            self.fragment = None
            if matches:
                self.full_at = self.label_anchor = None
            return None
        px, py, w, h = matches[0]
        if now-stamp > .16:
            old = self.fragment
            self.fragment = now, px, py
            if old is None or not 0 < now-old[0] < .16 or np.hypot(px-old[1], py-old[2]) > .25*length:
                return None
        self.fragment = None
        self.label_anchor = now, px, py, length
        if (x_edge := px-w == 0 or px+w == ink.shape[1]) or self._white_base(hsv, px, py, w, h):
            bottom = min(frame.shape[0], round(py+h+.045*length))
            half = .17*length
            if x_edge:
                half = w+3
            return (max(0, round(px-half)), max(0, round(bottom-length)),
                    min(frame.shape[1], round(px+half)), bottom)
        return (max(0, px-w-4), max(0, py-h-4), min(frame.shape[1], px+w+4), min(frame.shape[0], py+h+4))

    @staticmethod
    def _white_base(hsv, px, py, w, h):
        x, y = (px-w)//2, (py+h)//2
        base = hsv[y:y+5, x:x+w]
        return base.size and cv2.inRange(base, (0, 0, 155), (180, 55, 255)).mean() > 70

    def _oriented(self, frame, now):
        """Đo trục nhãn trên ảnh mới và xác minh đầu xịt ở một trong hai phía."""
        if self.full_at is None or not 0 <= now-self.full_at < 7:
            return None
        stamp, cx, cy, length = self.label_anchor
        if not 0 <= now-stamp < .48:
            return None
        small = cv2.resize(frame, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA)
        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
        ink = cv2.inRange(hsv, (self.hue-20, 40, 32), (self.hue+20, 255, 160))
        blobs = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        hits = []
        for contour in cv2.findContours(blobs, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            if cv2.contourArea(contour) < max(65, .005*length**2):
                continue
            # Nhãn bị cắt làm sai cả góc lẫn chiều dài. Để bộ xử lý mép
            # dùng kích thước lần thấy trọn chai thay vì học từ phần cụt.
            x, y, bw, bh = cv2.boundingRect(contour)
            if not x or not y or x+bw == ink.shape[1] or y+bh == ink.shape[0]:
                continue
            center, (w, h), angle = cv2.minAreaRect(contour)
            size, width = max(w, h), min(w, h)
            if not (.17*length < size < .44*length and .24*size < width < .83*size):
                continue
            center = np.array(center)
            if np.linalg.norm(2*center-[cx, cy]) > .65*length:
                continue
            theta = np.deg2rad(angle + (90 if h > w else 0))
            axis = np.array([np.cos(theta), np.sin(theta)])
            normal = np.array([-axis[1], axis[0]])
            # Lấy mẫu dọc và ngang trục thay vì xoay cả ảnh.
            grid = (center + np.linspace(-1., 1., 41)[:, None, None]*size*axis
                    + np.linspace(-.8, .8, 17)[None, :, None]*width*normal)
            points = np.rint(grid).astype(int)
            valid = ((points >= 0) & (points < hsv.shape[1::-1])).all(axis=2)
            ix, iy = np.clip(points, 0, np.array(hsv.shape[1::-1])-1).transpose(2, 0, 1)
            label = (ink[iy, ix] > 0) & valid
            body = label[12:29, 4:13]
            if min(half.mean() for half in np.array_split(body, 2)) < .25:
                continue
            if label[12:29, [0, 1, -2, -1]].mean() > .35:
                continue
            pixels = hsv[iy, ix]
            colors = pixels[12:29, 4:13][body]
            if np.median(colors[:, 2]) < self.min_value or np.median(colors[:, 1]) < 51:
                continue
            light = (pixels[..., 1] < 52) & (pixels[..., 2] > 166) & valid
            ends = [part[:, 5:12].mean() for part in (light[1:10], light[31:40])]
            if max(ends) < .30 or abs(ends[0]-ends[1]) < .16:
                continue
            # Đầu xịt hẹp hơn nhãn. Không ghép nhãn với cả mảng tường sáng.
            cap = light[31:40] if ends[1] > ends[0] else light[1:10]
            if cap[:, [0, 1, -2, -1]].mean() > .60*max(ends):
                continue
            direction = axis if ends[1] > ends[0] else -axis
            if direction[1] < -.90 and size < .235*length:
                continue
            hits.append((center*2, direction, size))
        if len(hits) != 1:
            if hits:
                self.ambiguous = True
            return None
        center, direction, size = hits[0]
        height = .60*length + .40*np.clip(size*3.45, .72*length, 1.35*length)
        mid = center + direction*.18*height
        extent = abs(direction)*.51*height + abs(direction[::-1])*.18*height
        lo = np.maximum(0, np.floor(mid-extent))
        hi = np.minimum(frame.shape[1::-1], np.ceil(mid+extent))
        self.oriented_at = now
        self.label_anchor = now, *center, height
        return tuple(map(int, (*lo, *hi)))

    def _partial(self, frame, now):
        """Nối nhãn còn lộ dưới đầu chai, không tự gia hạn mốc toàn thân."""
        if self.full_at is None or not 0 <= now-self.full_at < 4:
            return None
        stamp, cx, cy, length = self.label_anchor
        if not 0 <= now-stamp < .24:
            return None
        hsv = cv2.cvtColor(cv2.resize(frame, None, fx=.5, fy=.5, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2HSV)
        bright = cv2.inRange(hsv, (0, 0, 181), (180, 42, 255))
        caps = cv2.morphologyEx(bright, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        matches = []
        for contour in cv2.findContours(caps, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            x, y, w, h = cv2.boundingRect(contour)
            edge = x == 0 or x+w == hsv.shape[1]
            if not (.12*length < h < .23*length and (.18 if edge else .40)*h < w < 1.05*h):
                continue
            px, py = 2*x+w, 2*(y+h)+.33*length
            if np.hypot(px-cx, py-cy) > .39*length:
                continue
            band = hsv[y+h:y+h+round(1.75*h), max(0, x-w//4):x+w+w//4]
            if len(band) < .5*h:
                continue
            ink = cv2.inRange(band, (self.hue-17, 48, 40), (self.hue+17, 255, 160))
            rows, cols = np.nonzero(ink)
            if not len(rows) or np.median(band[ink > 0, 2]) < self.min_value:
                continue
            under_cap = (rows.min() < .19*h and rows.std() > .055*h and cols.std() > .12*w
                         and len(rows) > .039*ink.size)
            # Khi lia, vùng mực nhòe dồn về một phía. Cần thấy thêm đáy trắng.
            base = bright[y+round(2.35*h):y+round(3*h), max(0, x-w//2):x+2*w]
            streak = (rows.std() > .19*h and len(rows) > .031*ink.size
                      and base.size and base.mean() > 5)
            if not (under_cap or streak):
                continue
            # Tránh dải nền có cùng màu tràn ra ngoài thân.
            for side in (hsv[y+h:y+h+len(band), max(0, x-w):max(0, x-w//2)],
                         hsv[y+h:y+h+len(band), x+w+w//2:x+2*w]):
                if side.size and cv2.inRange(side, (self.hue-17, 48, 40), (self.hue+17, 255, 160)).mean() > .8*ink.mean():
                    break
            else:
                matches.append((px, py, 2*y))
        if len(matches) != 1:
            return None
        px, py, top = matches[0]
        self.label_anchor = now, px, py, length
        return (max(0, round(px-.18*length)), top, min(frame.shape[1], round(px+.18*length)),
                min(frame.shape[0], round(top+length)))

    def update(self, frame, now, fresh, blocked):
        if blocked:
            self.oriented_at = None
            self.fragment = None
            self.full_at = self.label_anchor = None
            self.pending = self.box = self.seen = None
            return None
        near = self.seen is not None and 0 <= now-self.seen < .24
        if not fresh:
            visible = self.label_anchor and 0 <= now-self.label_anchor[0] < .14
            return self.box if near or visible else None
        p = self._find(frame, near)
        self.box = None
        if self.ambiguous:
            self.fragment = self.label_anchor = self.full_at = self.pending = self.seen = None
            return None
        if p is None or (not self.started and not self._close(p, self.last)):
            self.pending = self.seen = None
            # Ưu tiên đầu xịt đứng còn rõ khi lia, tránh nhầm đáy chai
            # với đầu xịt trên phần nhãn nhòe.
            self.box = self._partial(frame, now)
            if self.box is None:
                self.box = self._oriented(frame, now)
            if self.ambiguous:
                self.fragment = self.label_anchor = self.full_at = None
            elif self.box is None:
                self.box = self._visible_label(frame, now)
            return self.box
        self.fragment = None
        local = near and self._close(p, self.last)
        if not local and not (self.pending and 0 < now-self.pending[0] < .24
                              and self._close(p, self.pending[1])):
            self.pending = now, p
            # Khi trở lại tư thế đứng, chỉ nối bằng phép đo trên ảnh mới.
            if self.oriented_at is not None and 0 < now-self.oriented_at < .14:
                self.box = self._oriented(frame, now)
                if self.ambiguous:
                    self.pending = self.label_anchor = self.full_at = None
            return self.box
        self.pending = None
        cx, bottom, height = p
        if local:
            height = .68*self.last[2] + .32*height
        self.oriented_at = None
        self.full_at = now
        self.label_anchor = now, cx, bottom-.31*height, height
        self.started = True
        self.seen = now
        self.last = cx, bottom, height
        self.box = (max(0, round(cx-.19*height)), max(0, round(bottom-height)),
                    min(frame.shape[1], round(cx+.19*height)), min(frame.shape[0], round(bottom+.03*height)))
        return self.box
