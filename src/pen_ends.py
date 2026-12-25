"""Bám vật dài có hai đầu cùng màu và thân nhạt, chỉ dùng cho hiển thị."""
from collections import deque

import cv2
import numpy as np


class MotionRates:
    """Đếm ảnh khác nhau nhìn thấy ở vòng vẽ, lượt vẽ và bước AI trong hai giây."""

    def __init__(self):
        self.samples = deque()
        self.previous = None
        self.count = 0
        self.reported = None
        self.values = {}

    def update(self, frame, seq, now):
        fresh = (self.previous is None or self.previous.shape != frame.shape
                 or cv2.norm(frame, self.previous, cv2.NORM_INF) != 0)
        if fresh:
            self.previous = frame.copy()
            self.count += 1
        self.samples.append((now, self.count, seq))
        while len(self.samples) > 1 and self.samples[1][0] <= now - 2:
            self.samples.popleft()
        start, count, step = self.samples[0]
        dt = now - start
        if dt >= 1 and (self.reported is None or now - self.reported >= 1):
            self.reported = now
            self.values = dict(new_fps=round((self.count - count) / dt, 1),
                               draw_fps=round((len(self.samples) - 1) / dt, 1),
                               sam_fps=round((seq - step) / dt, 1))
        return fresh

    def draw(self, img):
        if self.values and img.shape[1] >= 300 and img.shape[0] >= 60:
            label = 'FPS   NEW {new_fps:.1f}   VIEW {draw_fps:.1f}   SAM2 {sam_fps:.1f}'.format(**self.values)
            for color, thickness in [((15, 18, 22), 3), ((245, 245, 245), 1)]:
                cv2.putText(img, label, (12, 22), cv2.FONT_HERSHEY_SIMPLEX,
                            0.44, color, thickness, cv2.LINE_AA)


