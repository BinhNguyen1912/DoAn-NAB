"""Chức năng: đo tiếp bút hai tông khi sát biên, bị che hoặc đổi góc.
Input: ảnh BGR hiện tại và tư thế CappedPen đã xác nhận.
Output: ô hiển thị và mặt nạ phần nhìn thấy, hoặc giữ kết quả cũ của chính ảnh này.
Lưu ý: không sửa trạng thái SAM2 hoặc mốc nhận dạng của CappedPen.
"""
import cv2
import numpy as np

from src.pen_bridge import upright
from src.marker_return import _render
from src.pen_occlusion import exposed_shaft, skin_pixels


def _cap(hsv, pen):
    blue = cv2.inRange(hsv, (pen.hue-18, 76, 42), (pen.hue+17, 255, 255))
    blue = cv2.morphologyEx(blue, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    blobs = [c for c in cv2.findContours(blue, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
             if cv2.contourArea(c) >= 42]
    if len(blobs) != 1:
        return None
    pt, (u, v), angle = cv2.minAreaRect(blobs[0])
    size, width = max(u, v), min(u, v)
    if width < 9 or not 1.45*width <= size <= 4.25*width or cv2.contourArea(blobs[0]) < .57*size*width:
        return None
    center = np.array(pt)
    angle = np.deg2rad(angle+(90 if v > u else 0))
    axis = np.array([np.cos(angle), np.sin(angle)])
    normal = np.array([-axis[1], axis[0]])
    line = center + np.array([-.33, -.26, -.19, .19, .26, .33])[:, None]*axis*size
    grid = line[:, None] + np.linspace(-.22, .22, 5)[:, None]*normal*width
    x, y = np.rint(grid).astype(int).transpose(2, 0, 1)
    h, w = hsv.shape[:2]
    inside = (x >= 0) & (y >= 0) & (x < w) & (y < h)
    if inside.sum(1).min() < 3:
        return None
    samples = hsv[y.clip(0, h-1), x.clip(0, w-1)].astype(float)
    a, b = np.median(samples.reshape(2, -1, 3), axis=1)
    near_lens = width >= 32 and size < 3*width
    # Khi nhìn gần dọc trục, hai tông có thể chỉ khác độ bão hòa.
    flip = a[0] < b[0]
    if near_lens:
        flip = a[2]-b[2] > 15 or (abs(a[2]-b[2]) <= 15 and a[1] < b[1])
    if flip:
        a, b, axis = b, a, -axis
    if (min(a[1], b[1]) < 108 or np.min((samples[..., 1] > 76).sum(1)) < 3
            or abs(a[0]-pen.signature[0]) > 8 or abs(b[0]-pen.signature[1]) > 8
            or (not near_lens and (a[0]-b[0] < 2 or (b[2]-a[2] < 14 and a[0]-b[0] < 5)))
            or (near_lens and (a[0]+1 < b[0] or (b[2]-a[2] < 14 and a[1]-b[1] < 30)))):
        return None
    if any(pen._blue_tail(hsv, center, d, size, width, 45) for d in (axis, -axis)):
        return None
    return center, axis, size, width


def _body(hsv, center, axis, size, width, faces):
    normal = np.array([-axis[1], axis[0]])
    steps = np.arange(.55, 2.55, .07)
    rays = axis + np.linspace(-.18, .18, 7)[:, None]*normal
    rays /= np.linalg.norm(rays, axis=1)[:, None]
    lines = center + rays[:, None]*steps[:, None]*size
    grid = lines[:, :, None] + np.array([-.77, -.22, 0., .22, .77])[:, None]*normal*width
    x, y = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
    h, w = hsv.shape[:2]
    valid = (x.min(2) >= 0) & (x.max(2) < w) & (y.min(2) >= 0) & (y.max(2) < h)
    samples = hsv[y.clip(0, h-1), x.clip(0, w-1)]
    core = samples[:, :, 1:4]
    hand = skin_pixels(core)
    white = (core[..., 1] <= 42) & (core[..., 2] >= 72) & ~hand
    bright = samples[..., 2].astype(float)
    contrast = abs(bright[..., [0, 4]]-bright[..., [1, 3]])
    shaft = valid & (white.sum(2) >= 2) & (contrast.min(2) >= 5) & (contrast.max(2) >= 10)
    neck = valid & (white.sum(2) >= 2)
    score = shaft.sum(1)+shaft[:, :6].sum(1)-np.abs(np.arange(7)-3)*.4
    best = score.argmax()
    support = np.flatnonzero(shaft[best])
    covered = (valid[best] & (hand[best].sum(1) >= 2))[:18].sum() >= 5
    end = steps[support[-1]] if support.size else 0.
    visible_end = end
    if covered and not faces and width >= 32 and size < 2.94*width and support.size:
        # Khi chĩa vào ống kính, vệt sáng trên tay sau khoảng khuất
        # không chứng minh thân bút dài hơn. Chỉ vẽ đến cuối đoạn liền.
        gaps = np.flatnonzero(np.diff(support) > 4)
        if gaps.size and gaps[0] >= 3:
            visible_end = steps[support[gaps[0]]]
    if faces:
        # Chấm trên mẫu gốc, trước khi dựng mặt nạ và ô ước lượng.
        outside = shaft[best].copy()
        for fx, fy, fw, fh in faces:
            outside &= ((x[best].max(1) < fx) | (x[best].min(1) >= fx+fw)
                        | (y[best].max(1) < fy) | (y[best].min(1) >= fy+fh))
        if outside.sum() < 5:
            return None
    return rays[best], end, len(support), neck[best, :6].sum(), covered, visible_end


class PenContinuation:
    def __init__(self):
        self.clear()

    def clear(self):
        self.shape = self.pending = self.resumed = None
        self.last = self.hand = self.face = None
        self.cached = None

    def _under_hand(self, frame, hsv, now, pen):
        if self.hand is None:
            return None
        start, stamp, tail, axis, size, width = self.hand
        if not (0 < now-stamp < .31 and now-start < 2.1):
            self.hand = None
            return None
        found = exposed_shaft(frame, tail, axis, size, width, now-stamp)
        if found is None:
            return None
        tip, ray, top = found
        center = tip-2.35*size*ray
        if (ray @ axis < .93 or np.linalg.norm(tip-tail) > .8*size
                or pen._blue_at_tip(hsv, tip, width)
                or pen._blue_tail(hsv, center, ray, size, width, 45)):
            return None
        self.last = now, center, ray, size, width
        self.hand = start, now, tip, ray, size, width
        box = pen._outline(frame, center, ray, size, width, 2.35)
        mask = np.zeros(frame.shape[:2], np.uint8)
        cv2.line(mask, tuple(top.round().astype(int)), tuple(tip.round().astype(int)), 1, int(.62*width))
        x, y, w, h = cv2.boundingRect(mask)
        mask[y:y+h, x:x+w][skin_pixels(hsv[y:y+h, x:x+w])] = 0
        return box, mask.view(bool)

    def project(self, pen, frame, now, fresh, hit, faces=()):
        result = self._measure(pen, frame, now, fresh, hit, faces)
        if (result or faces or not fresh or pen.pose is None or pen.confirmed is None
                or not 0 <= now-pen.confirmed < 3.8 or pen.conflict is not None
                or pen.signature is None or getattr(pen, "blocked_anchor", None) == pen.confirmed
                or (pen.other_tip_at is not None and now-pen.other_tip_at < .32)):
            return result
        if not self.hand and now-pen.confirmed > .25:
            return None
        bridge = upright(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), pen, now, self.hand)
        if bridge:
            measured, hand = bridge
            if hand:
                self.hand = hand
                _, _, tip, axis, size, width = hand
                self.last = now, tip-2.35*size*axis, axis, size, width
            self.cached = now, measured
            return measured
        return None

    def _measure(self, pen, frame, now, fresh, hit, faces):
        if self.shape != frame.shape:
            self.clear()
            self.shape = frame.shape
        if (pen.pose is None or pen.confirmed is None or now < pen.confirmed
                or pen.conflict is not None or pen.signature is None
                or (pen.other_tip_at is not None and now-pen.other_tip_at < .32)):
            self.clear()
            return hit
        if not faces:
            self.face = None
        else:
            self.pending = self.resumed = self.cached = None
        if not fresh:
            if not faces and self.cached and 0 <= now-self.cached[0] < .09:
                return self.cached[1]
            return hit
        self.cached = None
        prev, self.face = self.face, None
        waiting, self.pending = self.pending, None
        resume = (not faces and getattr(pen, "blocked_anchor", None) == pen.confirmed
                  and self.resumed != pen.confirmed)
        if faces:
            self.hand = None
        ref, direction, point = pen.pose
        span = pen.anchor[2] if pen.anchor else ref/3
        h, w = frame.shape[:2]
        if self.last and 0 < now-self.last[0] <= (.36 if self.last[4] >= 32 else .18):
            _, point, direction, ref, span = self.last
        elif not faces and not 0 <= now-pen.confirmed < .65:
            self.hand = self.face = None
            return hit
        returning = bool(faces) and now-pen.confirmed >= .65
        if returning and now-pen.confirmed > 4.:
            return hit
        if (not faces and now-pen.confirmed > 3.1) or ref < 24:
            return hit
        if hit and not faces:
            x, y, r, b = hit[0]
            # Ô đã đủ dài và chạm biên thì không cần đo lại.
            if max(r-x, b-y) >= 1.95*ref and (min(*point, w-point[0], h-point[1]) > 1.78*ref
                                             or min(x, y, w-r, h-b) <= 2):
                self.last = self.hand = None
                return hit
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        candidate = _cap(hsv, pen)
        if self.hand and not hit and not faces and not resume and candidate is None:
            body = self._under_hand(frame, hsv, now, pen)
            if body:
                self.cached = now, body
                return body
        if candidate is None:
            return hit
        center, axis, size, width = candidate
        if not (.53*ref < size < 1.86*ref and .50*span < width < 1.95*span
                and np.linalg.norm(point-center) < 2.6*ref):
            return hit
        distance = np.min((np.where(axis > 0, [w-1, h-1]-center, center)
                           / np.maximum(abs(axis), 1e-6)))/size
        at_edge = .51 < distance < 1.68
        close = width >= 32 and size < 2.94*width
        if hit and not faces and not at_edge and max(r-x, b-y) > 1.95*size:
            return hit
        if hit and at_edge and abs(max(r-x, b-y)/size-(distance+.54)) < .22:
            return hit
        if not (at_edge or close or faces or axis @ direction > .88):
            return hit
        evidence = _body(hsv, *candidate, faces)
        if evidence is None:
            return hit
        ray, end, count, neck, covered, visible_end = evidence
        extent = min(visible_end+.07, 2.48)
        if faces:
            # Nắp phải nằm ngoài vùng mặt và thân phải có hai cạnh độc lập.
            # Khi nhận lại gần mặt, cần thêm đoạn thân dài, rõ.
            if returning and (count < 21 or end < 2.15 or neck < 4 or covered):
                return hit
            if (size < 35 or count < 12 or neck < 3 or end < 1.84 or
                    any(fx-width < center[0] < fx+fw+width and fy-width < center[1] < fy+fh+width
                        for fx, fy, fw, fh in faces)):
                self.face = None
                return hit
            self.face = now, center, axis, size
            if not (prev and 0 < now-prev[0] < .18 and np.linalg.norm(center-prev[1]) < size
                    and prev[2] @ axis > .8 and .7*size < prev[3] < 1.35*size):
                return hit
        elif at_edge:
            if neck < 2 or count < 2 or (axis @ direction < .65 and np.linalg.norm(center-point) > .85*ref):
                return hit
            ray, extent = axis, distance
        elif covered and neck >= 1 and count >= 2 and axis @ direction > .9 and not close and size > 38:
            if np.linalg.norm(point-center) > .9*ref:
                return hit
            self.hand = now, now, center+2.35*size*axis, axis, size, width
            ray, extent = axis, 2.35
        elif not (close and neck >= 3 and count >= 4 and end >= .85 and abs(axis @ direction) > .65):
            return hit
        if resume:
            self.hand = None
            if not (waiting and 0 < now-waiting[0] < .18 and np.linalg.norm(center-waiting[1]) < size
                    and waiting[2] @ axis > .8 and .7*size < waiting[3] < 1.35*size):
                self.pending = now, center, axis, size
                return hit
            self.resumed = pen.confirmed
        measured = _render(hsv, now, center, ray, size, width, extent*size, False).hit
        if extent > end+.08:
            # Không kéo mặt nạ qua đoạn thân bị che.
            box, mask = measured
            x0, y0, x1, y1 = box
            yy, xx = np.ogrid[y0:y1, x0:x1]
            mask[y0:y1, x0:x1] &= (xx-center[0])*ray[0]+(yy-center[1])*ray[1] <= end*size
        if faces:
            # Không dùng pixel trên mặt để xác nhận thân bút. Cần đoạn thân
            # trắng có biên nằm ngoài tất cả các vùng bảo vệ.
            mask = measured[1]
            for fx, fy, fw, fh in faces:
                mask[max(0, int(fy)):int(np.ceil(fy+fh)), max(0, int(fx)):int(np.ceil(fx+fw))] = False
        # Nếu ảnh này đã có ô chứa nắp, tránh co ô về cổ khi tay chia cắt thân.
        if (visible_end < end and close and not at_edge and hit
                and x <= center[0] <= r and y <= center[1] <= b
                and max(r-x, b-y) >= 1.5*size):
            measured = hit
        self.last = now, center, ray, size, width
        self.cached = None if faces else (now, measured)
        return measured
