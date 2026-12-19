"""Xác minh bút thân sáng bằng nắp đậm và các lát cắt vuông góc thân."""
import cv2
import numpy as np


class CappedPen:
    @classmethod
    def create(cls, patch, selection=None):
        upright = patch if patch.shape[0] > patch.shape[1] else patch.transpose(1, 0, 2)
        h, w = upright.shape[:2]
        if h < 75 or w < 9 or h < 4*w:
            return None
        hsv = cv2.cvtColor(upright[:, w//4:3*w//4], cv2.COLOR_BGR2HSV)
        for strip in (hsv, hsv[::-1]):
            tip = strip[:h//3]
            color = (tip[..., 0] >= 97) & (tip[..., 0] <= 130) & (tip[..., 1] > 95)
            body = strip[h//2:9*h//10]
            white = (body[..., 1] < 48) & (body[..., 2] > 120)
            if color.mean() > .50 and min(part.mean() for part in np.array_split(white, 2)) > .55:
                obj = cls(h, np.median(tip[color], axis=0), np.median(body[white, 2]))
                if selection is not None:
                    obj.origin = np.array(selection).reshape(2, 2)
                return obj
        return None

    def __init__(self, length, color, brightness):
        self.origin = self.confirmed = None
        self.length = length
        self.hue = int(color[0])
        self.sat = int(max(72, color[1]*.48))
        self.brightness = max(105, brightness*.68)
        self.last = self.pending = self.hit = None

    def _shaft(self, hsv, center, axis, size, width):
        # Quét hai hướng vì nắp có thể ở bất cứ đầu nào của trục.
        normal = np.array([-axis[1], axis[0]])
        along = np.linspace(.56, 2.52, 24)
        across = np.array([-.78, -.22, 0., .22, .78])
        # Thử lệch nhẹ để chịu được nắp nhòe khi lia.
        rays = np.array([axis, axis+.12*normal, axis-.12*normal])
        rays = np.vstack((rays, -rays))
        grid = (center + rays[:, None, None]*along[None, :, None, None]*size
                + normal*across[None, None, :, None]*width)
        x, y = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
        h, w = hsv.shape[:2]
        valid = (x >= 0) & (x < w) & (y >= 0) & (y < h)
        samples = hsv[y.clip(0, h-1), x.clip(0, w-1)]
        white = valid & (samples[..., 1] <= 52) & (samples[..., 2] >= self.brightness)
        core = white[:, :, 1:4].sum(axis=2) >= 2
        values = samples[..., 2].astype(float)
        mid = values[:, :, 1:4].mean(axis=2)
        edges = ((mid[:, :, None]-values[:, :, [0, 4]] > 9) | ~white[:, :, [0, 4]]).all(axis=2)
        good = core & edges
        scores = good.sum(axis=1)
        side = int(scores.argmax())
        opposite = scores[3:] if side < 3 else scores[:3]
        if scores[side] < 4 or opposite.max() >= .7*scores[side] or not core[side, :6].any():
            return None
        rows = np.flatnonzero(good[side])
        # Không nối qua khoảng trống lớn sang dải sáng rời trên nền.
        gaps = np.flatnonzero(np.diff(rows) > 4)
        if gaps.size:
            rows = rows[:gaps[0]+1]
        if len(rows) < 4 or rows[0] > 5:
            return None
        end = along[rows[-1]]
        return rays[side], end

    def _locate(self, frame, now):
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        ink = cv2.inRange(hsv, (self.hue-15, self.sat, 50), (self.hue+15, 255, 255))
        ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        candidates = []
        for contour in cv2.findContours(ink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            if cv2.contourArea(contour) < .003*self.length**2:
                continue
            pt, (u, v), angle = cv2.minAreaRect(contour)
            size, width = max(u, v), min(u, v)
            if not .12*self.length < size < .72*self.length or not 1.45*width < size < 5*width:
                continue
            theta = np.deg2rad(angle + (90 if v > u else 0))
            center = np.array(pt)
            if self.confirmed is None and self.origin is not None:
                low, high = self.origin
                if np.any(center < low) or np.any(center > high):
                    continue
            axis = np.array([np.cos(theta), np.sin(theta)])
            near = (self.last is not None and 0 <= now-self.last[0] < .21
                    and np.linalg.norm(center-self.last[1]) < 1.35*max(size, self.last[2])
                    and .58 < size/self.last[2] < 1.65)
            # Nắp nhòe khi lia nhanh chỉ được nới ngưỡng ở gần mốc vừa thấy.
            if cv2.contourArea(contour) < (.46 if near else .52)*size*width:
                continue
            shaft = self._shaft(hsv, center, axis, size, width)
            if shaft is None:
                if not near or now-self.confirmed > .25:
                    continue
                if axis @ self.last[3] < 0:
                    axis = -axis
                end = .5
            else:
                axis, end = shaft
                if end < 1.18 and (not near or now-self.confirmed >= .25):
                    continue
            candidates.append((center, size, width, axis, end, near))
        return candidates[0] if len(candidates) == 1 else None

    def update(self, frame, now, fresh, blocked):
        if blocked:
            self.pending = self.last = self.hit = None
            return None
        if not fresh:
            return (self.hit if self.last and 0 <= now-self.last[0] < .12
                    and now-self.confirmed < .25 else None)
        p = self._locate(frame, now)
        self.hit = None
        if p is None:
            self.pending = self.last = None
            return None
        center, size, width, axis, end, near = p
        old, self.pending = self.pending, None
        if not near and not (old and 0 < now-old[0] < .18 and np.linalg.norm(center-old[1]) < size
                             and .65 < size/old[2] < 1.45):
            self.last = None
            self.pending = now, center, size
            return None
        if end >= 1.18:
            self.confirmed = now
        if near and axis @ self.last[3] > .90 and now-self.confirmed < .22:
            # Giảm co giãn theo trục, giữ tâm nắp đo được ở ảnh hiện tại.
            end = max(end, self.last[4]-.29)
            size = .7*size + .3*self.last[2]
        self.last = now, center, size, axis, end
        normal = np.array([-axis[1], axis[0]])
        corners = [center + a*axis*size + b*normal*width for a in (-.54, end+.04) for b in (-.54, .54)]
        shape = np.rint(np.array(corners)[[0, 1, 3, 2]]).astype(np.int32)
        mask = np.zeros(frame.shape[:2], np.uint8)
        cv2.fillConvexPoly(mask, shape, 1)
        x, y, w, h = cv2.boundingRect(mask)
        self.hit = (x, y, x+w, y+h), mask.view(bool)
        return self.hit