class PenEnds:
    """Chỉ học khi chọn ô. Dự đoán không tự sinh bằng chứng hay cập nhật SAM2."""

    @classmethod
    def create(cls, patch, selection):
        h, w = patch.shape[:2]
        strip = patch if h >= w else patch.transpose(1, 0, 2)
        length, width = strip.shape[:2]
        if length < 65 or length < 3.5 * width:
            return None
        hsv = cv2.cvtColor(strip, cv2.COLOR_BGR2HSV)
        n = length // 4
        ends = np.vstack((hsv[:n], hsv[-n:]))
        vivid = ends[ends[:, :, 1] >= 75]
        if len(vivid) < ends.shape[0] * width * 0.12:
            return None
        hue = int(np.bincount(vivid[:, 0] // 6, minlength=30).argmax()) * 6 + 3
        delta = (hsv[:, :, 0].astype(int) - hue + 90) % 180 - 90
        strength = np.where(abs(delta) <= 15, hsv[:, :, 1], 0)
        # Ô kéo rộng chứa nhiều nền. Lấy phần màu trong từng đầu thay
        # vì mặc định mỗi đầu chiếm gần hết bề ngang do người dùng chọn.
        wide = width * 8 > length
        tips = min(np.percentile(x, 88 if wide else 82) for x in (strength[:n], strength[-n:]))
        if tips < 80:
            return None
        hue = (hue + round(np.median(delta[strength >= 75]))) % 180
        sat = round(np.clip(np.percentile(strength, 65), 82, 108))
        if wide:
            sat = max(sat, round(min(105, tips * .85)))
        obj = cls(length, hue, sat, selection)
        sample = ends[(abs((ends[:, :, 0].astype(int)-hue+90) % 180-90) <= 15)
                      & (ends[:, :, 1] >= sat)]
        if len(sample):
            obj.cap_color = np.median(sample[:, 1:], axis=0)
        obj.band_ratio = obj._sample_band(hsv)
        # Thân trong có vệt ruột cùng màu ở giữa mẫu người dùng chọn.
        shaft = strength[2*length//5:3*length//5]
        obj.ink_core = (obj.band_ratio is None and 15 <= hue <= 164
                        and np.median((shaft >= 40).sum(axis=1)) >= .017*length)
        # Dải gần nắp có thể nằm vào phần giữa nếu người dùng cắt đuôi.
        if obj.band_ratio is None and np.percentile(strength[2*length//5:3*length//5], 75) > tips * .76:
            return None
        return obj

    def __init__(self, length, hue, sat, selection):
        self.fragment = None
        self.fragment_box = None
        self.rapid = None
        self.rapid_suspended = False
        self.ink_core = False
        self.thin_at = self.thin_pending = None
        self.band_ratio = None
        self.band_at = None
        self.length = length
        self.spans = deque(maxlen=5)
        self.anchor = None
        self.scale = 1.
        self.tip_at = None
        self.hue = hue
        self.sat = sat
        self.clutter = None
        self.origin = np.array(selection, float).reshape(2, 2).mean(axis=0)
        self.last = None
        self.velocity = np.zeros(2)
        self.seen_at = None
        self.body_at = None
        self.strong_at = None
        self.partial = 0
        self.hits = 0
        self.pending = None
        self.cached = None
        self.display_axis = self.display_at = None
        self.pan = self.pan_at = None
        self.pan_speed = np.zeros(2)
        self.cap_pending = self.cap_at = None
        self.cap_memory = self.cap_candidate = None
        self.cap_level = self.sat
        self.faint_pan = False
        self.cap_motion = np.zeros(2)
        self.cap_count = 0
        self.cap_uncertain = False
        self.cap_color = self.cap_track = self.cap_box = None
        self.switch_at = self.switch_origin = None
        self.pair_interval = .25
        self.confirm_interval = .16
        self.reason = 'ends_missing'
        self.kernels = [np.ones((k, k), np.uint8) for k in (5, 7)]

    def _regions(self, hsv, index, searching, zoom=False):
        level = round(self.sat * (1., .86, .66)[index])
        low, high = self.hue - 15, self.hue + 15
        mask = cv2.inRange(hsv, (max(0, low), level, 65), (min(high, 179), 255, 255))
        if low < 0 or high > 179:
            mask |= cv2.inRange(hsv, ((low % 180 if low < 0 else 0), level, 65),
                                (179 if low < 0 else high % 180, 255, 255))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self.kernels[index % 2])
        scale = self.length * (1. if searching else self.scale) / 234
        area_limit = 3500 if searching else 2300
        if zoom:
            scale *= 1.5
        stats = cv2.connectedComponentsWithStats(mask)[2][1:]
        return [(x + w/2, y + h/2, area, w, h) for x, y, w, h, area in stats.tolist()
                if (95 if index else 140) * scale**2 < area < area_limit * scale**2
                and 16 * scale < max(w, h) < 140 * scale and min(w, h) < (80 if zoom else 49) * scale]

    @staticmethod
    def _body(frame, points, pale_only=False):
        # Kiểm tra nhiều lát cắt vuông góc giữa hai đầu. Hai đốm màu
        # đứng riêng trên nền phẳng không tạo ra dải thân ở giữa.
        p, q = points
        dx, dy = q-p
        axis = p + np.linspace(.35, .65, 11)[:, None] * (q-p)
        offsets = np.array([-.095, -.025, 0., .025, .095])[:, None] * [-dy, dx]
        grid = np.rint(axis[:, None] + offsets).astype(int)
        h, w = frame.shape[:2]
        samples = frame[grid[:, :, 1].clip(0, h-1), grid[:, :, 0].clip(0, w-1)].astype(float)
        core = samples[:, 1:4].mean(axis=1)
        contrast = np.abs(core[:, None] - samples[:, [0, 4]]).mean(axis=2)
        visible = contrast.min(axis=1) >= 7
        if pale_only:
            # Không tính lát cắt ăn vào chính mảng màu của hai đầu.
            maximum = core.max(axis=1)
            visible &= np.ptp(core, axis=1) < .28 * maximum
        return np.count_nonzero(visible) >= 5

    def evidence(self, frame):
        if self.reason in ('ends_cap', 'ends_band_fragment') and self.cap_box is not None:
            # Chỉ xác nhận hiển thị bằng pixel màu nắp hiện tại, không cấp cho SAM2.
            x, y, u, v = self.cap_box
            roi = cv2.cvtColor(frame[y:v, x:u], cv2.COLOR_BGR2HSV)
            delta = abs((roi[:, :, 0].astype(int)-self.hue+90) % 180-90)
            evidence = np.zeros(frame.shape[:2], bool)
            evidence[y:v, x:u] = (delta <= 15) & (roi[:, :, 1] >= self.cap_level) & (roi[:, :, 2] >= 65)
            return evidence
        if self.reason != 'ends_pair' or self.hits < 3 or self.cached is None:
            return None
        # Chỉ tô phần màu quan sát thấy trong dải bút. Không tô cả bàn tay.
        p, q = self.cached
        stripe = np.zeros(frame.shape[:2], np.uint8)
        cv2.line(stripe, tuple(p.astype(int)), tuple(q.astype(int)), 1,
                 max(3, round(np.linalg.norm(q-p) * .065)))
        ys, xs = np.nonzero(stripe)
        if not len(xs):
            return None
        hsv = cv2.cvtColor(frame[ys, xs][None], cv2.COLOR_BGR2HSV)[0]
        distance = abs((hsv[:, 0].astype(int) - self.hue + 90) % 180 - 90)
        stripe[ys, xs] = (distance <= 15) & (hsv[:, 1] >= self.sat * .8)
        return stripe.view(bool)

    def _tip_pair(self, frame, hsv, now, singles):
        """Một đầu rõ và mảnh màu thật ở đầu còn lại, không học từ phần bị che."""
        if (not singles or self.anchor is None or self.hits < 2 or self.strong_at is None
                or now-self.strong_at > .85 or self.seen_at is None
                or now-(self.tip_at if self.tip_at is not None else self.seen_at) > .16):
            return None
        tip = np.array(singles[0][:2])
        if any(np.linalg.norm(tip-s[:2]) > self.length*.08 for s in singles[1:]):
            return None
        axis = self.anchor[1]-self.anchor[0]
        span = float(np.median(self.spans))
        axis = axis * (span / np.linalg.norm(axis))
        dist = np.linalg.norm(self.anchor-tip, axis=1)
        if min(dist) > .20*span:
            return None
        expected = tip + (axis if dist.argmin() == 0 else -axis)
        radius = max(7, round(span*.15))
        x, y = np.rint(expected).astype(int)
        if not (0 <= x < hsv.shape[1] and 0 <= y < hsv.shape[0]):
            return None
        left, top = max(0, x-radius), max(0, y-radius)
        roi = hsv[top:y+radius+1, left:x+radius+1]
        delta = abs((roi[:, :, 0].astype(int)-self.hue+90) % 180-90)
        mask = ((delta <= 12) & (roi[:, :, 1] >= self.sat*.65) & (roi[:, :, 2] >= 55))
        stats = cv2.connectedComponentsWithStats(mask.astype(np.uint8))[2][1:]
        parts = [(left+u+w/2, top+v+h/2) for u, v, w, h, a in stats.tolist()
                 if min(w, h) >= 4 and max(18, .0012*span**2) <= a <= .045*span**2]
        if len(parts) != 1 or np.linalg.norm(parts[0]-expected) > span*.13:
            return None
        points = np.array([tip, .65*expected + .35*np.array(parts[0])])
        middle = points.mean(axis=0)
        self.tip_body = (self._body(frame, points)
                         or self._body(frame, np.array([tip, middle]))
                         or self._body(frame, np.array([middle, points[1]])))
        if now-self.strong_at > .14 and not self.tip_body:
            return None
        self.tip_at = now
        return points

    @staticmethod
    def _ridge(frame, points):
        """Tìm vệt thân mảnh lệch tâm trong ảnh nhòe, so với hai bên nền."""
        p, q = points
        dx, dy = q-p
        centers = p + np.linspace(.38, .62, 13)[:, None]*(q-p)
        offsets = np.linspace(-.15, .15, 17)[:, None]*[-dy, dx]
        grid = np.rint(centers[:, None] + offsets).astype(int)
        h, w = frame.shape[:2]
        if (grid < 0).any() or (grid[:, :, 0] >= w).any() or (grid[:, :, 1] >= h).any():
            return False
        pixels = frame[grid[:, :, 1], grid[:, :, 0]].astype(float)
        left = pixels[:, :2].mean(axis=1, keepdims=True)
        right = pixels[:, -2:].mean(axis=1, keepdims=True)
        core = pixels[:, 5:12]
        # Vệt sáng/tối xuất hiện trên đa số lát cắt, cùng vị trí.
        peak = np.maximum(core-np.maximum(left, right), np.minimum(left, right)-core)
        return bool(np.any((peak >= 3).sum(axis=0) >= 7))

    def _thin_pair(self, frame, hsv, now):
        """Khi lóa hoặc nhòe, đo lại hai đầu và ruột màu trên ảnh mới."""
        if (not self.ink_core or self.anchor is None or self.strong_at is None
                or not 0 <= now-self.strong_at <= .85 or self.switch_at is not None):
            return None
        ref = self.anchor
        axis = ref[1]-ref[0]
        span = np.linalg.norm(axis)
        normal = np.array([-axis[1], axis[0]])/span
        mask = cv2.inRange(hsv, (int(self.hue)-15, int(.60*self.sat), 52),
                           (int(self.hue)+15, 255, 255))
        parts = []
        for contour in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            x, y, w, h = cv2.boundingRect(contour)
            if (.07*span < max(w, h) < .76*span and 3 <= min(w, h) < .34*span
                    and cv2.contourArea(contour) > .0035*span**2):
                parts.append(np.array([x+w/2, y+h/2]))
        if not 1 <= len(parts) <= 2:
            return None
        p = parts[0]
        if len(parts) == 2:
            q = parts[1]
        else:
            # Khi chỉ còn một lõi đậm, dò đầu kia trên các trục gần trục cũ.
            # Không nhận một vệt sáng trên nền làm thân bút.
            along = np.linspace(.24, 1.26, 44)
            angles = np.linspace(-.43, .43, 29)
            rays = axis*np.cos(angles[:, None])+span*normal*np.sin(angles[:, None])
            rays = np.vstack((rays, -rays))
            grid = p+rays[:, None, :]*along[None, :, None]
            h, w = hsv.shape[:2]
            x, y = np.rint(grid).astype(int).transpose(2, 0, 1)
            valid = (x >= 0) & (x < w) & (y >= 0) & (y < h)
            hue, sat, val = hsv[y.clip(0, h-1), x.clip(0, w-1)].astype(int).transpose(2, 0, 1)
            ink = (abs(hue-self.hue) <= 16) & (val >= 48) & valid
            body = (ink & (sat >= 25) & (along <= .69)).sum(axis=1)
            tip = ink & (sat >= .34*self.sat) & (along >= .75)
            score = (np.minimum(sat, self.sat)*tip).sum(axis=1)
            score[(body < 5) | (tip.sum(axis=1) < 3)] = 0
            best = int(score.argmax())
            rivals = rays[score >= .84*score[best]]
            if not score[best] or np.any(np.linalg.norm(rivals-rays[best], axis=1) > .20*span):
                return None
            q = p+rays[best]*np.mean(along[tip[best]])
        # Ruột phải đậm màu hơn nền cạnh bút. Loại màn cửa và nền xanh
        # có cùng sắc độ kéo dài từ nắp qua bàn tay.
        dx, dy = q-p
        centers = p+np.linspace(.30, .86, 18)[:, None]*(q-p)
        across = np.array([-.16, -.04, -.02, 0., .02, .04, .16])[:, None]*[-dy, dx]
        ix, iy = np.rint(centers[:, None]+across).astype(int).transpose(2, 0, 1)
        hue, sat, _ = hsv[iy.clip(0, hsv.shape[0]-1), ix.clip(0, hsv.shape[1]-1)].astype(int).transpose(2, 0, 1)
        tint = np.where(abs(hue-self.hue) <= 18, sat, 0)
        core = tint[:, 1:-1].max(axis=1)
        if (core > tint[:, [0, -1]].max(axis=1)+10).sum() < 7:
            return None
        points = np.array([p, q])
        if (q-p) @ axis < 0:
            points = points[::-1]
        if (np.linalg.norm(points.mean(axis=0)-ref.mean(axis=0)) > min(2.4, .82+8*(now-self.strong_at))*span
                or np.linalg.norm(points[1]-points[0]-axis) > .52*span
                or not .72*span < np.linalg.norm(q-p) < 1.31*span
                or (core > 29).sum() < 6
                or self._white_shaft(hsv, points)
                or not (self._body(frame, points) or self._ridge(frame, points))):
            return None
        return points

    @staticmethod
    def _white_shaft(hsv, points):
        """Thân trắng đặc không có ruột màu dù phía sau có thêm đốm xanh."""
        p, q = points
        dx, dy = q-p
        middle = p+np.linspace(.36, .64, 11)[:, None]*(q-p)
        grid = middle[:, None]+np.linspace(-.034, .034, 5)[:, None]*[-dy, dx]
        x, y = np.rint(grid).astype(int).transpose(2, 0, 1)
        samples = hsv[y.clip(0, hsv.shape[0]-1), x.clip(0, hsv.shape[1]-1)]
        white = (samples[..., 1] < 23) & (samples[..., 2] > 180)
        return np.count_nonzero(white) >= 47

    def _ink_extension(self, hsv, center, length, size):
        """Chỉ nối ô đến phần ruột còn đo được, kể cả khi tay che đầu kia."""
        angles = np.arange(96)*np.pi/48
        axes = np.column_stack((np.cos(angles), np.sin(angles)))
        along = np.linspace(.22, 1.14, 42)
        offsets = np.array([-.15, -.024, 0, .024, .15])
        normals = axes[:, ::-1]*[-1, 1]
        grid = center+length*(axes[:, None, None]*along[None, :, None, None]
                              + normals[:, None, None]*offsets[None, None, :, None])
        x, y = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
        h, w = hsv.shape[:2]
        valid = (x >= 0) & (x < w) & (y >= 0) & (y < h)
        hue, sat, val = hsv[y.clip(0, h-1), x.clip(0, w-1)].astype(int).transpose(3, 0, 1, 2)
        ink = np.where(valid & (abs(hue-self.hue) < 17) & (val > 52), sat, 0)
        core = np.median(ink[:, :, 1:4], axis=2)
        ridge = (core >= 31) & (core > 11+ink[:, :, [0, 4]].max(axis=2))
        shaft = ridge & (along > max(.30, .5*max(size)/length+.04))
        scores = shaft.sum(axis=1)
        best = scores.argmax()
        if (scores[best] < 9 or not shaft[best, :16].any()
                or np.any(axes[scores >= .80*scores[best]] @ axes[best] < .94)):
            return None
        distances = along[shaft[best]]
        # Không bắc qua khoảng trống để ghép ruột với vật ở xa.
        jumps = np.flatnonzero(np.diff(distances) > .15)
        if jumps.size:
            distances = distances[:jumps[0]+1]
        if len(distances) < 8 or distances[-1] < .52:
            return None
        end = center+length*distances[-1]*axes[best]
        pad = .065*length
        lo = np.minimum(center-size/2, end-pad)
        hi = np.maximum(center+size/2, end+pad)
        return tuple(map(int, (*np.maximum(0, lo), *np.minimum([w-1, h-1], hi))))

    def _rapid_pair(self, frame, hsv, now):
        """Dò hai đầu mảnh bằng ảnh mới khi lia làm giảm độ bão hòa."""
        warning = self.switch_at is not None
        limit = 1.45 if warning else .85
        if (self.rapid_suspended or not self.ink_core or self.anchor is None or self.strong_at is None
                or not 0 <= now-self.strong_at < limit or not self.spans):
            return None
        span = float(np.median(self.spans))
        prior = self.anchor
        age = now-self.strong_at
        if self.rapid is not None and 0 <= now-self.rapid[0] < .18:
            age, prior = now-self.rapid[0], self.rapid[1]
        elif self.display_at is not None and 0 <= now-self.display_at < .18:
            age, prior = now-self.display_at, self.draw_points
        elif self.last is not None and 0 <= now-self.seen_at < .23:
            age, prior = now-self.seen_at, self.last
        elif self.pan_at is not None and 0 < now-self.pan_at < .18:
            age, prior = now-self.pan_at, self.pan
        if not 0 <= age < (.16 if warning else .18):
            return None
        # Không ép hướng dịch chuyển. Giới hạn cả khi người dùng đảo chiều.
        radius = min(.80 if warning else 1.4, .72+9*age)*span
        lo = np.maximum(0, prior.min(axis=0)-radius).astype(int)
        hi = np.minimum(hsv.shape[1::-1], prior.max(axis=0)+radius).astype(int)
        roi = hsv[lo[1]:hi[1], lo[0]:hi[0]]
        level = max(41, round(.43*self.sat))
        mask = cv2.inRange(roi, (self.hue-16, level, 45), (self.hue+16, 255, 255))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        parts = []
        for g in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            x, y, w, h = cv2.boundingRect(g)
            area = cv2.contourArea(g)
            if min(w, h) < 4 or area < .0024*span**2 or max(w, h) < .055*span:
                continue
            if max(w, h) > 1.02*span or min(w, h) > .36*span:
                continue
            patch = roi[y:y+h, x:x+w, 1]
            weights = np.where(mask[y:y+h, x:x+w], (patch.astype(float)-level+2)**2, 0.)
            m = cv2.moments(weights)
            point = lo+[x+m['m10']/m['m00'], y+m['m01']/m['m00']]
            if np.linalg.norm(point-prior, axis=1).min() > radius:
                continue
            parts.append((point, area, np.sqrt(weights.max())+level-2))
        if not 2 <= len(parts) <= 7:
            return None
        pairs = []
        for i, (p, area, sat) in enumerate(parts):
            for q, area2, sat2 in parts[:i]:
                d = q-p
                length = np.linalg.norm(d)
                if (not .71*span < length < 1.28*span or max(sat, sat2) < .54*self.sat
                        or max(area, area2) < .009*span**2):
                    continue
                points = np.array([p, q])
                if d @ (prior[1]-prior[0]) < 0:
                    points = points[::-1]
                if (np.linalg.norm(points-prior, axis=1).max() > radius
                        or np.linalg.norm(points[1]-points[0]-prior[1]+prior[0]) > .54*span):
                    continue
                if self._white_shaft(hsv, points):
                    continue
                # Phải có vệt ruột xanh ở giữa nổi rõ hơn nền hai bên.
                mid = p+np.linspace(.24, .76, 19)[:, None]*d
                cross = np.array([-.18, -.045, -.02, 0, .02, .045, .18])[:, None]*[-d[1], d[0]]
                grid = np.rint(mid[:, None]+cross).astype(int)
                if (grid < 0).any() or (grid >= hsv.shape[1::-1]).any():
                    continue
                hue, s, v = hsv[grid[..., 1], grid[..., 0]].astype(int).transpose(2, 0, 1)
                ink = np.where((abs(hue-self.hue) <= 19) & (v >= 42), s, 0)
                core = ink[:, 1:-1].max(axis=1)
                dark = core > ink[:, [0, -1]].max(axis=1)+10
                if (dark & (core >= 26)).sum() < 5:
                    if (age > .17 or min(area, area2) < .005*span**2
                            or (core >= 22).sum() < 6 or (core >= 36).sum() < 2
                            or min(sat, sat2) < 49 or not self._body(frame, points)):
                        continue
                if not (self._body(frame, points) or self._ridge(frame, points)
                        or (age < .15 and dark.sum() >= 10 and (core >= 28).sum() >= 8)):
                    continue
                pairs.append(points)
        if len(pairs) > 1:
            # Hai mảnh do lóa phải nằm trên cùng một đường, không ghép hai bút.
            best = min(pairs, key=lambda pair: abs(np.linalg.norm(pair[0]-pair[1])-span))
            dx, dy = best[1]-best[0]
            for pair in pairs:
                if (np.abs((pair-best) @ [-dy, dx]).max() > .07*span**2
                        or np.linalg.norm(pair-best, axis=1).max() > .36*span):
                    return None
            return best
        if len(pairs) != 1:
            return None
        return pairs[0]

    def _pan_pair(self, frame, hsv, now):
        """Tìm hai đầu trên ảnh hiện tại khi bộ lọc hình thái làm mất nắp nhòe."""
        if (self.hits < 2 or self.anchor is None or self.strong_at is None or now-self.strong_at > .85
                or self.pan_at is None or not 0 < now-self.pan_at <= .16):
            return None
        prior = self.pan
        dt = now-self.pan_at
        predicted = prior + self.pan_speed * min(dt, .08)
        axis = prior[1]-prior[0]
        span = float(np.median(self.spans))
        margin = .62*span
        x, y = np.maximum(0, predicted.min(axis=0)-margin).astype(int)
        u, v = np.minimum(hsv.shape[1::-1], predicted.max(axis=0)+margin).astype(int)
        if u <= x or v <= y:
            return None
        roi = hsv[y:v, x:u]
        delta = abs((roi[:, :, 0].astype(int)-self.hue+90) % 180 - 90)
        mask = ((delta <= 19) & (roi[:, :, 1] >= max(43, self.sat*.49))
                & (roi[:, :, 2] >= 48)).astype(np.uint8)
        stats = cv2.connectedComponentsWithStats(mask)[2][1:]
        candidates = []
        for left, top, w, h, count in stats.tolist():
            if not (.003*span**2 < count < .11*span**2 and .07*span < max(w, h) < .72*span
                    and 4 <= min(w, h) < .32*span):
                continue
            pt = np.array([x+left+w/2, y+top+h/2])
            dist = np.linalg.norm(predicted-pt, axis=1)
            if min(dist) > .57*span:
                continue
            patch = roi[top:top+h, left:left+w, 1]
            colored = mask[top:top+h, left:left+w]
            strong = np.count_nonzero((patch >= self.sat*.82) & (colored > 0)) >= .002*span**2
            candidates.append((pt, dist.argmin(), strong))
        # Hai mảnh cùng phía chỉ gộp nếu nằm dọc trục, một mảnh nhạt
        # và một mảnh đậm. Hai đầu đậm cạnh nhau vẫn bị coi là mơ hồ.
        if 3 <= len(candidates) <= 4:
            candidates = [(pt, end, strong) for pt, end, strong in candidates
                          if strong or not any(j == end and vivid and np.linalg.norm(pt-other) < .46*span
                                               and abs((pt-other) @ [-axis[1], axis[0]]) < .09*span**2
                                               for other, j, vivid in candidates)]
        if len(candidates) != 2 or candidates[0][1] == candidates[1][1] or not any(c[2] for c in candidates):
            return None
        points = np.array([c[0] for c in sorted(candidates, key=lambda c: c[1])])
        along = points[1]-points[0]
        if (not .76*span < np.linalg.norm(along) < 1.26*span
                or np.linalg.norm(axis-along) > .35*span
                or np.linalg.norm((points-prior).mean(axis=0)) > .83*span):
            return None
        # Cần dải thân khác nền hai bên. Không cho hai đốm rời tự xác nhận.
        self.pan_body = self._ridge(frame, points) or any(
            self._body(frame, points+k*along, pale_only=True) for k in (0, -.14, .14))
        if not self.pan_body:
            # Lia làm mất tương phản thân. Chỉ nối rất ngắn khi cả hai
            # đầu tiếp tục đi cùng hướng và sát dự đoán trên ảnh mới.
            displacement = (points-prior).mean(axis=0)
            if (now-self.strong_at > .14 or np.linalg.norm(displacement) < .12*span
                    or displacement @ self.pan_speed <= 0
                    or np.linalg.norm(points-predicted, axis=1).max() > .29*span):
                return None
        return points

    @staticmethod
    def _outer_regions(regions, length):
        """Bỏ mảnh ruột nhỏ nằm giữa hai đầu thẳng hàng, không ghép hai bút."""
        if len(regions) != 3:
            return regions
        pts = np.array([r[:2] for r in regions])
        dist = np.linalg.norm(pts[:, None]-pts, axis=2)
        i, j = np.unravel_index(dist.argmax(), dist.shape)
        k = 3-i-j
        span = dist[i, j]
        if not .46*length < span < 1.32*length:
            return regions
        axis = (pts[j]-pts[i])/span
        delta = pts[k]-pts[i]
        if (.10*span < delta @ axis < .90*span and abs(delta @ [-axis[1], axis[0]]) < .065*span
                and regions[k][2] < .88*min(regions[i][2], regions[j][2])
                and max(regions[i][2], regions[j][2]) < 2.6*min(regions[i][2], regions[j][2])):
            return [regions[i], regions[j]]
        return regions

    def _shaft_tint(self, hsv, points):
        """Kiểm dải ruột theo màu mẫu, loại cạnh tay hoặc nền trơn."""
        p, q = points
        dx, dy = q-p
        centers = p + np.linspace(.36, .68, 13)[:, None]*(q-p)
        offsets = np.linspace(-.036, .036, 7)[:, None]*[-dy, dx]
        grid = np.rint(centers[:, None]+offsets).astype(int)
        if (grid < 0).any() or (grid >= hsv.shape[1::-1]).any():
            return False
        samples = hsv[grid[:, :, 1], grid[:, :, 0]]
        delta = abs((samples[:, :, 0].astype(int)-self.hue+90) % 180-90)
        tint = (delta <= 20) & (samples[:, :, 1] >= 28) & (samples[:, :, 2] >= 48)
        return np.count_nonzero(tint.sum(axis=1) >= 2) >= 8

    def _visible_cap(self, hsv, now):
        """Theo mảng nắp đã xác minh, không kéo trục xuyên qua tay."""
        if self.cap_color is None or self.anchor is None or self.strong_at is None:
            return None
        length = np.linalg.norm(self.anchor[1]-self.anchor[0])
        previous = self.cap_track
        pending, self.cap_candidate = self.cap_candidate, None
        recovering = False
        if previous is None or now-previous[0] > .24:
            if now-self.strong_at <= .22 and self.hits >= 2:
                reference = self.anchor
            elif (self.cap_memory is not None and self.switch_at is None
                  and 0 < now-self.cap_memory[0] <= .65):
                # Chỉ mở lại mốc nắp đã bám ổn định. Không dùng tọa độ cũ để vẽ.
                previous = self.cap_memory
                reference = previous[1][None, :]
                recovering = True
            else:
                return None
        else:
            reference = previous[1][None, :]
        regions = self._exclude_background(self._regions(hsv, 0, True))
        zoom = previous is not None and max(previous[2]) > .49*length
        if zoom and (not regions or max(r[2] for r in regions) < .026*length**2):
            larger = self._regions(hsv, 0, True, zoom=True)
            if larger and max(r[2] for r in larger) > .028*length**2:
                regions = larger
        level = self.sat
        if (not recovering and previous is not None and self.cap_memory is not None
                and now-previous[0] < .14 and (not regions or (len(regions) == 1
                and max(regions[0][3:]) < .28*length))):
            # Vệt nhòe chỉ nối khi đang bám, đúng màu, gần mốc và còn lõi đậm.
            faint = [r for r in self._exclude_background(self._regions(hsv, 2, True))
                     if np.linalg.norm(previous[1]-r[:2]) < .55*length
                     and max(r[3:]) > .20*length and max(r[3:]) > 1.6*min(r[3:])]
            if 1 <= len(faint) <= 2:
                regions = faint
                level = round(self.sat*.66)
        if 2 <= len(regions) <= 3 and previous is not None:
            # Các vệt đứt khi lia phải thẳng hàng và nằm gọn trong một nắp.
            pts = np.array(regions)
            lo = (pts[:, :2]-pts[:, 3:]/2).min(axis=0)
            hi = (pts[:, :2]+pts[:, 3:]/2).max(axis=0)
            size = hi-lo
            major = size.argmax()
            order = pts[pts[:, major].argsort()]
            gap = np.diff(order[:, major])-(order[1:, major+3]+order[:-1, major+3])/2
            if (max(size) < min(.96*length, 2.95*max(previous[2]))
                    and min(size) < .28*length and max(size) > 2*min(size)
                    and np.ptp(pts[:, 1-major]) < .13*length and max(gap) < .18*length):
                regions = [(*((lo+hi)/2), pts[:, 2].sum(), *map(int, size))]
        if len(regions) == 2:
            big, little = sorted(regions, key=lambda r: -r[2])
            dx, dy = abs(big[0]-little[0]), abs(big[1]-little[1])
            if little[2] < .24*big[2]:
                regions = [big]
            elif (np.hypot(dx, dy) < .46*length and
                  ((dx < .065*length and dy < (big[4]+little[4])/2+.125*length)
                   or (dy < .065*length and dx < (big[3]+little[3])/2+.125*length))):
                # Hai đoạn sát và cùng trục thuộc nắp bị đứt màu.
                pts = np.array([big, little])
                lo = (pts[:, :2]-pts[:, 3:]/2).min(axis=0)
                hi = (pts[:, :2]+pts[:, 3:]/2).max(axis=0)
                regions = [(*((lo+hi)/2), big[2]+little[2], *map(int, hi-lo))]
        if len(regions) != 1:
            if len(regions) > 1 and np.ptp(np.array(regions)[:, :2], axis=0).max() > .8*length:
                self.cap_memory = None
            self.cap_track = None
            return None
        x, y, area, w, h = regions[0]
        center = np.array([x, y])
        radius = .23 if self.cap_uncertain else .48
        if recovering:
            radius = .40
            # Mở dọc hướng đã đo khi nắp vừa di chuyển nhanh, không vẽ dự đoán.
            step = self.cap_motion
            distance = np.linalg.norm(step)
            delta = center-previous[1]
            aligned = distance > .09*length and delta @ step >= .8*distance*np.linalg.norm(delta)
            if aligned:
                radius = min(.85, .32+2.5*(now-previous[0]))
                offset = step*min(4., .62*length/distance)
                reference = np.vstack((reference, previous[1]+offset))
        elif previous is not None and self.cap_uncertain:
            radius = .36 if self.cap_memory is not None else .23
        if np.linalg.norm(reference-center, axis=1).min() > radius*length:
            return None
        if not .16*length < max(w, h) < (1.32 if zoom else .82)*length or area < .009*length**2:
            return None
        left, top = int(x-w/2), int(y-h/2)
        roi = hsv[top:top+h, left:left+w]
        diff = abs((roi[:, :, 0].astype(int)-self.hue+90) % 180-90)
        mask = (diff <= 15) & (roi[:, :, 1] >= level) & (roi[:, :, 2] >= 65)
        pixels = roi[mask]
        if level < self.sat and np.count_nonzero(pixels[:, 1] >= .8*self.sat) < .004*length**2:
            return None
        sparse = len(pixels) < .42*max(w, h)*min(w, h, .16*length)
        if sparse and (recovering or self.cap_memory is None or len(pixels) < .30*max(w, h)*min(w, h, .16*length)):
            return None
        sat, val = np.median(pixels[:, 1:], axis=0)
        hue_delta = np.median((pixels[:, 0].astype(int)-self.hue+90) % 180-90)
        if (abs(hue_delta) > 9
                or abs(sat-self.cap_color[0]) > 68 or abs(val-self.cap_color[1]) > 82
                or pixels[:, 1:].std(axis=0).max() < 9):
            self.cap_track = None
            return None
        small, large = sorted(cv2.minAreaRect(cv2.findNonZero(mask.astype(np.uint8)))[1])
        if sparse and large < 2.4*small:
            return None
        if small < 4 or large < 1.55*small or small > (.32 if zoom else .24)*length:
            return None
        size = np.array([w, h], float)
        extension = None
        if self.ink_core:
            extension = self._ink_extension(hsv, center, length, size)
            if extension is None:
                return None
        if recovering:
            if (abs(hue_delta) > 6 or large < 1.9*small
                    or not .50 < max(size)/max(previous[2]) < (2.95 if aligned else 1.85)):
                return None
            self.cap_candidate = now, center, size
            if (pending is None or not 0 < now-pending[0] <= .16
                    or np.linalg.norm(center-pending[1]) > .42*length
                    or not .56 < max(size)/max(pending[2]) < 1.8):
                return None
            self.cap_candidate = None
        elif previous is not None and now-previous[0] <= .24:
            if not .41 < max(size)/max(previous[2]) < 2.55:
                return None
            size = np.maximum(size, .6*previous[2]+.4*size)
        if previous is None or now-previous[0] > .2:
            self.cap_motion.fill(0)
        elif np.linalg.norm(center-previous[1]) > .035*length:
            self.cap_motion = center-previous[1]
        else:
            self.cap_motion *= .85
        self.cap_level = level
        self.cap_track = now, center, size
        self.cap_count += 1
        if (self.cap_count >= 3 or recovering) and self.switch_at is None:
            self.cap_memory = self.cap_track
        if extension is not None:
            return extension
        radius = size/2 + max(3, round(length*.025))
        return tuple(map(int, (*np.maximum(0, np.floor(center-radius)),
                               *np.minimum(hsv.shape[1::-1], np.ceil(center+radius)))))

    def _cap_tail(self, frame, hsv, now):
        """Nắp rõ, thân liên tục và vệt màu đuôi còn lộ cạnh tay."""
        prev, self.cap_pending = self.cap_pending, None
        if self.anchor is None or not self.spans:
            return None
        length = float(np.median(self.spans))
        caps = self._exclude_background(self._regions(hsv, 0, True))
        if len(caps) != 1:
            return None
        x, y, area, w, h = caps[0]
        if max(w, h) < .18*length or max(w, h) < 1.65*min(w, h):
            return None
        # Sau gián đoạn, tránh ghép hai điểm ở rìa dải màu của bút khác.
        if self.cap_color is not None and self.strong_at is not None and now-self.strong_at > .4:
            patch = hsv[int(y-h/2):int(y+h/2), int(x-w/2):int(x+w/2)]
            hues = patch[..., 0][patch[..., 1] >= self.sat].astype(int)
            if not len(hues) or np.median(abs((hues-self.hue+90) % 180-90)) > 10:
                return None
        tip = np.array([x, y])
        margin = round(length*1.35)
        left, top = max(0, int(x)-margin), max(0, int(y)-margin)
        roi = hsv[top:int(y)+margin, left:int(x)+margin]
        diff = abs((roi[:, :, 0].astype(int)-self.hue+90) % 180-90)
        mask = ((diff <= 16) & (roi[:, :, 1] >= max(48, self.sat*.52))
                & (roi[:, :, 2] >= 45)).astype(np.uint8)
        stats = cv2.connectedComponentsWithStats(mask)[2][1:]
        options = []
        for u, v, a, b, count in stats.tolist():
            if min(a, b) < 5 or not .004*length**2 < count < .085*length**2:
                continue
            tail = np.array([left+u+a/2, top+v+b/2])
            axis = tail-tip
            span = np.linalg.norm(axis)
            if not .70*length < span < 1.25*length:
                continue
            if abs(axis[0] if h > w else axis[1]) > .36*span:
                continue
            points = np.array([tip, tail])
            if self._ridge(frame, points) and (self._body(frame, points, pale_only=True)
                                                or self._shaft_tint(hsv, points)):
                options.append(points)
        # Một ngón tay có thể tách cùng đuôi thành hai mảng thẳng hàng.
        if len(options) == 2 and (options[0][1]-tip) @ (options[1][1]-tip) > 0:
            a, b = options[0][1], options[1][1]
            axis = (a+b)/2-tip
            unit = axis/np.linalg.norm(axis)
            along = (a-b) @ unit
            if (.08*length < abs(along) < .23*length
                    and np.linalg.norm(a-b-along*unit) < .04*length):
                options = [np.array([tip, (a+b)/2])]
        if not options and self.strong_at is not None and 0 <= now-self.strong_at < .4:
            # Đuôi khuất hẳn: nắp phải còn gần đầu vừa xác minh, dọc
            # thân phải còn cả màu ruột lẫn tương phản với nền.
            nearest = np.linalg.norm(self.anchor-tip, axis=1).argmin()
            axis = self.anchor[1-nearest]-self.anchor[nearest]
            points = np.array([tip, tip+axis])
            if (np.linalg.norm(self.anchor[nearest]-tip) < .22*length
                    and self._shaft_tint(hsv, points) and self._ridge(frame, points)):
                options.append(points)
        if len(options) != 1:
            return None
        points = options[0]
        if self.ink_core and not self._shaft_tint(hsv, points):
            return None
        if self.cap_color is not None:
            # Không ghép nắp với mảng nền ở phía đối diện thân vừa thấy.
            near = np.linalg.norm(self.anchor-tip, axis=1).argmin()
            direction = self.anchor[1-near]-self.anchor[near]
            if (points[1]-tip) @ direction <= 0:
                return None
        # Sau mất dấu phải thấy cùng cặp trên hai ảnh khác nhau. Không
        # cấp quyền đặt lại SAM2 hay học tỉ lệ từ dấu hiệu tạm.
        self.cap_pending = (points, now)
        if prev is None or now-prev[1] > .16 or np.linalg.norm(points-prev[0], axis=1).max() > .36*length:
            return None
        self.cap_at = now
        return points

    def _display_points(self, points, now):
        """Chỉ lọc trục vẽ, không trộn tâm cũ vào ảnh mới hoặc học từ box."""
        center = points.mean(axis=0)
        axis = points[1]-points[0]
        if self.display_axis is not None and now-self.display_at < .18:
            old = self.display_axis
            if axis @ old < 0:
                axis = -axis
            span, prev = np.linalg.norm(axis), np.linalg.norm(old)
            cosine = (axis @ old) / (span*prev)
            if cosine > .955 and .66 < span/prev < 1.5:
                dt = max(.001, now-self.display_at)
                gain = 1-np.exp(-dt/.16)
                # Rút ngắn thời gian đáp ứng khi đổi góc hoặc đổi cỡ thật.
                direction = old/prev + (axis/span-old/prev)*max(gain, min(1., (1-cosine)*45))
                size = prev+(span-prev)*max(gain, min(.8, abs(span/prev-1)*2.3))
                axis = direction * (size/np.linalg.norm(direction))
            # Khi xoay, thay đổi góc ngay nhưng không đổi chiều dài
            # đột ngột vì tâm mảng màu chuyển từ nắp sang ruột.
            if abs(axis[0]) > .55*np.linalg.norm(axis) and .60 < span/prev < 1.6 and cosine > .9:
                new_span = np.linalg.norm(axis)
                axis *= np.clip(new_span, prev*.955, prev*1.045)/new_span
        self.display_axis, self.display_at = axis, now
        return np.array([center-axis/2, center+axis/2])

    def _exclude_background(self, regions):
        # Chỉ bỏ đốm ngắn, tương đối tròn ở đúng vùng ngoài ô chọn ban đầu.
        # Không thêm vị trí mới khi bút di chuyển hoặc biến mất.
        def compact(r):
            return max(r[3:]) < .18*self.length and max(r[3:]) < 2.0*min(r[3:])

        if self.clutter is None:
            self.clutter = [r[:2] for r in regions if compact(r)
                            and np.linalg.norm(self.origin-r[:2]) > .68*self.length]
        return [r for r in regions if not compact(r) or not any(
            np.hypot(r[0]-x, r[1]-y) < .10*self.length for x, y in self.clutter)]

    def _sample_band(self, hsv):
        """Chỉ học dải màu khi ô chọn có ba mảng tách rời dọc thân."""
        regions = sorted(self._regions(hsv, 0, True), key=lambda r: r[1])
        if len(regions) != 3:
            return None
        top, mid, bottom = regions
        span = bottom[1] - top[1]
        if span < .65*self.length or max(abs(r[0]-mid[0]) for r in regions) > .09*span:
            return None
        ratio = min(mid[1]-top[1], bottom[1]-mid[1]) / span
        # Mép ô chọn có thể cắt ngắn một đầu. So với cả hai đầu và
        # vẫn yêu cầu dải giữa nhỏ hơn từng đầu nếu không bị cắt.
        cropped = top[1]-top[4]/2 <= 1 or bottom[1]+bottom[4]/2 >= self.length-1
        limit = .85*min(top[2], bottom[2])
        if cropped:
            limit = max(limit, min(1.18*min(top[2], bottom[2]), .40*(top[2]+bottom[2])))
        if .15 <= ratio <= .36 and mid[2] < limit:
            return ratio
        return None

    def _band_pairs(self, frame, regions):
        """Tìm bộ ba thẳng hàng ở cả hai hướng, loại cặp ghép chéo hai bút."""
        pairs = []
        aligned = []
        for i, a in enumerate(regions):
            for b in regions[i+1:]:
                dx, dy = b[0]-a[0], b[1]-a[1]
                span2 = dx*dx + dy*dy
                if not (.44*self.length)**2 < span2 < (1.5*self.length)**2:
                    continue
                if min(a[2], b[2]) < .22*max(a[2], b[2]):
                    continue
                # Cả hai đầu đủ rộng, thẳng theo trục và có thân nối.
                # Không ghép hai nắp dựng dọc thành một bút nằm ngang.
                horizontal = abs(dx) > 2*abs(dy)
                vertical = abs(dy) > 2*abs(dx)
                if (min(a[2], b[2]) > .016*span2 and max(a[2], b[2]) < .082*span2
                        and (horizontal and min(a[3]/a[4], b[3]/b[4]) > 1.12
                             or vertical and min(a[4]/a[3], b[4]/b[3]) > 1.12)):
                    points = np.array([a[:2], b[:2]], dtype=float)
                    if self._body(frame, points):
                        aligned.append(points)
                for m in regions:
                    if m is a or m is b or m[2] > 1.35*min(a[2], b[2]):
                        continue
                    x, y = m[0]-a[0], m[1]-a[1]
                    t = (x*dx + y*dy)/span2
                    if abs(min(t, 1-t)-self.band_ratio) > .095 or abs(x*dy-y*dx) > .065*span2:
                        continue
                    points = np.array([a[:2], b[:2]], dtype=float)
                    if self._body(frame, points):
                        pairs.append(points)
                    break
        return pairs or aligned

    def _band_fragment(self, frame, regions, now):
        """Xác nhận phần nắp kèm dải cùng trục khi đuôi bị che hoặc ra ngoài."""
        if len(regions) != 2:
            self.fragment = None
            return None
        prev, self.fragment = self.fragment, None
        cap, mark = sorted(regions, key=lambda r: -r[2])
        points = np.array([cap[:2], mark[:2]], dtype=float)
        dx, dy = points[1]-points[0]
        gap = np.hypot(dx, dy)
        if not (.16*self.length <= gap <= .46*self.length
                and .16*cap[2] < mark[2] < .69*cap[2]
                and .53*gap < max(cap[3:]) < 1.55*gap
                and .35*gap < min(cap[3:]) < 1.04*gap):
            return None
        if (abs(dx) > 2*abs(dy) and cap[3] < 1.12*cap[4]
                or abs(dy) > 2*abs(dx) and cap[4] < 1.12*cap[3]):
            return None
        # Khi tìm lại từ xa, kiểm tra phần thân giữa hai mảng màu.
        # Lấy mẫu trong khe để không dùng chính màu nắp làm bằng chứng.
        if self.band_at is None or now-self.band_at > .32:
            axis = (points[1]-points[0])/gap
            half = np.abs(axis) @ np.asarray([cap[3:], mark[3:]]).T / 2
            left, right = half[0], gap-half[1]
            if right-left < 3:
                return None
            centers = points[0] + np.linspace(left+1, right-1, 5)[:, None]*axis
            offset = np.array([-axis[1], axis[0]]) * .78*min(cap[3:])
            grid = np.rint(centers[:, None] + np.array([-offset, [0., 0.], offset])).astype(int)
            h, w = frame.shape[:2]
            samples = frame[grid[:, :, 1].clip(0, h-1), grid[:, :, 0].clip(0, w-1)].astype(float)
            contrast = np.abs(samples[:, 1:2]-samples[:, [0, 2]]).mean(axis=2)
            if np.count_nonzero(contrast.min(axis=1) >= 7) < 3:
                return None
        self.fragment = now, points
        if prev is None or not 0 < now-prev[0] <= .16:
            return None
        if np.linalg.norm(points-prev[1], axis=1).max() > 1.25*gap:
            return None
        size = np.array([cap[3:], mark[3:]], dtype=float)
        low = np.floor(points-size/2).min(axis=0)
        high = np.ceil(points+size/2).max(axis=0)
        return tuple(map(int, (*low, *high)))

    def _aligned_pair(self, frame, hsv):
        """Hai mảng màu phải dài dọc trục bút, kể cả khi xoay hoặc ở xa."""
        if self.band_ratio is not None or self.cap_color is None or not 12 <= self.hue < 168:
            return None
        level = int(max(64, .68*self.sat))
        mask = cv2.inRange(hsv, (int(self.hue)-12, level, 65), (int(self.hue)+12, 255, 255))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        parts = []
        for contour in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            area = cv2.contourArea(contour)
            if area < max(32, .0009*self.length**2):
                continue
            center, (w, h), angle = cv2.minAreaRect(contour)
            long, short = max(w, h), min(w, h)
            if short < 3 or long < 1.45*short or area < .30*w*h:
                continue
            left, top, width, height = cv2.boundingRect(contour)
            saturation = hsv[top:top+height, left:left+width, 1]
            if np.count_nonzero(saturation >= self.sat) < .09*area:
                continue
            theta = np.deg2rad(angle + (90 if h > w else 0))
            parts.append((np.array(center), long, short, np.array([np.cos(theta), np.sin(theta)])))
        if len(parts) > 10:
            return None
        pairs = []
        for i, (p, a, u, axis) in enumerate(parts):
            for j, (q, b, v, other) in enumerate(parts[i+1:], i+1):
                span = np.linalg.norm(p-q)
                if not (.20*self.length < span < 1.32*self.length and
                        .16*span < min(a, b) and max(a, b) < 1.10*span and
                        .045*span < min(u, v) and max(u, v) < .21*span and
                        max(u, v) < 2.45*min(u, v) and a+b < 1.8*span):
                    continue
                direction = (q-p)/span
                if min(abs(axis @ direction), abs(other @ direction)) < .88:
                    continue
                # Hai đầu phải cùng thuộc một thân, không nối hai đốm rời.
                if not self._body(frame, np.array([p, q])):
                    continue
                start = p - direction*a*.5
                end = q + direction*b*.5
                mid = (start+end)/2
                half = (end-start)*.37
                pairs.append((i, j, np.array([mid-half, mid+half])))
        if len(pairs) == 2:
            # Một dải màu ở giữa thân có thể tạo cặp ngắn với cùng một đầu.
            i, j, outer = max(pairs, key=lambda item: np.linalg.norm(item[2][1]-item[2][0]))
            indices = set(pairs[0][:2]) | set(pairs[1][:2])
            if len(indices) == 3:
                k, = indices - {i, j}
                start, end = parts[i][0], parts[j][0]
                axis = end-start
                offset = parts[k][0]-start
                fraction = (offset @ axis) / (axis @ axis)
                if (.17 < fraction < .83 and
                        np.linalg.norm(offset-fraction*axis) < .055*np.linalg.norm(axis)):
                    return [outer]
        return [item[2] for item in pairs]

    def supported_box(self, frame, proposal, now):
        """Đo lại thân trên ảnh hiện tại. SAM2 chỉ khoanh vùng và gợi ý độ dài."""
        if (proposal is None or self.cap_color is None or self.band_ratio is not None
                or not 12 <= self.hue < 168 or self.reason == 'ends_confirm'):
            return None
        x, y, r, b = proposal
        length = max(r-x, b-y)
        if not .56*self.length < length < 1.55*self.length or min(r-x, b-y) > .36*length:
            return None
        center = np.array([x+r, y+b])*.5
        initial = self.strong_at is None
        if initial:
            if self.seen_at is not None or np.linalg.norm(center-self.origin) > .12*length:
                return None
        elif not 0 <= now-self.strong_at <= .85:
            return None
        vertical = b-y > r-x
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        ink = cv2.inRange(hsv, (self.hue-10, int(self.sat*.72), 55), (self.hue+10, 255, 255))
        ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, self.kernels[0])
        caps = []
        for u, v, w, h, area in cv2.connectedComponentsWithStats(ink)[2][1:].tolist():
            size, width = (h, w) if vertical else (w, h)
            if not (.15*length < size < .64*length and .035*length < width < .23*length
                    and size > 1.28*width and area > .38*w*h):
                continue
            patch = hsv[v:v+h, u:u+w]
            core = (np.abs(patch[..., 0].astype(int)-self.hue) <= 9) & (patch[..., 1] >= self.sat)
            if core.sum() < .006*length**2:
                continue
            caps.append(np.array([u+w/2, v+h/2]))
        if not caps or len(caps) > 4:
            return None
        # Không nối hai bút song song. Không dùng vị trí cũ để vẽ khi đảo hướng.
        p = max(caps, key=lambda pt: abs(pt[int(vertical)]-center[int(vertical)]))
        if np.linalg.norm(p-center) > .78*length:
            return None
        sign = np.sign(center[int(vertical)]-p[int(vertical)])
        dimension = frame.shape[0 if vertical else 1]
        along_cap = p[int(vertical)]
        if not initial and abs(along_cap-center[int(vertical)]) < .12*length:
            if .54*length < dimension-along_cap < .82*length:
                sign = 1
            elif .54*length < along_cap < .82*length:
                sign = -1
        if not sign:
            return None
        angles = np.linspace(-.32, .32, 17)
        axes = sign*np.stack((np.sin(angles), np.cos(angles)), axis=1)
        if not vertical:
            axes = axes[:, ::-1]
        normals = axes[:, ::-1]*[-1, 1]
        # Tìm vệt màu mờ ở đầu xa và kiểm tra cạnh hai bên trên cùng một trục.
        along = np.linspace(.20, 1., 41)
        offsets = np.array([-.085, -.023, 0, .023, .085])
        samples = p+length*(along[None, :, None, None]*axes[:, None, None]
                            + offsets[None, None, :, None]*normals[:, None, None])
        ix, iy = np.rint(samples).astype(int).transpose(3, 0, 1, 2)
        valid = (ix >= 0) & (iy >= 0) & (ix < frame.shape[1]) & (iy < frame.shape[0])
        pixels = hsv[iy.clip(0, frame.shape[0]-1), ix.clip(0, frame.shape[1]-1)].astype(int)
        hue, sat, val = pixels.transpose(3, 0, 1, 2)
        colored = (abs(hue-self.hue) <= 11) & (sat >= .42*self.sat) & (val >= 55) & valid
        middle = colored[:, :, 1:4].sum(axis=2) >= 2
        ends = middle & ((along >= .57) & (along <= .90))
        far = np.max(ends*along, axis=1)
        contrast = abs(val[:, :, 1:4].mean(axis=2, keepdims=True)-val[:, :, [0, 4]])
        edge = (contrast.min(axis=2) >= 10) & valid.all(axis=2)
        shaft = edge & (along < .57)
        scores = shaft.sum(axis=1)+ends.sum(axis=1)+middle[:, :18].sum(axis=1)
        # Đầu sát mép bị cắt ngắn. Chỉ nới kiểm tra cạnh khi vẫn thấy màu ở mép.
        tip = along_cap+length*far*axes[:, int(vertical)]
        clipped = (np.minimum(tip, dimension-tip) < .055*length) & (far > .56) & (not initial)
        scores[(ends.sum(axis=1) < 2) | (shaft.sum(axis=1) < np.where(clipped, 5, 9))] = 0
        best = int(scores.argmax())
        if not scores[best] or np.max(abs((np.array(caps)-p) @ normals[best])) > .085*length:
            return None
        axis = axes[best]
        q = p+length*far[best]*axis
        points = np.array([p, q])
        if initial:
            # Đề xuất trùng tâm ô kéo chưa đủ nếu lõi màu thuộc bút bên cạnh.
            if (abs((self.origin-p) @ normals[best]) > .07*length
                    or np.linalg.norm(points.mean(axis=0)-self.origin) > .17*length):
                return None
        elif abs((center-p) @ normals[best]) > (.72 if self.reason == 'ends_cap' else .48)*length:
            return None
        # Đuôi lóa còn vệt màu đậm hoặc tối. Quầng đèn chỉ có màu nhạt, sáng.
        tx, ty = np.rint(q).astype(int)
        radius = max(4, round(.10*length))
        patch = hsv[max(0, ty-radius):ty+radius, max(0, tx-radius):tx+radius]
        tint = (abs(patch[..., 0].astype(int)-self.hue) <= 10) & (patch[..., 1] >= .55*self.sat)
        if np.count_nonzero(tint & ((patch[..., 1] >= .70*self.sat) | (patch[..., 2] < 185))) < .002*length**2:
            return None
        # Khi ô lớn hơn mẫu ban đầu, không kéo dài thân đến quầng sáng
        # chỉ có màu xanh rất nhạt. Đầu xa phải còn một lõi màu rõ.
        if length > self.length and np.count_nonzero(tint & (patch[..., 1] >= self.sat)) < .001*length**2:
            return None
        if not self._body(frame, points, pale_only=True) and not self._shaft_tint(hsv, points):
            return None
        start = p-.13*length*axis
        end = q+.04*length*axis
        pad = .052*length
        lo = np.maximum(0, np.minimum(start, end)-pad)
        hi = np.minimum(np.array(frame.shape[1::-1])-1, np.maximum(start, end)+pad)
        return tuple(map(int, (*lo, *hi)))

    def glare_box(self, frame, model_box, now):
        """Xác minh hai đầu ngay trên ảnh mới, không cập nhật mẫu từ vùng lóa."""
        if (self.anchor is None or self.reason == 'ends_confirm'
                or model_box is None or self.cap_color is None or self.band_ratio is not None
                or self.strong_at is None or not 0 <= now-self.strong_at <= 2.
                or not 12 <= self.hue < 168):
            return None
        x, y, r, b = map(int, model_box)
        length, width = max(r-x, b-y), min(r-x, b-y)
        if not (.72*self.length < length < 1.65*self.length and .045*length < width < .24*length):
            return None
        roi = frame[y:b, x:r]
        horizontal = r-x > b-y
        if horizontal:
            roi = roi.transpose(1, 0, 2)
        if roi.shape[:2] != (length, width):
            return None
        hsv = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
        # Chỉ giảm ngưỡng ở đầu bị rửa màu. Đầu kia vẫn cần lõi màu đậm.
        tips = []
        strong = False
        for start in (0, length-length//4):
            patch = hsv[start:start+length//4]
            level = int(self.sat * (.55 if patch[..., 2].max() >= 220 else .72))
            ink = cv2.inRange(patch, (int(self.hue)-10, level, 55), (int(self.hue)+10, 255, 255))
            ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, self.kernels[0])
            parts = cv2.connectedComponentsWithStats(ink)
            ids = np.flatnonzero(parts[2][1:, 4] > .006*length*width)+1
            if not len(ids) or np.ptp(parts[3][ids, 0]) > .30*width:
                return None
            idx = ids[np.argmax(parts[2][ids, 4])]
            u, v = parts[3][idx]
            strong |= np.count_nonzero((parts[1] == idx) & (patch[..., 1] >= self.sat)) > .025*length*width
            tips.append((u, v+start))
        if not strong:
            return None
        points = np.array(tips)
        if points[1, 1]-points[0, 1] < .6*length:
            return None
        tinted = self._shaft_tint(hsv, points)
        if horizontal:
            points = points[:, ::-1]
        points += [x, y]
        if not self._body(frame, points, pale_only=True) and not (tinted and self._ridge(frame, points)):
            return None
        # Phân biệt các vệt thẳng hàng trên một thân với đầu bút thứ hai.
        # Một lõi màu cùng mẫu lệch hẳn trục là lý do để chờ ảnh rõ hơn.
        full = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        axis = points[1]-points[0]
        normal = np.array([-axis[1], axis[0]]) / np.linalg.norm(axis)
        for u, v, *_ in self._regions(full, 0, True):
            if abs((np.array([u, v])-points[0]) @ normal) > .075*length:
                return None
        return x, y, r, b

    def _measure(self, frame, hsv, now, model_box):
        dt = now - self.seen_at if self.seen_at is not None else 0.
        recent = self.last is not None and 0 <= dt <= self.pair_interval
        searching = not recent or self.hits < 3
        length = self.length * (1. if searching else self.scale)
        predicted = self.last + self.velocity * min(dt, 0.085) if recent else None
        choices = []
        choices_from_faint = False
        moving = recent and self.hits >= 3 and np.linalg.norm(self.velocity) > .32*length
        singles = []
        if self.band_ratio is not None:
            regions = self._regions(hsv, 0, True, zoom=True)
            if len(regions) < 3:
                normal = self._regions(hsv, 0, True)
                if len(normal) > len(regions):
                    regions = normal
            if len(regions) > 10:
                return None, 'ends_ambiguous'
            choices = self._band_pairs(frame, regions)
            self.fragment_box = self._band_fragment(frame, regions, now)
            following = self.cap_track is not None and 0 <= now-self.cap_track[0] <= .14
            if not choices and self.fragment_box is not None and not following:
                return None, 'ends_band_fragment'
            if not choices and len(regions) >= 3:
                return None, 'ends_ambiguous'
            if len(choices) > 1:
                return None, 'ends_ambiguous'
            if choices:
                if recent and np.linalg.norm(choices[0][::-1]-predicted) < np.linalg.norm(choices[0]-predicted):
                    choices[0] = choices[0][::-1]
            elif self.band_at is None or now-self.band_at > .32:
                # Sau khi mất cặp, chỉ cho phép nối mốc nắp đã xác minh gần đây.
                if self.band_at is not None and following:
                    return None, 'ends_follow_cap'
                return None, 'ends_unverified'
        matched_band = bool(choices)
        pairs = self._aligned_pair(frame, hsv)
        if pairs and len(pairs) > 1:
            return None, 'ends_ambiguous'
        aligned = pairs[0] if pairs else None
        if aligned is not None:
            if recent and np.linalg.norm(aligned[::-1]-predicted) < np.linalg.norm(aligned-predicted):
                aligned = aligned[::-1]
            choices.append(aligned)
        for index in range(3):
            if matched_band or aligned is not None:
                break
            # Chỉ thử dải màu nhạt khi còn mốc gần. Không dùng nó để
            # khởi tạo, nối một đầu hoặc tìm lại vật sau khi mất dấu lâu.
            if index == 2 and (choices or not recent or self.strong_at is None or now-self.strong_at > (.58 if moving else .2)):
                break
            regions = self._regions(hsv, index, searching)
            if self.clutter is None:
                self._exclude_background(regions + self._regions(hsv, 1, True) + self._regions(hsv, 2, True))
            regions = self._outer_regions(self._exclude_background(regions), length)
            if len(regions) > 10:
                return None, 'ends_ambiguous'
            if index < 2 and len(regions) == 1:
                singles.append(regions[0])
            for i, (x, y, a, w, h) in enumerate(regions):
                for u, v, b, r, s in regions[i+1:]:
                    span = np.hypot(x-u, y-v)
                    # Không nối một mảng dọc với nền nằm ngang bên cạnh.
                    if (self.cap_color is not None and self.band_ratio is None
                            and ((abs(x-u) > .68*span and (h > 1.85*w or s > 1.85*r))
                                 or (abs(y-v) > .68*span and (w > 1.85*h or r > 1.85*s)))):
                        continue
                    # Đuôi mảnh phải cùng trục với nắp và có thân nối.
                    thin = (len(regions) == 2 and not choices and index < 2
                            and max(a, b) >= 4*min(a, b)
                            and ((abs(x-u) < .18*span and h > 1.7*w and s > 1.7*r)
                                 or (abs(y-v) < .18*span and w > 1.7*h and r > 1.7*s))
                            and .5*length < span < 1.22*length
                            # Các lát kiểm thân 35–65% phải nằm ngoài cả hai mảng.
                            and max(w, h, r, s) < .64*span)
                    if not (.35*self.length < span < 1.38*self.length
                            and .34*length < span < 1.42*length and max(a, b) < (9 if thin else 4) * min(a, b)):
                        continue
                    if abs(x-u) > 2 * abs(y-v) and h > 1.6*w and s > 1.6*r:
                        continue
                    if abs(y-v) > 2 * abs(x-u) and w > 1.6*h and r > 1.6*s:
                        continue
                    points = np.array([[x, y], [u, v]])
                    if thin and not self._body(frame, points):
                        continue
                    if index == 2 and (np.linalg.norm((points-predicted).mean(axis=0)) > length*.48
                                       or not self._body(frame, points)):
                        continue
                    if recent and np.linalg.norm(points[::-1]-predicted) < np.linalg.norm(points-predicted):
                        points = points[::-1]
                    if index == 2 and moving:
                        axis = points[1]-points[0]
                        if np.linalg.norm(axis-(self.last[1]-self.last[0])) > .19*length:
                            continue
                    if choices and np.linalg.norm((points-choices[0]).mean(axis=0)) > 0.115 * length:
                        return None, 'ends_ambiguous'
                    choices.append(points)
                    choices_from_faint = index == 2
        if choices:
            points = choices[0]
            if self.ink_core and self._white_shaft(hsv, points):
                return None, 'ends_white'
            center = points.mean(axis=0)
            span = np.linalg.norm(points[1]-points[0])
            body = self._body(frame, points)
            # Thân trong có thể trùng nền ở giữa. Kiểm tra thêm hai đoạn
            # dọc thân chỉ khi hai đầu rõ và trục liên tục với cặp trước.
            if (not body and recent and self.hits >= 2 and not choices_from_faint
                    and np.linalg.norm(points-predicted, axis=1).max() < .22*span):
                shift = .18 * (points[1]-points[0])
                body = (self._body(frame, points-shift, pale_only=True)
                        or self._body(frame, points+shift, pale_only=True))
            # Chỉ dùng ô đã qua kiểm tra danh tính và bù trễ của SAM2,
            # kèm hai đầu thật. Không lấy chiều dài từ mask có thể lẫn tay.
            if not body and recent and not choices_from_faint and model_box is not None:
                lo, hi = np.reshape(model_box, (2, 2))
                if (min(hi-lo) < .35*span and span <= max(hi-lo) <= 1.65*span
                        and np.linalg.norm(center-(lo+hi)/2) < .14*span
                        and np.linalg.norm(center-predicted.mean(axis=0)) < .22*span
                        and np.all(points >= lo-4) and np.all(points <= hi+4)):
                    return points, 'ends_model'
            if not body and (not recent or self.hits < 2 or self.body_at is None
                             or now-self.body_at > .14
                             or np.linalg.norm((points-predicted).mean(axis=0)) > length * .18):
                return None, 'ends_no_body'
            if not body:
                return points, 'ends_occluded'
            expected = predicted.mean(axis=0) if recent else self.origin
            changed = (recent and not .70 < span/np.linalg.norm(self.last[1]-self.last[0]) < 1.42)
            if changed and choices_from_faint:
                return None, 'ends_ambiguous'
            if not recent or changed or np.linalg.norm(center-expected) > length * 0.95:
                if (self.seen_at is not None or np.linalg.norm(center-self.origin) > length * 0.48):
                    prev = self.pending
                    # Một cặp mảnh vừa xác minh có thể làm ảnh thứ nhất khi
                    # hai đầu hiện rõ trở lại. Vẫn phải đo đủ thân ở ảnh mới.
                    if (prev is None and self.thin_pending is not None
                            and self.thin_at == self.thin_pending[0]
                            and 0 < now-self.thin_at <= .10 and self.switch_at is None):
                        prior = self.thin_pending[1]
                        error = min(np.linalg.norm(order-prior, axis=1).max()
                                    for order in (points, points[::-1]))
                        if error < .34*span and self._shaft_tint(hsv, points):
                            prev = prior.mean(axis=0), self.thin_at, np.linalg.norm(prior[1]-prior[0])
                    self.pending = (center, now, span)
                    if (prev is None or now-prev[1] > self.confirm_interval or np.linalg.norm(center-prev[0]) > length * 0.45
                            or abs(span-prev[2]) > .22*span):
                        return None, 'ends_confirm'
                    recent = False
            if recent and dt > 0.001:
                speed = (center-self.last.mean(axis=0)) / dt
                self.velocity = np.clip(0.55*speed + 0.45*self.velocity, -6*length, 6*length)
            else:
                self.velocity.fill(0)
            self.pending = None
            self.last = points
            self.body_at = now
            self.seen_at = now
            self.partial = 0
            if choices_from_faint:
                self.faint_pan = moving
                return points, 'ends_faint'
            if matched_band:
                self.band_at = now
            self.strong_at = now
            self.anchor = points
            self.tip_at = None
            if not recent:
                self.spans.clear()
                self.scale = 1.
            self.hits = self.hits + 1 if recent else 1
            self.spans.append(span)
            if self.hits >= 3 and len(self.spans) >= 3:
                target = np.clip(np.median(self.spans) / (.76*self.length), .68, 1.55)
                if self.hits == 3:
                    self.scale = float(target)
                else:
                    self.scale += float(np.clip(target-self.scale, -.08, .08))
            return points, 'ends_pair'
        self.pending = None
        pair = self._tip_pair(frame, hsv, now, singles)
        if pair is not None:
            return pair, 'ends_tip'
        # Khi chỉ lộ một đầu, giữ trục đã xác nhận rất ngắn, không học lại.
        if recent and dt <= 0.14 and self.hits >= 2 and self.partial < 3 and singles:
            tip = np.array(singles[0][:2])
            distances = np.linalg.norm(predicted-tip, axis=1)
            if min(distances) < 0.16 * length and max(distances) > 0.36 * length:
                self.partial += 1
                return predicted + tip - predicted[distances.argmin()], 'ends_partial'
        return None, 'ends_missing'

    def switch_box(self, frame, now, fresh):
        """Chỉ cảnh báo khi ảnh mới có đủ hai đầu và ruột xanh, không học lại mẫu."""
        if (not self.ink_core or self.switch_at is None or not 0 <= now-self.switch_at < .95
                or self.anchor is None or self.cached is None
                or self.reason not in ('ends_pair', 'ends_faint', 'ends_rapid', 'ends_pan', 'ends_thin')):
            return None
        if self.reason == 'ends_rapid':
            return self._box(frame, self.draw_points) if 0 <= now-self.rapid[0] < .10 else None
        if not fresh:
            return None
        pair = self._rapid_pair(frame, cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), now)
        if pair is None or np.linalg.norm(pair.mean(axis=0)-self.cached.mean(axis=0)) > .1*self.length:
            return None
        return self._box(frame, self.draw_points)

    def during_switch(self, frame, now, fresh):
        """Không vẽ khi nghi đổi vật. Theo tiếp bằng ảnh mới tối đa 1,2 giây."""
        if self.switch_at is None:
            self.switch_at = now
            self.cap_memory = self.cap_candidate = None
            self.switch_origin = self.cap_track[1] if self.cap_track is not None else None
        if self.anchor is None or now-self.switch_at > 1.2:
            self.update(frame, now, fresh, True)
            return
        if not fresh:
            return
        # Không dùng SAM2, không nhận lại từ xa hoặc học cỡ trong lúc nghi ngờ.
        before = self.anchor.copy()
        previous = before
        if self.rapid is not None and 0 <= now-self.rapid[0] < .16:
            previous = self.rapid[1]
        elif self.display_at is not None and 0 <= now-self.display_at < .16:
            previous = self.draw_points
        scale = self.scale
        spans = self.spans.copy()
        box = self.update(frame, now, True, False)
        self.scale, self.spans = scale, spans
        step = np.linalg.norm(self.anchor.mean(axis=0)-before.mean(axis=0))
        if box is not None and self.ink_core and self.cached is not None:
            step = max(step, np.linalg.norm((self.cached-previous).mean(axis=0)))
        if self.cap_track is not None:
            if self.switch_origin is None:
                self.switch_origin = self.cap_track[1]
            if np.linalg.norm(self.cap_track[1]-self.switch_origin) > .6*self.length:
                self.update(frame, now, True, True)
                return
        if (step > .4*self.length or self.reason in ('ends_confirm', 'ends_ambiguous')
                or (box is None and self.cap_track is None)):
            self.update(frame, now, True, True)

    def update(self, frame, now, fresh, blocked, model_box=None):
        rapid = None
        if blocked:
            self.rapid = None
            self.thin_pending = None
            self.fragment = self.fragment_box = None
            self.band_at = None
            self.cap_count = 0
            self.cap_candidate = self.cap_memory = None
            self.cap_track = self.cap_box = None
            self.cached = self.pending = self.last = None
            self.cap_pending = self.cap_at = None
            self.display_axis = self.display_at = self.pan = self.pan_at = None
            self.pan_speed.fill(0)
            self.body_at = None
            self.strong_at = None
            self.tip_at = None
            self.scale = 1.
            self.spans.clear()
            self.anchor = None
            self.hits = self.partial = 0
            self.velocity.fill(0)
            self.reason = 'blocked'
            self.seen_at = now
        elif fresh:
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            self.cached, self.reason = self._measure(frame, hsv, now, model_box)
            # Sau khi có nhiều ứng viên, phải xác nhận lại đúng cặp trước khi dò vệt mờ.
            if self.reason == 'ends_ambiguous':
                self.rapid_suspended = True
            elif self.reason == 'ends_pair':
                self.rapid_suspended = False
            confirming = self.reason == 'ends_confirm'
            if confirming or self.reason in ('ends_missing', 'ends_no_body', 'ends_partial', 'ends_tip'):
                recovered = self._pan_pair(frame, hsv, now)
                if recovered is not None:
                    self.cached, self.reason = recovered, 'ends_pan'
            if (self.ink_core and self.reason in ('ends_partial', 'ends_tip', 'ends_pan')
                    and self._white_shaft(hsv, self.cached)):
                self.cached, self.reason = None, 'ends_white'
            prev, self.thin_pending = self.thin_pending, None
            if (self.reason in ('ends_missing', 'ends_no_body', 'ends_partial', 'ends_tip')
                    or (self.reason == 'ends_confirm' and prev is not None)):
                pair = self._thin_pair(frame, hsv, now)
                if pair is not None:
                    # Sau gián đoạn hoặc nhảy xa, cần hai ảnh mới cùng chỉ một cặp.
                    span = np.linalg.norm(pair[1]-pair[0])
                    jump = np.linalg.norm((pair-self.anchor).mean(axis=0)) > .95*span
                    self.thin_pending = now, pair
                    continuous = (prev is not None and 0 < now-prev[0] <= .14
                                  and np.linalg.norm(pair-prev[1], axis=1).max() < .48*span)
                    if continuous or (self.hits and not jump and self.reason != 'ends_confirm'):
                        self.cached, self.reason = pair, 'ends_thin'
                        self.thin_at = now
            if self.reason in ('ends_missing', 'ends_no_body', 'ends_confirm'):
                rapid = self._rapid_pair(frame, hsv, now)
                if rapid is not None:
                    self.rapid = now, rapid
                if rapid is not None and self.switch_at is not None:
                    self.cached, self.reason = rapid, 'ends_rapid'
            else:
                self.rapid = None
            self.cap_box = None
            if self.reason in ('ends_missing', 'ends_no_body', 'ends_partial', 'ends_tip', 'ends_follow_cap'):
                self.cap_box = self._visible_cap(hsv, now)
            if self.reason == 'ends_band_fragment':
                self.cap_box = self.fragment_box
                self.cap_level = self.sat
            elif self.cap_box is not None:
                self.cap_pending = self.cached = self.pan = self.pan_at = None
                self.pending = self.display_axis = None
                self.reason = 'ends_cap'
            elif self.reason in ('ends_missing', 'ends_no_body', 'ends_partial'):
                tail = self._cap_tail(frame, hsv, now)
                if tail is not None:
                    self.cached, self.reason = tail, 'ends_cap_tail'
            else:
                self.cap_pending = None
            if self.reason in ('ends_pair', 'ends_faint', 'ends_pan', 'ends_model', 'ends_occluded'):
                if self.pan_at is not None and .001 < now-self.pan_at < .16:
                    velocity = (self.cached-self.pan).mean(axis=0)/(now-self.pan_at)
                    self.pan_speed = np.clip(.7*velocity+.3*self.pan_speed, -6*self.length, 6*self.length)
                else:
                    self.pan_speed.fill(0)
                self.pan, self.pan_at = self.cached, now
            elif self.reason in ('ends_ambiguous', 'ends_confirm'):
                self.pan = self.pan_at = None
            if self.reason not in ('ends_confirm', 'ends_thin'):
                self.pending = None
            if self.reason != 'ends_cap':
                if self.cap_memory is not None:
                    self.cap_track = None
                self.cap_count = 0
                if self.reason != 'ends_missing' or self.switch_at is not None:
                    self.cap_candidate = self.cap_memory = None
            self.cap_uncertain = self.reason == 'ends_missing'
            if self.reason == 'ends_cap_tail' and self.cap_color is not None:
                # Cặp yếu có thân thật chỉ cho phép tìm cục bộ quanh nắp.
                self.cap_track = now, self.cached[0], np.array([1., .36*self.length])
            elif self.reason != 'ends_cap' and (self.reason != 'ends_missing'
                    or self.cap_track is None or now-self.cap_track[0] > .18):
                self.cap_track = None
            if self.cached is None:
                self.pan = self.pan_at = None
                self.hits = 0
        if self.reason == 'ends_band_fragment':
            return self.fragment_box if now-self.fragment[0] <= .12 else None
        if self.reason == 'ends_cap':
            return self.cap_box if now-self.cap_track[0] <= .12 else None
        limit = 0.14 if self.reason in ('ends_partial', 'ends_occluded', 'ends_tip') else 0.25
        if (self.cached is not None and self.reason not in ('ends_tip', 'ends_pan', 'ends_cap_tail', 'ends_thin', 'ends_rapid')
                and self.strong_at is not None
                and self.strong_at < self.seen_at and now-self.strong_at > (.58 if self.reason == "ends_faint" and self.faint_pan else .2)):
            self.cached = None
            self.hits = 0
            self.reason = 'ends_expired'
        if self.reason == 'ends_faint' and self.faint_pan:
            limit = .12
        observed = self.tip_at if self.reason == 'ends_tip' else self.seen_at
        if self.reason == 'ends_cap_tail':
            observed, limit = self.cap_at, .1
        if self.reason == 'ends_thin':
            if not 0 <= now-self.strong_at <= .85:
                return None
            observed, limit = self.thin_at, .10
        if self.reason == 'ends_rapid' and self.rapid is not None:
            observed, limit = self.rapid[0], .10
        if self.reason == 'ends_pan':
            observed, limit = self.pan_at, .1
            if now-self.strong_at > (.85 if self.pan_body else .14):
                return None
        if self.reason == 'ends_tip' and now-self.strong_at > (.85 if self.tip_body else .14):
            return None
        # Vẽ bổ sung sau khi bộ bám chính đã xử lý mất dấu. Không thay
        # mốc xác nhận, cặp chờ hoặc hướng vẽ cho lần nhận lại kế tiếp.
        if (self.rapid is not None and self.cached is None and self.switch_at is None
                and self.reason in ('ends_missing', 'ends_no_body', 'ends_confirm', 'ends_rapid')
                and (rapid is not None or (not fresh and self.reason == 'ends_rapid'))
                and 0 <= now-self.rapid[0] < .10):
            self.reason = 'ends_rapid'
            return self._box(frame, self.rapid[1])
        if self.cached is None or now - observed > limit:
            return None
        if fresh:
            self.draw_points = self._display_points(self.cached, now)
        return self._box(frame, self.draw_points)

    @staticmethod
    def _box(frame, points):
        p, q = points
        span = np.linalg.norm(q-p)
        pad = max(5, round(span * 0.067))
        edge = (q-p) * 0.13
        h, w = frame.shape[:2]
        lo = np.maximum(0, np.floor(np.minimum(p-edge, q+edge)-pad)).astype(int)
        hi = np.minimum([w-1, h-1], np.ceil(np.maximum(p-edge, q+edge)+pad)).astype(int)
        if np.any(hi <= lo):
            return None
        return tuple(map(int, (*lo, *hi)))
