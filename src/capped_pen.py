"""Xác minh bút thân sáng bằng nắp đậm và các lát cắt vuông góc thân."""
import cv2
import numpy as np

from src.marker_return import cap_signature, paired_ends, recover
from src.pen_adaptive import compensate_dimming, follow
from src.pen_occlusion import exposed_shaft, hand_over_body, skin_pixels
from src.pen_support import support


class CappedPen:
    @classmethod
    def create(cls, patch, selection=None):
        upright = patch if patch.shape[0] > patch.shape[1] else patch.transpose(1, 0, 2)
        original = cls._from_patch(upright, selection)
        if original is not None and (original.scale_delta or original.cap_delta):
            return original
        # Khi ô chọn dư nền, dải đầu tiên có thể nằm bên ngoài nắp.
        # Chỉ căn mẫu một lần, không thay ô gốc dùng để xác minh vị trí.
        h, w = upright.shape[:2]
        if h < 75 or w < 9 or h < 2.5*w:
            return original
        hsv = cv2.cvtColor(upright, cv2.COLOR_BGR2HSV)
        blue = cv2.inRange(hsv, (97, 96, 36), (130, 255, 255))
        blue = cv2.morphologyEx(blue, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        contours = cv2.findContours(blue, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
        parts = [cv2.boundingRect(c) for c in contours if cv2.contourArea(c) >= .018*h*w]
        if len(parts) != 1:
            return original
        x, y, width, length = parts[0]
        if y+length/2 > h/2:
            upright = upright[::-1]
            hsv = hsv[::-1]
            y = h-y-length
        if not (.035*h <= y <= .22*h and .22*h <= length <= .4*h
                and width >= .22*w and 1.65*width < length < 4.6*width):
            return original
        start = max(0, y-length//12)
        stop = min(h, start+round(3.15*length))
        body = hsv[start+(stop-start)//2:stop-(stop-start)//10, x:x+width]
        white = (body[..., 1] < 48) & (body[..., 2] > 120)
        columns = np.flatnonzero(white.mean(axis=0) > .55)
        if len(columns) < .35*width:
            return original
        center = x+int(np.median(columns))
        radius = min(round(.75*width), (stop-start)//8)
        crop = upright[start:stop, max(0, center-radius):center+radius]
        refined = cls._from_patch(crop, selection)
        if refined is None or not refined.scale_delta:
            return original
        # Nền trắng phẳng sau một mảng xanh không phải là thân bút.
        if np.ptp(refined.profile[1:-1]) < 16:
            return original
        refined.aligned_cap = True
        return refined

    @classmethod
    def _from_patch(cls, upright, selection):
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
                # Chỉ dùng độ chênh hai đầu nếu nắp trong ô chọn có hai tông rõ.
                obj.signature = cap_signature(tip, color)
                delta = cls._tip_contrast(tip, color)
                if delta is not None:
                    obj.dim_delta = delta
                    if obj.dual_contrast and obj.sat > 72:
                        obj.cap_delta = delta
                    elif not obj.dual_contrast and abs(delta) >= 20:
                        obj.scale_delta = delta
                profile = np.median(body[..., 2], axis=0)
                obj.profile = np.interp(np.linspace(0, 1, 7), np.linspace(0, 1, len(profile)), profile)
                if selection is not None:
                    obj.origin = np.array(selection).reshape(2, 2)
                return obj
        return None

    @staticmethod
    def _tip_contrast(tip, color):
        n = len(tip)//3
        ends = [part[mask, 2] for part, mask in
                ((tip[:n], color[:n]), (tip[-n:], color[-n:]))]
        if min(map(len, ends)) >= .4*n*tip.shape[1]:
            return float(np.median(ends[1])-np.median(ends[0]))
        return None

    @classmethod
    def probe_selection(cls, patch, selection):
        """Tìm nắp lệch khỏi giữa ô. Chưa chuyển bộ bám trước khi đo được thân."""
        upright = patch if patch.shape[0] > patch.shape[1] else patch.transpose(1, 0, 2)
        h, w = upright.shape[:2]
        if h < 75 or w < 9 or h < 2.5*w:
            return None
        hsv = cv2.cvtColor(upright, cv2.COLOR_BGR2HSV)
        choices = []
        for strip in (hsv, hsv[::-1]):
            tip = strip[:h//3]
            blue = ((tip[..., 0] >= 97) & (tip[..., 0] <= 130)
                    & (tip[..., 1] > 95) & (tip[..., 2] > 35))
            columns = np.flatnonzero(blue.mean(axis=0) > .52)
            if len(columns) < max(5, .22*w) or np.diff(columns).max() > 2:
                continue
            # Đo độ sáng ngay dưới nắp, không lấy nền trong phần dư của ô chọn.
            body = strip[h//2:9*h//10, columns]
            neutral = (body[..., 1] < 48) & (body[..., 2] > 64)
            if min(part.mean() for part in np.array_split(neutral, 2)) < .65:
                continue
            # Ô chọn có thể dư nền về một phía. Học lại mẫu đầy đủ trên
            # các cột có nắp và thân, giữ tọa độ theo ảnh gốc kể cả khi xoay.
            left, right = int(columns[0]), int(columns[-1])+1
            if h < 4*w or left >= w//4 or right <= 3*w//4:
                x, y, r, b = selection
                if patch.shape[0] > patch.shape[1]:
                    box = (x+left, y, x+right, b)
                else:
                    box = (x, y+left, r, y+right)
                fitted = cls._from_patch(upright[:, left:right], box)
                if fitted is not None:
                    fitted.fitted = True
                    choices.append(fitted)
                    continue
            if h < 3.5*w:
                continue
            value = np.median(body[neutral, 2])
            obj = cls(h, np.median(tip[:, columns][blue[:, columns]], axis=0), value)
            obj.backlit = True
            obj.signature = cap_signature(tip[:, columns], blue[:, columns])
            # Ngay cả khi thân tối, giữ mẫu hai tông nếu cả hai đầu nắp đủ rõ.
            obj.dim_delta = cls._tip_contrast(tip[:, columns], blue[:, columns]) or 0.
            obj.brightness = float(np.clip(.9*value, 66, obj.brightness))
            obj.origin = np.array(selection).reshape(2, 2)
            choices.append(obj)
        return choices[0] if len(choices) == 1 else None

    @classmethod
    def probe_motion(cls, frame, selection, result):
        """Khi ô chọn hụt nắp, chỉ thử vùng SAM2 còn giao với ô ban đầu."""
        mask = result.mask
        if mask is None or mask.shape != frame.shape[:2] or not result.score > 1:
            return None
        low, high = np.asarray(selection, int).reshape(2, 2)
        start, stop = np.asarray(result.bbox, int).reshape(2, 2)
        size, span = high-low, stop-start
        major = int(size.argmax())
        if (min(size) < 9 or max(size) < 4*min(size) or min(span) < 9
                or span[major] < 3*span[1-major]
                or not .75*max(size) <= max(span) <= 1.3*max(size)):
            return None
        limits = np.array(frame.shape[1::-1])
        if (np.minimum(low, start) < 0).any() or (np.maximum(high, stop) > limits).any():
            return None
        overlap = np.minimum(high, stop)-np.maximum(low, start)
        if overlap[major] < .65*max(size) or overlap[1-major] < .4*min(size):
            return None
        (x, y), (r, b) = low, high
        if np.count_nonzero(mask[y:b, x:r]) < .12*np.prod(size):
            return None
        # Giữ đủ bề ngang để phát hiện hai nắp cạnh tranh.
        cross = 1-major
        pad = int(min(span)*.4)
        start, stop = start.copy(), stop.copy()
        start[cross] = max(0, min(low[cross], start[cross]-pad))
        stop[cross] = min(limits[cross], max(high[cross], stop[cross]+pad))
        x, y = start
        r, b = stop
        probe = cls.probe_selection(frame[y:b, x:r], (x, y, r, b))
        if probe is None or not probe.fitted:
            return None
        # Một ô nhiễu có thể trùm nền và bút ở bên cạnh. Ô chọn gốc
        # phải chứa nắp hoặc phần thân có biên nối sang đúng bút.
        crop = frame[low[1]:high[1], low[0]:high[0]]
        inside = mask[low[1]:high[1], low[0]:high[0]].astype(bool)
        hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
        if major == 0:
            hsv, inside = hsv.transpose(1, 0, 2), inside.T
        ink = (abs(hsv[..., 0].astype(int)-probe.hue) <= 12) & (hsv[..., 1] > 95)
        if (ink & inside).sum() < .025*inside.size:
            if probe.origin[:, cross].mean() < (low[cross]+high[cross])/2:
                hsv, inside = hsv[:, ::-1], inside[:, ::-1]
            edge = hsv[:, -3:]
            white = ((edge[..., 1] < 48) & (edge[..., 2] > 120) & inside[:, -3:]).all(axis=1)
            contrast = edge[..., 2].mean(axis=1) - np.median(hsv[:, :hsv.shape[1]//2, 2], axis=1)
            if (white & (contrast > 18)).mean() < .12:
                return None
        return probe

    def supported_by_seed(self, mask, score):
        """Mặt nạ SAM2 phải phủ cả hai đầu và giữa vùng bút vừa căn."""
        if mask is None or not score > 1 or self.origin is None:
            return False
        (x, y), (r, b) = self.origin.astype(int)
        if not (0 <= x < r <= mask.shape[1] and 0 <= y < b <= mask.shape[0]):
            return False
        axis = 0 if b-y > r-x else 1
        parts = np.array_split(mask[y:b, x:r], 3, axis)
        return all(part.size and np.count_nonzero(part) >= .25*part.size for part in parts)

    def __init__(self, length, color, brightness):
        self.signature = self.recovery = self.rescue = None
        self.adaptive = self.exposure = None
        self.blocked_anchor = None
        self.assist = None
        self.hand_pose = None
        self.anchor = self.origin = self.confirmed = None
        self.value = float(brightness)
        self.profile = None
        self.fitted = False
        self.backlit = False
        self.body_ref = self.body_hit = None
        self.warning_ok = False
        self.conflict = self.pose = self.veto_pair = None
        self.cap_seen = None
        self.bridged = False
        self.covered_conflict = self.other_tip_at = None
        self.dim_delta = 0.
        self.contrast_sample = None
        self.calibrated = False
        self.tip_since = None
        self.cap_delta = 0.
        self.aligned_cap = False
        self.far_ready = False
        self.after_block = False
        self.scale_delta = 0.
        self.model_hint = None
        self.first_image = None
        self.start_ambiguous = False
        self.length = length
        self.hue = int(color[0])
        self.sat = int(max(72, color[1]*.48))
        self.brightness = max(105, brightness*.68)
        self.last = self.pending = self.hit = None

    @property
    def dual_contrast(self):
        return self.backlit or self.value < 155

    def _calibrate_cap(self, hsv, center, axis, size, width, now):
        """Ô chọn ngược sáng có thể cắt dải nắp. Đo lại trên hai ảnh đã xác nhận."""
        if not (self.backlit and 10 <= abs(self.dim_delta) < 20 and self.conflict is None
                and .20*self.length <= size <= .55*self.length and 1.8*width < size < 4.5*width):
            self.contrast_sample = None
            return
        normal = np.array([-axis[1], axis[0]])
        along = np.array([-.32, -.26, -.20, .20, .26, .32])[:, None]*size
        cross = np.array([-.18, 0., .18])[:, None]*width
        grid = center + along[:, None]*axis + cross*normal
        x, y = np.rint(grid).astype(int).transpose(2, 0, 1)
        h, w = hsv.shape[:2]
        previous, self.contrast_sample = self.contrast_sample, None
        if x.min() < 0 or x.max() >= w or y.min() < 0 or y.max() >= h:
            return
        samples = hsv[y, x].astype(float).reshape(2, 9, 3)
        blue = (abs(samples[..., 0]-self.hue) <= 12) & (samples[..., 1] >= self.sat)
        if blue.sum(axis=1).min() < 8:
            return
        diffs = samples[1, :, 2] - samples[0, :, 2]
        delta = float(np.median(diffs))
        if delta*self.dim_delta <= 0 or abs(delta) < 20 or (diffs*delta > 0).sum() < 8:
            return
        if (previous and 0 < now-previous[0] < .18 and abs(delta-previous[1]) < 12
                and np.linalg.norm(center-previous[2]) < size and axis @ previous[3] > .85):
            self.dim_delta = .5*(delta+previous[1])
            self.calibrated = True
            return
        self.contrast_sample = now, delta, center, axis

    def _cap_direction(self, hsv, center, axis, size, width, reference=None, saturation=None):
        """Đối chiếu hai dải trên nắp với mẫu gốc, không học từ nền."""
        if reference is None:
            reference = self.cap_delta
        if abs(reference) < 20 or not 1.65*width < size < 4.6*width:
            return None
        normal = np.array([-axis[1], axis[0]])
        offsets = np.array([.19, .26, .33])[:, None]*axis*size
        cross = np.array([-.19, 0, .19])[:, None]*normal*width
        grid = center + np.array([-1, 1])[:, None, None, None]*offsets[:, None] + cross
        x, y = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
        h, w = hsv.shape[:2]
        if x.min() < 0 or x.max() >= w or y.min() < 0 or y.max() >= h:
            return None
        sample = hsv[y, x].astype(float)
        if saturation is None:
            saturation = self.sat
        blue = (abs(sample[..., 0]-self.hue) <= 15) & (sample[..., 1] >= saturation)
        if blue.sum(axis=(1, 2)).min() < 7:
            return None
        diff = sample[1, ..., 2] - sample[0, ..., 2]
        delta = np.median(diff)
        min_delta = 10 if saturation < self.sat else 13
        if abs(delta) < max(min_delta, .32*abs(reference)) or (diff*delta > 0).sum() < 7:
            return None
        return axis if delta*reference > 0 else -axis

    def _edge_body(self, hsv, center, axis, size, width, now):
        """Chỉ đo đến mép khi SAM2 cũng bị cắt và vẫn thấy thân nối với nắp."""
        if (self.conflict is not None or self.model_hint is None or self.pose is None
                or not 0 <= now-self.confirmed < 1.25):
            return None
        low, high = np.reshape(self.model_hint, (2, 2))
        if np.any(high <= low) or np.any(center < low-width) or np.any(center > high+width):
            return None
        direction = self._cap_direction(hsv, center, axis, size, width)
        if direction is None or direction @ self.pose[1] < .85:
            return None
        major = int(np.argmax(abs(direction)))
        bounds = np.array(hsv.shape[1::-1])
        positive = direction[major] > 0
        if (bounds[major]-high[major] if positive else low[major]) > 2:
            return None
        limit = bounds[major]-1 if positive else 0
        end = (limit-center[major]) / (direction[major]*size)
        if not .82 <= end <= 1.55 or high[1-major]-low[1-major] > 3*width:
            return None
        normal = np.array([-direction[1], direction[0]])
        line = center + np.linspace(.62, end-.04, 6)[:, None]*size*direction
        grid = line[:, None] + np.array([-.2, 0, .2])[:, None]*width*normal
        points = np.rint(grid).astype(int)
        if (points < 0).any() or (points >= bounds).any():
            return None
        sample = hsv[points[..., 1], points[..., 0]]
        neutral = (sample[..., 1] < 48) & (sample[..., 2] > max(75, .63*self.value))
        # Nền tường xám phẳng cũng trung tính nhưng thiếu vân sáng ngang.
        variation = np.ptp(sample[..., 2], axis=1)
        if (neutral.sum(axis=1) >= 2).sum() >= 5 and np.median(variation) >= 7:
            return direction, end
        return None

    def _supported(self, center, size, width, axis):
        """Ô SAM2 chỉ xác nhận hướng và tỷ lệ, không cấp vị trí vẽ."""
        if not (self.dual_contrast or self.scale_delta) or self.profile is None:
            return None
        hint = self.model_hint
        if self.confirmed is None and self.origin is not None:
            hint = self.origin.ravel()
        if hint is None or self.conflict is not None:
            return None
        x, y, r, b = hint
        span = np.array([r-x, b-y])
        if min(span) <= 0 or max(span) < 3*min(span):
            return None
        major = int(span.argmax())
        if abs(axis[major]) < .9 or not 1.85*size < max(span) < 3.8*size:
            return None
        if not .55*width < min(span) < 2.8*width:
            return None
        offset = np.abs(center - [(x+r)/2, (y+b)/2])
        if offset[major] < .61*max(span) and offset[1-major] < 1.6*width:
            return np.array([(x+r)/2, (y+b)/2]) - center
        return None

    @staticmethod
    def _shaded_body(rays, direction, along, samples, valid, values):
        """Tay che giữa thân nhỏ. Hai phần lộ ra phải có cùng vệt sáng ngang."""
        core = valid[:, :, 1:4] & (samples[:, :, 1:4, 1] < 40)
        core &= values[:, :, 1:4] >= 58
        slope = values[:, :, 3] - values[:, :, 1]
        # Thử cả hai phía sáng khi xoay bút. Phải thấy thân ngay sau nắp
        # và sát đuôi trên cùng một tia, không kéo dài theo ô cũ.
        stripes = core.all(axis=2) & (np.abs(slope) >= 18)
        stripes &= (rays @ direction > .9)[:, None]
        for sign in (1, -1):
            same = stripes & (sign*slope > 0)
            good = (same[:, :6].sum(axis=1) >= 3) & (same[:, 13:].sum(axis=1) >= 5)
            if good.any():
                best = int(np.argmax(good * same.sum(axis=1)))
                # Bỏ đốm sáng trên nền tách khỏi cụm đuôi bút.
                tail = np.flatnonzero(same[best, 13:]) + 13
                runs = np.split(tail, np.flatnonzero(np.diff(tail) > 2)+1)
                cluster = max(runs, key=len)
                if len(cluster) >= 4:
                    return rays[best], along[cluster[-1]]
        return None

    def _scale_body(self, direction, toward, rays, along, valid, samples, mid, values):
        """Đo thân tối trên nền sáng từ phía sáng của nắp hai tông."""
        # Tìm dải trung tính liên tục, hai biên tương phản với nền.
        # Bút bi trong suốt không có dải thân rộng và đều như bút trắng.
        inside = valid[:, :, 1:4] & (samples[:, :, 1:4, 1] <= 55)
        inside &= values[:, :, 1:4] >= max(70, .44*self.value)
        core = inside.sum(axis=2) >= 2
        edges = (np.abs(mid[:, :, None] - values[:, :, [0, 4]]) > 10)
        good = core & (edges & valid[:, :, [0, 4]]).all(axis=2)
        aligned = rays @ direction > .9
        if toward is not None and toward @ direction <= 0:
            return None
        # Không nối qua hai lát cắt liền nhau bị đứt để tránh kéo sang nền.
        gaps = ~core[:, 1:] & ~core[:, :-1]
        stop = np.where(gaps.any(axis=1), gaps.argmax(axis=1), len(along))
        good &= np.arange(len(along)) < stop[:, None]
        scores = good.sum(axis=1) * aligned
        best = int(scores.argmax())
        if scores[best] < (8 if toward is not None else 10):
            return None
        rows = np.flatnonzero(good[best])
        # Độ sáng của phần thân sát nắp có thể trùng với nền. Chỉ bỏ qua biên
        # đầu khi phần lõi liền mạch và hai biên phía sau đều rõ.
        solid = (self.aligned_cap and rows[0] <= 7 and len(rows) >= 13
                 and core[best, :rows[-1]+1].all())
        if (rows[0] > 4 and not solid) or along[rows[-1]] < 1.55:
            return None
        return rays[best], along[rows[-1]]

    def _shaft(self, hsv, center, axis, size, width, *, continuity=False, near=False):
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
        if self.dual_contrast:
            # Trước cửa sổ, thân trắng có thể tối hơn nền ở một hoặc cả hai phía.
            contrast = np.abs(mid[:, :, None]-values[:, :, [0, 4]])
            edges |= ((contrast > 12) & valid[:, :, [0, 4]]).all(axis=2)
        # Nền sáng có thể làm thân tối đi. Chỉ nới độ sáng ở chỗ
        # SAM2 đồng ý, vẫn cần thân trung tính, có biên ở cả hai phía.
        toward = self._supported(center, size, width, axis)
        if self.scale_delta:
            # Chỉ mở rộng khi đã xác nhận bút. SAM2 hỗ trợ vị trí, còn hướng
            # và độ dài phải đo được trên ảnh hiện tại, kể cả lúc xoay.
            large = size >= .72*self.length
            if (self.confirmed is not None and self.conflict is None
                    and (near or toward is not None)):
                direction = self._cap_direction(hsv, center, axis, size, width, self.scale_delta)
                if direction is not None:
                    measured = self._scale_body(direction, toward, rays, along, valid, samples, mid, values)
                    if measured is not None:
                        return measured
                    if (self.aligned_cap and near and size < .30*self.length
                            and (toward is None or toward @ direction > 0)):
                        partial = self._shaded_body(rays, direction, along, samples, valid, values)
                        if partial is not None:
                            return partial
            if large:
                return None
            toward = None
        if toward is not None:
            neutral = valid & (samples[..., 1] <= 55)
            neutral &= values >= max(64, .54*self.value)
            contrast = np.abs(mid[:, :, None]-values[:, :, [0, 4]])
            borders = ((contrast > 10) & valid[:, :, [0, 4]]).all(axis=2)
            local = (neutral[:, :, 1:4].sum(axis=2) >= 2) & borders
            local &= (local.sum(axis=1) >= 9)[:, None]
            core |= local
            edges |= local
        good = core & edges
        scores = good.sum(axis=1)
        if toward is not None:
            aligned = rays @ toward > .45*size
            if np.any(aligned & (scores >= 9)):
                scores[~aligned] = 0
        elif continuity and self.conflict is None and self.pose is not None:
            # Khi SAM2 lệch nền, chỉ ưu tiên hướng cũ nếu thân hiện tại
            # còn khớp mẫu sáng ngang đã lấy lúc chọn.
            aligned = rays @ self.pose[1] > .9
            best = int(np.argmax(scores*aligned))
            if (scores[best] >= 12 and aligned[best] and
                    self._identity(hsv, (center, size, width, rays[best], 1.7, True))):
                scores[~aligned] = 0
        direction = self._cap_direction(hsv, center, axis, size, width)
        if direction is not None:
            # Khi bút đi qua tranh hoặc sát mép, đo đến hết phần thân
            # trung tính liên tục. Không kéo qua khoảng đứt lên nền.
            aligned = rays @ direction > .9
            visible = valid[:, :, 1:4] & (samples[:, :, 1:4, 1] < 48)
            visible &= values[:, :, 1:4] >= max(75, .63*self.value)
            strip = visible.sum(axis=2) >= 2
            strip &= (abs(mid - mid[:, 2:3]) < 40)
            runs = np.cumprod(strip[:, 1:], axis=1).sum(axis=1)
            # Không tính vùng phẳng sau đoạn thân bị che vào chiều dài.
            # Chỉ chấp nhận đến lát cắt còn thấy biên hoặc vân ngang.
            texture = np.ptp(values[:, :, 1:4], axis=2) >= 7
            index = np.arange(len(along))
            measured = (good | texture) & (index <= runs[:, None])
            runs = (measured * index).max(axis=1)
            eligible = aligned & (runs >= 5)
            if eligible.any() and self.conflict is None:
                best = int(np.argmax(eligible * (runs + .3*good.sum(axis=1))))
                count = int(runs[best])
                edge_count = good[best, :count+1].sum()
                if edge_count >= 4 or (continuity and count >= 10 and edge_count >= 2):
                    return rays[best], along[count]
            scores[~aligned] = 0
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

    def _split(self, hsv, center, size, width, axis, now):
        """Tay chắn giữa bút. Kiểm tra đoạn trắng sát nắp hoặc đuôi cùng trục."""
        if self.anchor is None or not 0 < now-self.confirmed <= 1.6 or not 0 < now-self.last[0] <= .15:
            return None
        origin, ref, span, direction = self.anchor
        if (abs(axis @ direction) < .94 or np.linalg.norm(center-origin) > ref
                or not .48*ref < size < 1.25*ref or not .7*span < width < 1.4*span):
            return None
        if axis @ direction < 0:
            axis = -axis
        center = center + .5*(ref-size)*axis
        normal = np.array([-axis[1], axis[0]])
        along = np.linspace(.6, 2.65, 25)
        rays = np.array([axis, direction, direction+.10*normal, direction-.10*normal])
        grid = (center + rays[:, None, None]*along[None, :, None, None]*ref
                + np.array([-.84, 0, .84])[None, None, :, None]*normal*span)
        x, y = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
        h, w = hsv.shape[:2]
        valid = ((x >= 0) & (x < w) & (y >= 0) & (y < h)).all(axis=2)
        samples = hsv[y.clip(0, h-1), x.clip(0, w-1)].astype(int)
        hue, sat, val = samples[:, :, 1].transpose(2, 0, 1)
        hand = valid & ((hue < 23) | (hue > 165)) & (sat > 32) & (val > 50)
        tail = (valid & (sat < 52) & (val >= .84*self.value)
                & (val-samples[:, :, [0, 2], 2].max(axis=2) > 10))
        for ray, skin, white in zip(rays, hand, tail):
            if (now-self.confirmed < .82 and skin[:14].sum() >= 8
                    and .88*ref < size < 1.12*ref and np.linalg.norm(center-origin) < .75*ref
                    and np.linalg.norm(center-self.last[1]) < .38*ref):
                return center, ref, width, ray, .5, True
            if skin[:14].sum() >= 5 and white[:3].all():
                return center, ref, width, ray, 1., True
            rows = np.flatnonzero(white & (along > 1.6))
            if (skin[:14].sum() >= 5 and len(rows) >= 4 and rows[-1] >= 19
                    and np.diff(rows).max() <= 2):
                return center, ref, width, ray, along[rows[-1]], True
        return None

    def _same_profile(self, hsv, line, normal, span):
        # Mẫu ngang cố định từ ô chọn. Thân trơn không đủ bằng chứng nối dài.
        if self.profile is None or np.ptp(self.profile) < 9:
            return False
        grid = line[:, None] + np.linspace(-.28, .28, 7)[None, :, None]*span*normal
        x, y = np.rint(grid).astype(int).transpose(2, 0, 1)
        sample = np.median(hsv[y, x, 2], axis=0)
        if np.ptp(sample) < 7 or abs(sample.mean()-self.profile.mean()) > 32:
            return False
        # Một mép có thể lẫn nền khi bút nghiêng.
        for idx in (slice(None), slice(1, None), slice(None, -1)):
            a = self.profile[idx]-self.profile[idx].mean()
            b = sample[idx]-sample[idx].mean()
            if np.ptp(b) >= 7 and abs(a @ b) > .65*np.linalg.norm(a)*np.linalg.norm(b):
                return True
        return False

    def _covered(self, hsv, now, exclude=None):
        """Chỉ nối thân gần nắp vừa xác nhận, không tự học từ vùng trắng."""
        if (self.anchor is None or not 0 < now-self.confirmed <= 1.6
                or not 0 < now-self.last[0] <= .15):
            return None
        origin, size, width, axis = self.anchor
        recent = now-self.confirmed <= .15
        h, w = hsv.shape[:2]
        mid = origin + 1.5*size*axis
        x, y = np.maximum(0, (mid-2.3*size).astype(int))
        roi = hsv[y:int(mid[1]+2.3*size), x:int(mid[0]+2.3*size)]
        if not roi.size:
            return None
        bright = cv2.inRange(roi, (0, 0, int(.82*self.value)), (180, 52, 255))
        hits = []
        for contour in cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            area = cv2.contourArea(contour)
            if area < .46*size*width:
                continue
            pt, (u, v), angle = cv2.minAreaRect(contour)
            length, span = max(u, v), min(u, v)
            if not (.95*size < length < 2.6*size and .62*width < span < 1.65*width
                    and length > 2.4*span and area > .62*length*span):
                continue
            theta = np.deg2rad(angle + (90 if v > u else 0))
            ray = np.array([np.cos(theta), np.sin(theta)])
            if ray @ axis < 0:
                ray = -ray
            if ray @ axis < .94:
                continue
            normal = np.array([-ray[1], ray[0]])
            body = np.array(pt) + [x, y]
            center = body - (2.4*size - .5*length)*ray
            if exclude is not None and np.linalg.norm(center-exclude) < 1.6*width:
                continue
            delta = center-self.last[1]
            if abs(delta @ ray) > .85*size or abs(delta @ normal) > 1.5*size:
                continue
            # Kiểm tra cạnh hai bên và vùng che ngay phía trên thân.
            line = body + np.linspace(-.34, .34, 9)[:, None]*length*ray
            samples = line[:, None] + np.array([-.8, 0, .8])[None, :, None]*span*normal
            cap = center + np.linspace(-.25, .25, 9)[:, None]*size*ray
            points = np.rint(np.vstack((samples.reshape(-1, 2), cap))).astype(int)
            if (points < 0).any() or (points >= [w, h]).any():
                continue
            colors = hsv[points[:, 1], points[:, 0]]
            vals = colors[:-9, 2].reshape(-1, 3).astype(float)
            if (vals[:, 1]-vals[:, [0, 2]].max(axis=1) > 10).sum() < 6:
                continue
            hue, sat, val = colors[-9:].T.astype(int)
            hand = ((hue < 23) | (hue > 165)) & (sat > 32) & (val > 50)
            blue = (abs(hue-self.hue) <= 15) & (sat > self.sat*.42)
            if now-self.cap_seen > .15 and blue.sum() < 3 and not self._same_profile(hsv, line, normal, span):
                continue
            if (hand.sum() >= 2 and (hand | blue).sum() >= 5 and abs(delta @ normal) < 1.6*width
                    and np.linalg.norm(center-origin) < 1.2*size and .72*width < span < 1.4*width):
                hits.append((center, size, span, ray, 2.4, True))
            elif recent and blue.sum() >= 4:
                hits.append((center, size, span, ray, 2.4, True))
        return hits[0] if len(hits) == 1 else None

    def _blue_at_tip(self, hsv, tip, width):
        # Đầu xanh ngắn có thể lọt qua các lát cắt thưa dọc thân.
        x, y = np.maximum(0, np.rint(tip-width).astype(int))
        patch = hsv[y:int(tip[1]+width), x:int(tip[0]+width)]
        blue = cv2.inRange(patch, (self.hue-16, 46, 45), (self.hue+16, 255, 255))
        # Tóc tối cạnh đuôi trắng có thể hơi xanh. Đòi hỏi đủ sáng hoặc xanh đậm.
        blue[(patch[..., 2] < 76) & (patch[..., 1] < 94)] = 0
        return cv2.countNonZero(blue) > .12*width**2

    def _visible_body(self, hsv, now):
        """Đo riêng đoạn thân dưới tay. Không kéo dài ô qua phần bị che."""
        if self.body_ref is None or not 0 < now-self.confirmed < 6:
            return None
        stamp, mid, axis, size, width = self.body_ref
        # Cho phép tìm lại sau một lần đổi cách cầm. Không vẽ trong khoảng trống.
        grace = .58 if stamp-self.confirmed > .8 and np.ptp(self.profile) >= 50 else .36
        if not 0 < now-stamp <= grace:
            return None
        h, w = hsv.shape[:2]
        x, y = np.maximum(0, (mid-2*size).astype(int))
        roi = hsv[y:int(mid[1]+2*size), x:int(mid[0]+2*size)]
        if not roi.size:
            return None
        bright = cv2.inRange(roi, (0, 0, int(.90*self.value)), (180, 52, 255))
        hits = []
        for contour in cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            area = cv2.contourArea(contour)
            if area < .32*size*width:
                continue
            pt, (u, v), angle = cv2.minAreaRect(contour)
            length, span = max(u, v), min(u, v)
            if not (.82*size < length < 2.65*size and .48*width < span < 1.48*width
                    and length > 2.9*span and area > .62*length*span):
                continue
            theta = np.deg2rad(angle + (90 if v > u else 0))
            ray = np.array([np.cos(theta), np.sin(theta)])
            if ray @ axis < 0:
                ray = -ray
            body = np.array(pt) + [x, y]
            normal = np.array([-ray[1], ray[0]])
            delta = body-mid
            if (ray @ axis < .90 or abs(delta @ normal) > 1.65*width
                    or abs(delta @ ray) > 1.22*size):
                continue
            line = body + np.linspace(-.33, .33, 9)[:, None]*length*ray
            grid = line[:, None] + np.array([-1., 0., 1.])[None, :, None]*span*normal
            cover = body - (.5*length + np.linspace(.10, .58, 9)[:, None]*size)*ray
            pts = np.rint(np.vstack([grid.reshape(-1, 2), cover])).astype(int)
            if (pts < 0).any() or (pts >= [w, h]).any():
                continue
            colors = hsv[pts[:, 1], pts[:, 0]]
            hue, sat, val = colors[-9:].T
            if (((hue < 23) | (hue > 165)) & (sat > 32) & (val > 55)).sum() < 5:
                continue
            values = colors[:-9, 2].reshape(9, 3).astype(int)
            if (values[:, 1]-values[:, [0, 2]].max(axis=1) > 18).sum() < 7:
                continue
            if not self._same_profile(hsv, line, -normal, span*1.35):
                continue
            hits.append((body, ray, length, span))
        if len(hits) != 1:
            return None
        body, ray, length, span = hits[0]
        if self._blue_at_tip(hsv, body+.5*length*ray, width):
            self.hand_pose = self.body_ref = None
            return None
        self.body_ref = now, body, ray, size, width
        normal = np.array([-ray[1], ray[0]])
        corners = [body + a*length*ray + b*span*normal for a, b in
                   [(-.5, -.7), (-.5, .7), (.5, .7), (.5, -.7)]]
        mask = np.zeros((h, w), np.uint8)
        cv2.fillConvexPoly(mask, np.rint(corners).astype(np.int32), 1)
        x, y, w, h = cv2.boundingRect(mask)
        self.body_hit = now
        return (x, y, x+w, y+h), mask.view(bool)

    def _identity(self, hsv, candidate):
        center, size, width, axis, end, _ = candidate
        if end < 1.65 or not 1.8 < size/width < 4.5:
            return False
        normal = np.array([-axis[1], axis[0]])
        line = center + np.linspace(.72, min(1.72, end), 9)[:, None]*size*axis
        grid = line[:, None] + np.array([-.9, 0, .9])[None, :, None]*width*normal
        points = np.rint(grid).astype(int)
        if (points < 0).any() or (points >= hsv.shape[1::-1]).any():
            return False
        colors = hsv[points[..., 1], points[..., 0]]
        values = colors[..., 2].astype(int)
        edges = np.abs(values[:, 1:2]-values[:, [0, 2]]) > 10
        if (edges.all(axis=1) & (colors[:, 1, 1] < 50)).sum() < 5:
            return False
        if self.profile is None or np.ptp(self.profile) < 9:
            # Thân trơn chỉ dùng được để kiểm tra tại vị trí cũ.
            return abs(np.median(values[:, 1])-self.value) < 25
        return self._same_profile(hsv, line, normal, width) or self._same_profile(hsv, line, -normal, width)

    def _moving_start(self, candidate, now):
        """Chỉ mở vùng chọn khi SAM2 và ảnh mới cùng chỉ về một bút gần đó."""
        if self.model_hint is None or self.start_ambiguous or self.conflict is not None:
            return False
        center, size, width, axis, end, _ = candidate
        if not (.23*self.length < size < .52*self.length and end >= 1.65):
            return False
        lo, hi = np.reshape(self.model_hint, (2, 2))
        span = hi-lo
        if (min(span) < .55*width or min(span) > 3*width
                or not .65*self.length <= max(span) <= 1.4*self.length):
            return False
        low, high = self.origin
        delta = np.linalg.norm(center - np.clip(center, low, high))
        early = now-self.first_image <= 1.
        if delta > self.length*(.7 if early else .4):
            return False
        # Đo cả nắp và đoạn thân trên cùng trục. Ô cũ không được dùng để vẽ.
        if (np.linalg.norm(center-np.clip(center, lo, hi)) > width
                or ((lo+hi)*.5-center) @ axis < .4*size):
            return False
        body = center + 1.35*size*axis
        if np.linalg.norm(body-np.clip(body, lo, hi)) > width:
            return False
        return True

    @staticmethod
    def _white_neck(hsv, center, axis, size, width):
        """Phần thân sát nắp phải trắng trên nhiều lát cắt, kể cả khi nằm ngang."""
        normal = np.array([-axis[1], axis[0]])
        line = center + np.linspace(.70, 1.45, 10)[:, None]*size*axis
        points = line[:, None] + np.array([-.22, 0., .22])[None, :, None]*width*normal
        x, y = np.rint(points).astype(int).transpose(2, 0, 1)
        h, w = hsv.shape[:2]
        valid = (x >= 0) & (x < w) & (y >= 0) & (y < h)
        colors = hsv[y.clip(0, h-1), x.clip(0, w-1)]
        white = valid & (colors[..., 1] <= 26) & (colors[..., 2] >= 92)
        return (white.sum(axis=1) >= 2).sum() >= 7

    @staticmethod
    def _second_tip(center, axis, size, width, blobs):
        """Bút bi có hai đoạn xanh nằm dọc cùng trục, bút trắng chỉ có nắp."""
        for pt, (u, v), angle in blobs:
            if not (.48*size < max(u, v) < 1.9*size and .48*width < min(u, v) < 2*width):
                continue
            delta = pt - center
            if not 1.45*size < abs(delta @ axis) < 4.1*size:
                continue
            if abs(delta[0]*axis[1] - delta[1]*axis[0]) > 1.35*width:
                continue
            theta = np.deg2rad(angle + (90 if v > u else 0))
            if abs(axis @ [np.cos(theta), np.sin(theta)]) > .92:
                return True
        return False

    def _blue_tail(self, hsv, center, axis, size, width, min_sat=55):
        """Tìm đầu xanh nhạt của bút bi dọc phần thân đang định nhận lại."""
        normal = np.array([-axis[1], axis[0]])
        line = center + np.linspace(1.85, 4.1, 23)[:, None]*size*axis
        grid = line[:, None] + np.linspace(-1.25, 1.25, 13)[None, :, None]*width*normal
        x, y = np.rint(grid).astype(int).transpose(2, 0, 1)
        h, w = hsv.shape[:2]
        valid = (x >= 0) & (x < w) & (y >= 0) & (y < h)
        colors = hsv[y.clip(0, h-1), x.clip(0, w-1)]
        blue = valid & (abs(colors[..., 0].astype(int)-self.hue) <= 16)
        blue &= (colors[..., 1] >= min_sat) & (colors[..., 2] >= 45)
        dense = blue.sum(axis=1) >= 2
        return bool(np.any(dense[:-2] & dense[1:-1] & dense[2:]))

    def _small_cap(self, hsv, center, size, *, shadow=False):
        # Chỉ tìm màu nhạt quanh lõi xanh đã thấy, tránh nới ngưỡng toàn ảnh.
        x, y = np.rint(center).astype(int)
        pad = int(size * (2 if shadow else 1))
        left, top = max(0, x-pad), max(0, y-pad)
        roi = hsv[top:y+pad, left:x+pad]
        mask = cv2.inRange(roi, (self.hue-15, max(52, int(.74*self.sat)), 30 if shadow else 50),
                           (self.hue+15, 255, 255))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        for blob in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            if cv2.pointPolygonTest(blob, (float(x-left), float(y-top)), False) < 0:
                continue
            (cx, cy), (u, v), angle = cv2.minAreaRect(blob)
            if (size <= max(u, v) <= (2.8 if shadow else 1.5)*size and min(u, v) >= 5
                    and max(u, v) > 1.5*min(u, v) and cv2.contourArea(blob) >= .55*u*v):
                return (cx+left, cy+top), (u, v), angle, cv2.contourArea(blob)
        return None

    @staticmethod
    def _full_shaft(hsv, center, axis, size, width, *, distant, near=False):
        """Đo dọc thân trên ảnh hiện tại, kể cả khi mép nắp lệch trục bút."""
        normal = np.array([-axis[1], axis[0]])
        offsets = np.linspace(-.24, .24, 9) if distant else np.linspace(-.12, .12, 7)
        rays = axis + offsets[:, None]*normal
        if distant:
            rays = np.vstack((rays, -rays))
        rays /= np.linalg.norm(rays, axis=1, keepdims=True)
        along = np.linspace(.62, 2.62, 21)
        cross = np.array([-.84, -.21, 0., .21, .84])
        grid = (center + rays[:, None, None]*along[None, :, None, None]*size
                + normal*cross[None, None, :, None]*width)
        x, y = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
        h, w = hsv.shape[:2]
        valid = ((x >= 0) & (x < w) & (y >= 0) & (y < h)).all(axis=2)
        samples = hsv[y.clip(0, h-1), x.clip(0, w-1)]
        values = samples[..., 2].astype(float)
        inside = values[:, :, 1:4]
        neutral = (samples[:, :, 1:4, 1] <= (40 if distant else 50))
        neutral &= inside >= (120 if distant else 78)
        core = valid & (neutral.sum(axis=2) >= 2)
        delta = inside.mean(axis=2)[:, :, None] - values[:, :, [0, 4]]
        # Khi ở xa, cần dải trắng sáng hơn nền cả hai bên. Không suy diễn
        # từ riêng màu xanh vì nắp bút bi cũng có thể có cùng màu.
        if distant:
            # Khi thân chạm trắng tuyệt đối, hai mép vẫn phải phân biệt
            # được với nền. Nền cũng cháy trắng thì bỏ qua.
            margin = np.where(inside.mean(axis=2) >= 245, 7, 15)
            edges = (delta > margin[:, :, None]).all(axis=2)
        else:
            edges = (np.abs(delta) > 10).all(axis=2)
            edges |= np.ptp(inside, axis=2) >= 22
        gaps = ~core[:, 1:] & ~core[:, :-1]
        stop = np.where(gaps.any(axis=1), gaps.argmax(axis=1), len(along))
        visible = core & (np.arange(len(along)) < stop[:, None])
        good = edges & visible
        count = good.sum(axis=1)
        eligible = (visible[:, :6].sum(axis=1) >= 5) & (count >= (11 if distant else 12))
        eligible &= good[:, 12:].sum(axis=1) >= 3
        if distant and not eligible.any():
            # Ngón tay có thể cắt ngang thân nhỏ. Chỉ nối nếu thấy hai
            # đoạn sáng có hai biên, cùng trục, ngăn bởi vùng tối ở giữa.
            stripe = edges & core & (inside.mean(axis=2) >= 155)
            pair = stripe[:, :-1] & stripe[:, 1:]
            head = pair[:, :5].any(axis=1)
            tail = pair[:, 13:] & pair[:, 12:-1]
            shadow = valid[:, 4:14] & (inside[:, 4:14].mean(axis=2) < 145)
            # Khoảng hở cùng màu với nền tối không chứng minh có tay che.
            if not near:
                # So với nền dọc hai bên phần thân sáng. Tay có thể
                # rộng hơn cả lát cắt ngay tại nơi bị che.
                sat = samples[:, :, :, 1].astype(float)
                shade = sat[:, 4:14, 1:4].mean(axis=2)
                bg_sat = sat[:, :, [0, 4]].mean(axis=2)
                weight = stripe.sum(axis=1, keepdims=True).clip(min=1)
                baseline = (bg_sat*stripe).sum(axis=1, keepdims=True)/weight
                background = values[:, :, [0, 4]].mean(axis=2)
                brightness = (background*stripe).sum(axis=1, keepdims=True)/weight
                shadow &= (shade >= 22) & ((np.abs(shade-baseline) >= 12)
                                           | (np.abs(inside[:, 4:14].mean(axis=2)-brightness) >= 12))
            eligible = head & (tail.sum(axis=1) >= 2) & (stripe.sum(axis=1) >= 9)
            eligible &= (shadow[:, :-1] & shadow[:, 1:]).any(axis=1)
            if eligible.any():
                good = stripe
                count = stripe.sum(axis=1)
                visible = core
        if not eligible.any():
            return None
        if distant and eligible[:len(offsets)].any() and eligible[len(offsets):].any():
            return None
        best = int(np.argmax(eligible * (count + .4*visible.sum(axis=1))))
        rows = np.flatnonzero(good[best])
        # Hai đốm sáng rời ở cuối không đủ để nối thân qua một khoảng trống.
        if rows[-2]-rows[-3] > 2:
            rows = rows[:-2]
        elif rows[-1]-rows[-2] > 2:
            rows = rows[:-1]
        return rays[best], along[rows[-1]]

    def _turning(self, hsv, center, size, now):
        """Khi nắp nhòe, đo hướng mới từ dải thân trắng thay vì trục vệt xanh."""
        if self.last is None or self.conflict is not None or not 0 < now-self.confirmed < .16:
            return None
        _, previous, ref, axis, span = self.last
        if (span < 1.65 or ref < .18*self.length or not .5*ref < size < 1.10*ref
                or np.linalg.norm(center-previous) > 1.35*ref):
            return None
        normal = np.array([-axis[1], axis[0]])
        angles = np.linspace(-1.25, 1.25, 31)[:, None]
        rays = np.cos(angles)*axis + np.sin(angles)*normal
        normals = np.column_stack((-rays[:, 1], rays[:, 0]))
        along = np.linspace(.53, 2.58, 22)
        across = np.array([-.38, -.08, 0., .08, .38])
        grid = (center + rays[:, None, None]*along[None, :, None, None]*ref
                + normals[:, None, None]*across[None, None, :, None]*ref)
        x, y = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
        h, w = hsv.shape[:2]
        valid = ((x >= 0) & (x < w) & (y >= 0) & (y < h)).all(axis=2)
        samples = hsv[y.clip(0, h-1), x.clip(0, w-1)]
        values = samples[..., 2].astype(float)
        core = values[:, :, 1:4]
        white = (samples[:, :, 1:4, 1] < 46) & (core > 155)
        visible = valid & (white.sum(axis=2) >= 2)
        delta = core.mean(axis=2)[:, :, None] - values[:, :, [0, 4]]
        good = visible & (delta.min(axis=2) > 12)
        ok = (good[:, :7].sum(axis=1) >= 3) & (good[:, 11:].sum(axis=1) >= 3)
        ok &= (good.sum(axis=1) >= 10) & (visible[:, :16].sum(axis=1) >= 12)
        # Đuôi xòe quạt do nhòe. Cần lõi trắng sát nắp và thân sáng
        # tiếp nối, chỉ dùng tạm trong cửa sổ xác nhận ngắn.
        if not ok.any():
            bright = visible[:, :7] & (core[:, :7].mean(axis=2) > 183)
            ok = (bright.sum(axis=1) >= 5) & (good[:, :9].sum(axis=1) >= 6)
            ok &= (visible[:, :14].sum(axis=1) >= 11) & visible[:, 11:14].any(axis=1)
        if not ok.any():
            return None
        best = int(np.argmax(ok * (good.sum(axis=1) + .3*visible.sum(axis=1))))
        ray = rays[best]
        rows = np.flatnonzero(good[best])
        end = along[rows[-1] if rows[-1]-rows[-2] <= 2 else rows[-2]]
        return ray, np.clip(end, span-.12, span+.12)

    def _faint_shaft(self, hsv, now, center, ref, rays, samples, valid):
        """Tìm cặp biên mảnh khi thân trắng gần màu tường và nắp vẫn có hai tông."""
        if (not self.scale_delta or now-self.confirmed >= .92
                or self.other_tip_at is not None and now-self.other_tip_at < .4):
            return None
        size, direction, origin = self.pose
        if (np.linalg.norm(center-origin) > (2.2+12*(now-self.confirmed))*size
                or not .64*size < ref < 1.55*size):
            return None
        values = samples[..., 2].astype(float)
        inside = values[:, :, 1:4].mean(axis=2)
        neutral = valid & (samples[:, :, 1:4, 1].mean(axis=2) < 40) & (inside > 94)
        # Chọn theo tổng bằng chứng dọc thân thay vì một điểm sáng cục bộ.
        contrast = inside-values[:, :, [0, 4]].max(axis=2)
        # Vạch đơn trên tường có thể kéo trung bình lên, cần bề rộng thực.
        margins = values[:, :, 1:4]-values[:, :, [0, 4]].max(axis=2, keepdims=True)
        edge = neutral & (contrast > 3) & ((margins > 2).sum(axis=2) >= 2)
        score = (edge*contrast.clip(0, 18)).sum(axis=1)
        # Hai đốm sáng rời trên tường không tạo thành một thân bút liên tục.
        spans = np.lib.stride_tricks.sliding_window_view(edge[:, 3:19], 7, axis=1)
        continuous = spans.any(axis=2).all(axis=1)
        eligible = (continuous & (rays @ direction > .80) & (neutral[:, 2:17].sum(axis=1) >= 12)
                    & (edge[:, 2:10].sum(axis=1) >= 2) & (edge[:, 10:20].sum(axis=1) >= 2)
                    & (edge.sum(axis=1) >= 7) & (score >= 47))
        if not eligible.any():
            return None
        axis = rays[np.argmax(eligible*score)]
        width = .44*ref
        tone = self._cap_direction(hsv, center, axis, ref, width, self.dim_delta, 49)
        if (tone is None or tone @ axis < 0 or self._blue_tail(hsv, center, axis, ref, width, 45)
                or self._blue_tail(hsv, center, -axis, ref, width, 45)):
            return None
        self.bridged = False
        near = now-self.confirmed < .2 and np.linalg.norm(center-origin) < 2.8*size
        return center, ref, width, axis, 2.35, near

    def _rotating_body(self, hsv, now, blobs):
        """Vệt nắp khi xoay nhanh quanh tay. Tìm lại trục bằng thân trắng hiện tại."""
        if (not self.scale_delta or self.pose is None or self.conflict is not None or len(blobs) > 1
                or not 0 < now-self.confirmed < .24 or self.last is None
                or self.other_tip_at is not None and now-self.other_tip_at < .3):
            return None
        size, direction, origin = self.pose
        if not .21*self.length < size < .47*self.length or self.last[4] < 1.6:
            return None
        pivot = origin+1.7*size*direction
        x0, y0 = np.maximum(0, pivot-2.8*size).astype(int)
        x1, y1 = np.minimum(hsv.shape[1::-1], pivot+2.8*size).astype(int)
        crop = hsv[y0:y1, x0:x1]
        if not crop.size:
            return None
        ink = cv2.inRange(crop, (self.hue-16, 32, 65), (self.hue+16, 255, 255))
        ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8))
        parts = [g for g in cv2.findContours(ink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
                 if cv2.contourArea(g) > .10*size**2]
        if len(parts) != 1 or cv2.contourArea(parts[0]) > 2*size**2:
            return None
        center = np.array(cv2.minAreaRect(parts[0])[0])+[x0, y0]
        if (np.linalg.norm(center-pivot) > 2.6*size
                or blobs and np.linalg.norm(center-blobs[0][0][0]) > size):
            return None
        angles = np.arange(64)*np.pi/32
        rays = np.column_stack((np.cos(angles), np.sin(angles)))
        side = np.column_stack((-rays[:, 1], rays[:, 0]))
        grid = center + size*(rays[:, None, None]*np.linspace(.55, 2.45, 20)[None, :, None, None]
                              + side[:, None, None]*np.array([-.46, -.08, 0., .08, .46])[None, :, None])
        x, y = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
        h, w = hsv.shape[:2]
        valid = ((x >= 0) & (x < w) & (y >= 0) & (y < h)).all(axis=2)
        s = hsv[y.clip(0, h-1), x.clip(0, w-1)]
        light = s[:, :, 1:4, 2].mean(axis=2)
        contrast = light-s[:, :, [0, 4], 2].max(axis=2)
        stripe = valid & (light > 158) & (s[:, :, 1:4, 1].mean(axis=2) < 36) & (contrast > 14)
        score = stripe.sum(axis=1)
        best = score.argmax()
        axis = rays[best]
        if (score[best] < 7 or stripe[best, :8].sum() < 3 or stripe[best, 9:].sum() < 2
                or np.any((score > .8*score[best]) & (rays @ axis < .7))
                or np.linalg.norm(center+1.7*size*axis-pivot) > 1.15*size
                or self._blue_tail(hsv, center, axis, size, .4*size, 46)):
            return None
        return center, size, .43*size, axis, 2.38, True

    def _distant_body(self, hsv, now, blobs):
        """Nắp nhỏ dễ mất trục khi lóa. Đo lại thân trên ảnh mới quanh nắp."""
        if (not self.scale_delta or self.pose is None or self.profile is None
                or self.conflict is not None or not self.far_ready or self.length < 150):
            return None
        size, _, previous = self.pose
        if size > .17*self.length or not 0 < now-self.confirmed < 1.12:
            return None
        # Chỉ xét một cụm nắp. Lõi xanh có thể bị tách bởi vệt phản chiếu.
        pieces = [(np.array(pt), max(dims), area) for (pt, dims, _), area in blobs
                  if min(dims) >= 3 and min(pt) >= 11 and area >= .08*size**2]
        if not pieces:
            radius = min(.65*self.length, (3+5*(now-self.confirmed))*size)
            x0, y0 = np.maximum(0, previous-radius).astype(int)
            x1, y1 = np.minimum(hsv.shape[1::-1], previous+radius).astype(int)
            mask = cv2.inRange(hsv[y0:y1, x0:x1], (self.hue-13, 56, 54), (self.hue+13, 255, 255))
            for g in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
                area = cv2.contourArea(g)
                if area < .055*size**2:
                    continue
                pt, dims, _ = cv2.minAreaRect(g)
                if min(dims) >= 4 and min(pt[0]+x0, pt[1]+y0) > 10:
                    pieces.append((np.array(pt)+[x0, y0], max(dims), area))
        if not pieces or len(pieces) > 3:
            return None
        center = np.average([p for p, _, _ in pieces], axis=0, weights=[a for _, _, a in pieces])
        cap = max(d for _, d, _ in pieces)
        if (not .29*size < cap < 1.72*size or sum(a for _, _, a in pieces) < .061*size**2
                or any(np.linalg.norm(p-center) > .7*size for p, _, _ in pieces)
                or np.linalg.norm(center-previous) > (2.4 + 12*(now-self.confirmed))*size):
            return None
        ref = np.clip(.45*size+.55*cap, .087*self.length, .112*self.length)
        angles = np.arange(48)*np.pi/24
        rays = np.column_stack((np.cos(angles), np.sin(angles)))
        side = np.column_stack((-rays[:, 1], rays[:, 0]))
        along = np.linspace(.49, 2.69, 23)
        grid = center + ref*(rays[:, None, None]*along[None, :, None, None]
                             + side[:, None, None]*np.array([-.44, -.11, 0., .11, .44])[None, None, :, None])
        x, y = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
        h, w = hsv.shape[:2]
        valid = ((x >= 0) & (x < w) & (y >= 0) & (y < h)).all(axis=2)
        samples = hsv[y.clip(0, h-1), x.clip(0, w-1)]
        value = samples[..., 2].astype(float)
        core = value[:, :, 1:4]
        white = (samples[:, :, 1:4, 1] < 51) & (core > 149)
        visible = valid & (white.sum(axis=2) >= 2)
        contrast = core.mean(axis=2)-value[:, :, [0, 4]].max(axis=2)
        edge = visible & (contrast > 10)
        eligible = ((visible[:, :7].sum(axis=1) >= 3) & (edge[:, :9].sum(axis=1) >= 2)
                    & (edge[:, 9:].sum(axis=1) >= 2) & (edge.sum(axis=1) >= 6)
                    & (visible.sum(axis=1) >= 8))
        # Lúc ngón tay che đoạn sát nắp, đòi hỏi hai biên dài phía đuôi.
        eligible |= ((edge.sum(axis=1) >= 11) & (edge[:, :10].sum(axis=1) >= 1)
                     & (edge[:, 12:].sum(axis=1) >= 5))
        if not eligible.any() or np.linalg.norm(center-previous) > (2.4 + 5*(now-self.confirmed))*size:
            return self._faint_shaft(hsv, now, center, ref, rays, samples, valid)
        score = eligible*(edge.sum(axis=1) + .5*visible.sum(axis=1))
        best = score.argmax()
        axis = rays[best]
        if np.any((score >= .85*score[best]) & (rays @ axis < .80)):
            return None
        width = .48*ref
        if (self._blue_tail(hsv, center, axis, ref, width)
                or self._blue_tail(hsv, center, -axis, ref, width)):
            return None
        rows = np.flatnonzero(edge[best])
        # Không nối hai mảng sáng nếu đoạn giữa trùng nền thấy cạnh thân.
        missing = ~visible[best, rows[0]:rows[-1]+1]
        if np.any(missing[:-2] & missing[1:-1] & missing[2:]):
            gap = samples[best, rows[0]:rows[-1]+1, 2, 1:][missing].astype(float)
            bg = samples[best, rows][:, [0, 4], 1:].mean(axis=(0, 1))
            if (np.abs(gap-bg).max(axis=1) > 13).sum() < 2:
                return None
        end = along[rows[-1] if rows[-1]-rows[-2] <= 2 else rows[-2]]
        if end < 1.36:
            return None
        return center, ref, width, axis, end, True

    def _narrow_stripe(self, hsv, center, size, width, axis):
        """Loại vạch hẹp nếu cả hai bên đã là nền ở một phần tư bề rộng nắp."""
        if not self.dual_contrast or abs(self.dim_delta) < 20:
            return False
        normal = np.array([-axis[1], axis[0]])
        line = center + np.linspace(.7, 1.9, 12)[:, None]*size*axis
        grid = line[:, None] + np.array([-.25, 0., .25])[:, None]*width*normal
        x, y = np.rint(grid).astype(int).transpose(2, 0, 1)
        h, w = hsv.shape[:2]
        valid = ((x >= 0) & (x < w) & (y >= 0) & (y < h)).all(axis=1)
        val = hsv[y[valid], x[valid], 2].astype(float)
        contrast = val[:, [0, 2]] - val[:, 1:2]
        return ((contrast > 30).all(axis=1) | (contrast < -30).all(axis=1)).sum() >= 6

    def _dim_pen(self, hsv, now, blobs=()):
        """Tìm lại thân tối bằng hai dải nắp và hai cạnh trên cùng ảnh."""
        saturation = max(42, int(.62*self.sat)) if self.dual_contrast else self.sat
        minimum = 30 if self.dual_contrast else 24
        ink = cv2.inRange(hsv, (self.hue-15, saturation, minimum), (self.hue+15, 255, 255))
        ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        parts = [c for c in cv2.findContours(ink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
                 if cv2.contourArea(c) >= .003*self.length**2]
        if len(parts) != 1:
            return None
        if any(cv2.pointPolygonTest(parts[0], rect[0], False) < 0 for rect, _ in blobs):
            return None
        (x, y), (u, v), angle = cv2.minAreaRect(parts[0])
        size, width = max(u, v), min(u, v)
        # Nắp rất lớn vẫn phải qua bước xác minh cận cảnh của _locate.
        max_ratio = 5 if self.dual_contrast else 4.55
        minimum_size = .125 if self.calibrated else .16
        if (not minimum_size*self.length < size < .72*self.length or not 1.67*width < size < max_ratio*width
                or cv2.contourArea(parts[0]) < .46*size*width):
            return None
        center = np.array([x, y])
        if self.dual_contrast:
            width = max(width, .25*size)
        theta = np.deg2rad(angle + (90 if v > u else 0))
        ray = np.array([np.cos(theta), np.sin(theta)])
        axis = self._cap_direction(hsv, center, ray, size, width, self.dim_delta, saturation)
        near = (self.last is not None and 0 <= now-self.last[0] < .20
                and np.linalg.norm(center-self.last[1]) < 1.35*size
                and .58 < size/self.last[2] < 1.65)
        # Khi lia, phần xanh nhìn thấy có thể ngắn đi. Chỉ dùng hướng cũ
        # để chọn dấu của trục mới nếu tâm thân vẫn liền mạch.
        weak = axis is None
        if (weak and self.dual_contrast and self.last is not None and self.conflict is None
                and 0 <= now-self.confirmed < .12 and 0 <= now-self.last[0] < .10):
            _, point, ref, direction, _ = self.last
            alignment = ray @ direction
            if .55 < size/ref < 1.8 and abs(alignment) > .55:
                guess = ray if alignment > 0 else -ray
                shift = center + size*guess - (point + ref*direction)
                if np.linalg.norm(shift) < max(size, ref) and np.linalg.norm(center-point) < 1.35*size:
                    axis, near = guess, True
        if axis is None:
            return None
        if (not near and self.dual_contrast and self.last and not weak and self.conflict is None
                and 0 < now-self.last[0] < .09 and now-self.confirmed < .2):
            _, point, ref, direction, _ = self.last
            shift = center + size*axis - (point + ref*direction)
            near = (1.65 <= size/ref < 2.15 and np.linalg.norm(center-point) < size
                    and np.linalg.norm(shift) < .7*size)
        # Tìm trục chịu được sai lệch góc của nắp bị nhòe khi xoay.
        normal = np.array([-axis[1], axis[0]])
        rays = axis + np.linspace(-.20, .20, 7)[:, None]*normal
        along = np.linspace(.62, 2.64, 24)
        cross = np.array([-.88, -.16, 0., .16, .88])[:, None]*normal*width
        points = center + rays[:, None, None]*along[None, :, None, None]*size + cross
        x, y = np.rint(points).astype(int).transpose(3, 0, 1, 2)
        h, w = hsv.shape[:2]
        valid = (x >= 0) & (x < w) & (y >= 0) & (y < h)
        samples = hsv[y.clip(0, h-1), x.clip(0, w-1)]
        val = samples[..., 2].astype(float)
        core = val[:, :, 1:4].mean(axis=2)
        # Mức sáng tham chiếu lấy ở phần thân ngay sau nắp, không học từ tay.
        level = np.median(core[:, :5], axis=1, keepdims=True)
        neutral = (samples[:, :, 1:4, 1] <= 45).sum(axis=2) >= 2
        ceiling = max(self.brightness+6, 1.3*self.value) if self.dual_contrast else self.brightness+6
        if self.calibrated and not weak and 0 <= round(center[1]) < h and 0 <= round(center[0]) < w:
            ceiling = max(ceiling, min(205, 1.55*float(hsv[round(center[1]), round(center[0]), 2])))
        same = (np.abs(core-level) < .32*level) & (level >= 50) & (level < ceiling)
        borders = abs(core[..., None]-val[:, :, [0, 4]]) > 10
        borders |= samples[:, :, [0, 4], 1] > 51
        edges = borders.all(axis=2)
        body = valid.all(axis=2) & neutral & same
        good = body & edges
        # Hai lát cắt mất liên tiếp kết thúc thân, không nối tiếp vào nền.
        gap = ~body[:, 1:] & ~body[:, :-1]
        good[:, 1:] &= ~np.maximum.accumulate(gap, axis=1)
        # Nền xám có thể cùng độ sáng. Dừng khi mất cả hai mép kéo dài.
        flat = ~borders.any(axis=2)
        gap = flat[:, :-3] & flat[:, 1:-2] & flat[:, 2:-1] & flat[:, 3:]
        good[:, 3:] &= ~np.maximum.accumulate(gap, axis=1)
        counts = good.sum(axis=1) * (good[:, :7].sum(axis=1) >= 2)
        best = int(np.argmax(counts))
        if counts[best] < (8 if near else 11):
            return None
        axis = rays[best]
        if self._blue_tail(hsv, center, axis, size, width, min_sat=46 if self.dual_contrast else 55):
            return None
        if self.dual_contrast and self.pose is not None and axis @ self.pose[1] < -.85:
            # Nếu tông nắp đảo chiều mà phía cũ vẫn có thân, không đổi sang nền.
            back = center - along[:12, None, None]*size*axis + cross
            bx, by = np.rint(back).astype(int).transpose(2, 0, 1)
            inside = ((bx >= 0) & (bx < w) & (by >= 0) & (by < h)).all(axis=1)
            strip = hsv[by.clip(0, h-1), bx.clip(0, w-1)]
            gray = (strip[:, 2, 1] <= 45) & (strip[:, 2, 2] >= 50)
            diff = strip[:, 2:3, 2].astype(float) - strip[:, [0, 4], 2]
            if (inside & gray & (abs(diff) > 10).all(axis=1)).sum() >= 6:
                return None
        end = along[np.flatnonzero(good[best])[-1]]
        # Không gia hạn mốc xác nhận khi chỉ suy ra hướng từ ảnh trước.
        self.bridged = weak
        return center, size, width, axis, end, near

    def _end_on(self, hsv, blobs, now):
        """Nắp thu ngắn theo trục, sau đó quay tròn khi chĩa về máy."""
        if (not self.backlit or abs(self.dim_delta) < 20 or len(blobs) != 1
                or self.last is None or self.anchor is None or self.conflict is not None
                or not 0 <= now-self.last[0] < .10 or not 0 <= now-self.confirmed < .22
                or (self.other_tip_at is not None and now-self.other_tip_at < .25)):
            return None
        (pt, (a, b), _), area = blobs[0]
        size, width = max(a, b), min(a, b)
        origin, ref, span, axis = self.anchor
        center = np.array(pt)
        if (not .65*span < width < 1.35*span or size > 1.65*width
                or area < .62*width*size or size > .86*ref):
            return None
        # Ràng buộc với trục gốc cả khi tâm dịch ít qua nhiều ảnh.
        shift = center-origin
        if not (.22*ref < shift @ axis < 1.4*ref
                and abs(shift @ np.array([-axis[1], axis[0]])) < .62*ref):
            return None
        if self.tip_since is None:
            # Hình tròn thay thế đột ngột một bút còn nguyên chiều dài
            # chưa đủ để xác nhận chuyển động chĩa vào camera.
            if self.last[4] > 1.85:
                return None
        elif now-self.tip_since >= .12 or np.linalg.norm(center-self.last[1]) > span*1.4:
            return None
        x, y = np.rint(center).astype(int)
        hue, sat, val = map(int, hsv[y, x])
        if abs(hue-self.hue) > 12 or sat < self.sat or val < 45:
            return None
        if self.tip_since is None:
            self.tip_since = now
        return center, size, width, axis, .55, True

    def _return_from_tip(self, hsv, blobs, now):
        """Sau khi nhìn dọc trục, dùng lại hai tông nắp và thân theo hướng mới."""
        if (self.tip_since is None or not 0 < now-self.tip_since < .28 or len(blobs) != 1
                or self.conflict is not None or self.pose is None):
            return None
        (pt, (a, b), angle), area = blobs[0]
        size, width = max(a, b), min(a, b)
        ref, _, origin = self.pose
        center = np.array(pt)
        if (not 1.9*width < size < 4*width or area < .55*size*width
                or np.linalg.norm(center-origin) > 2.25*ref or not .6*ref < size < 2.4*ref):
            return None
        theta = np.deg2rad(angle + (90 if b > a else 0))
        ray = np.array([np.cos(theta), np.sin(theta)])
        axis = self._cap_direction(hsv, center, ray, size, width, self.dim_delta)
        if axis is None or self._blue_tail(hsv, center, axis, size, width, min_sat=46):
            return None
        shaft = self._shaft(hsv, center, axis, size, width, near=True)
        if (shaft is None or shaft[0] @ axis < .85 or shaft[1] < 1.02
                or self._narrow_stripe(hsv, center, size, width, shaft[0])):
            return None
        return center, size, width, *shaft, True

    def _locate(self, frame, now, evidence=None):
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        minimum = int(np.clip(.5*self.value, 35, 50)) if self.backlit else 50
        ink = cv2.inRange(hsv, (self.hue-15, self.sat, minimum), (self.hue+15, 255, 255))
        # Tách nền xanh nhạt dính vào nắp. Giữ vùng lóa cùng sắc độ
        # và các nắp đậm khác để vẫn phát hiện xung đột giữa hai bút.
        if self.dual_contrast and self.profile is not None and self.sat > 72:
            close = cv2.inRange(hsv, (self.hue-6, self.sat, minimum),
                                (self.hue+6, 255, 255))
            strong = cv2.inRange(hsv, (self.hue-15, int(self.sat*1.38), minimum),
                                 (self.hue+15, 255, 255))
            refined = cv2.bitwise_or(close, strong)
            # Không xóa nắp bị nhạt ở một bút riêng khi bút thứ hai đi vào.
            # Đo trên vùng gốc để vệt phản sáng không chia nắp thành mảnh nhỏ.
            for blob in cv2.findContours(ink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
                if cv2.contourArea(blob) < .003*self.length**2:
                    continue
                u, v = cv2.minAreaRect(blob)[1]
                if max(u, v) > max(1.8*min(u, v), .25*self.length) and cv2.contourArea(blob) > .6*u*v:
                    cv2.drawContours(refined, [blob], 0, 255, -1)
            ink = cv2.bitwise_and(ink, refined)
        ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        candidates = []
        split = []
        edge_candidate = None
        shifted = None
        other_pen = False
        # Chỉ tìm nắp nhỏ sau khi đã thấy đúng bút ở kích thước thường.
        allow_small = self.confirmed is not None and self.profile is not None
        area_min = .003*self.length**2
        if allow_small:
            area_min = min(area_min, max(40, .0008*self.length**2))
        contours = cv2.findContours(ink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
        if evidence is not None and (self.model_hint is not None
                                     or (self.backlit and self.signature is not None)):
            evidence.append((hsv, contours))
        blobs = [(cv2.minAreaRect(c), area)
                 for c in contours
                 if (area := cv2.contourArea(c)) >= area_min]
        # Đầu xa của bút bi bị nhòe có thể nhỏ hơn ngưỡng nhận nắp.
        # Giữ nó để loại trừ, tuyệt đối không thêm vào danh sách ứng viên.
        check_pair = (self.backlit and self.signature is not None and self.confirmed is not None
                      and now-self.confirmed > .35)
        ends = blobs
        if check_pair and blobs:
            ends = blobs + [(cv2.minAreaRect(c), area) for c in contours
                            if 32 <= (area := cv2.contourArea(c)) < area_min]
        for (pt, (u, v), angle), area in blobs:
            size, width = max(u, v), min(u, v)
            small = size <= .12*self.length or area < .003*self.length**2
            if (small and allow_small and 13 <= size < .14*self.length
                    and (width < 5 or size < .075*self.length or area < .55*size*width)):
                refined = self._small_cap(hsv, pt, size)
                if refined is not None:
                    pt, (u, v), angle, area = refined
                    size, width = max(u, v), min(u, v)
            if small and not (allow_small and max(14, .075*self.length) <= size < .17*self.length
                              and width >= 5 and area >= .55*size*width):
                continue
            # Một nắp duy nhất còn gần vị trí cũ, bị nhòe khi xoay.
            if (not small and self.last is not None and self.scale_delta
                    and self.profile is not None and size < 1.95*width
                    and area >= .55*size*width
                    and sum(a >= .10*area for _, a in blobs) == 1):
                turn = self._turning(hsv, np.array(pt), size, now)
                if turn is not None:
                    ref = self.last[2]
                    if (self._blue_tail(hsv, np.array(pt), turn[0], ref, width)
                            or self._blue_tail(hsv, np.array(pt), -turn[0], ref, width)):
                        other_pen = True
                        continue
                    edge_candidate = np.array(pt), ref, min(width, .51*ref), *turn, True
                    candidates.append(edge_candidate)
                    continue
            if size >= 1.20*self.length or not 1.45*width < size < 5*width:
                continue
            large = size >= .72*self.length
            if large and not (self.scale_delta and self.confirmed is not None
                              and self.conflict is None and 2.1*width < size < 3.9*width):
                continue
            theta = np.deg2rad(angle + (90 if v > u else 0))
            center = np.array(pt)
            outside = (not self.backlit and self.confirmed is None and self.origin is not None
                       and (np.any(center < self.origin[0]) or np.any(center > self.origin[1])))
            if outside and (self.profile is None or np.linalg.norm(
                    center-np.clip(center, *self.origin)) > .7*self.length):
                continue
            axis = np.array([np.cos(theta), np.sin(theta)])
            near = (self.last is not None and 0 <= now-self.last[0] < .21
                    and np.linalg.norm(center-self.last[1]) < 1.35*max(size, self.last[2])
                    and .58 < size/self.last[2] < 1.65)
            # Nắp nhòe khi lia nhanh chỉ được nới ngưỡng ở gần mốc vừa thấy.
            if area < (.46 if near else .52)*size*width:
                continue
            if (len(blobs) > 1 and
                    self._second_tip(center, axis, size, width, (rect for rect, _ in blobs))):
                other_pen = True
                continue
            # Ô chọn ngược sáng có thể thiếu mẫu thân để phân biệt ruột
            # bút bi. Kiểm tra hai đầu trước khi xác nhận lại sau khoảng vắng.
            if check_pair and len(ends) > 1 and paired_ends(center, axis, size, width, ends):
                other_pen = True
                continue
            # Bút bi bị nhòe có thể chỉ còn một đầu vượt ngưỡng màu.
            # Trước khi bắt lại, kiểm cả hai hướng ngay trên ảnh gốc.
            if (not near and self.profile is not None and abs(self.dim_delta) < 20
                    and self.signature is not None and self.confirmed is not None
                    and now-self.confirmed > .35
                    and any(self._blue_tail(hsv, center, d, size, width) for d in (axis, -axis))):
                other_pen = True
                continue
            continuity = (near and self.dual_contrast and self.profile is not None
                          and self.sat > 72 and 0 <= now-self.confirmed < .20)
            if small:
                shaft = self._full_shaft(hsv, center, axis, size, width, distant=True, near=near)
                if shaft is None:
                    continue
            else:
                shaft = self._shaft(hsv, center, axis, size, width, continuity=continuity, near=near)
                if (near and self.profile is not None and self.conflict is None and not large
                        and (shaft is None or shaft[1] < 2.17)
                        and 1.9*width < size < 4.3*width
                        and abs(axis @ self.last[3]) > .91 and now-self.confirmed < .2
                        and (shaft is None or shaft[0] @ self.last[3] > .85)):
                    forward = axis if axis @ self.last[3] > 0 else -axis
                    longer = self._full_shaft(hsv, center, forward, size, width, distant=False)
                    if longer is not None and (shaft is None or longer[1] > shaft[1]):
                        shaft = longer
            # Kiểm tra cả khi đo lại theo trục thông thường. Nắp bút bi
            # có thể trùng vị trí cũ hoặc quay ngược lúc hai bút giao nhau.
            if (not near and self.scale_delta and self.pose is not None and len(blobs) > 1
                    and shaft and shaft[1] < 1.65 and shaft[0] @ self.pose[1] < -.8):
                other_pen = True
                continue
            check_tip = ((small and near) or (self.scale_delta and self.confirmed is not None
                         and (size < 1.95*width or (not near and size >= .30*self.length))))
            if check_tip and shaft and self._blue_tail(hsv, center, shaft[0], size, width):
                # Đổi bút ngay tại chỗ vẫn phải kiểm tra đầu xanh bị lóa.
                other_pen = True
                continue
            if large and shaft is None:
                continue
            bounds = np.array(hsv.shape[1::-1])
            margin = min(*center, *(bounds-center))
            if (self.dual_contrast and not near and shaft is not None and self.pose is not None
                    and shaft[0] @ self.pose[1] < -.8 and shaft[1] < 1.8
                    and margin < size):
                continue
            if self.dual_contrast and near and shaft is not None and shaft[0] @ self.last[3] < -.85:
                # Nắp vừa đi qua một dải sáng. Không lật thân sang phía đối diện.
                shaft = None
            clipped = False
            if near and (shaft is None or shaft[1] < 1.18):
                edge = self._edge_body(hsv, center, axis, size, width, now)
                if edge is not None:
                    shaft, clipped = edge, True
            if near and not clipped and (shaft is None or shaft[1] < 1.18):
                parts = self._split(hsv, center, size, width, axis, now)
                if parts:
                    split.append(parts)
                    continue
            if shaft is None:
                if (not near or now-self.confirmed > .25
                        or np.linalg.norm(center-self.last[1]) > .95*self.last[2]):
                    continue
                if axis @ self.last[3] < 0:
                    axis = -axis
                end = .5
            else:
                axis, end = shaft
                if not clipped and end < 1.18 and (not near or now-self.confirmed >= .25):
                    continue
            if self.confirmed is not None:
                # Mảnh xanh bị cắt ở mép dễ ghép nhầm với cạnh sáng phía trong.
                tip = center - .65*size*axis
                cropped = (tip < 0).any() or (tip >= bounds).any()
                if cropped and size < .26*self.length:
                    continue
                if not near and size < .20*self.length and margin < size:
                    continue
            candidate = center, size, width, axis, end, near
            # Khi bút lùi xa, vân thân mờ dần. Kiểm tra độ trung tính
            # ngay sau nắp để loại ruột xanh trong suốt trên nền sáng.
            if (self.confirmed is not None and not near and size < .30*self.length
                    and (not self._white_neck(hsv, center, axis, size, width)
                         or self._blue_tail(hsv, center, axis, size, width)
                         or self._blue_tail(hsv, center, -axis, size, width))):
                continue
            if outside:
                if not self._identity(hsv, candidate):
                    continue
                shifted = candidate
            # Khi bút trở lại từ mép, nền phía trên nắp có thể giống thân.
            # Đảo hướng sau mất dấu cần khớp mẫu thân hoặc trục SAM2.
            if (self.dual_contrast and self.profile is not None and self.pose is not None
                    and not near and now-self.confirmed > .4 and axis @ self.pose[1] < -.8):
                toward = self._supported(center, size, width, axis)
                if (toward is None or axis @ toward < .45*size) and not self._identity(hsv, candidate):
                    continue
            if clipped:
                edge_candidate = candidate
            # Vệt lóa có thể chia một nắp thành hai lõi xanh. Hai lần
            # đo lại trùng tâm và cùng trục chỉ là một ứng viên.
            if small and any(np.linalg.norm(center-prev[0]) < .4*min(width, prev[2])
                             and .8 < size/prev[1] < 1.25 and axis @ prev[3] > .92
                             for prev in candidates):
                continue
            candidates.append(candidate)
        dim = None
        # Chỉ xét xung đột khi đã biết vị trí thân bút gốc dưới tay.
        # Nhánh tay che đôi khi chỉ giữ được nắp khi bút lướt qua tay.
        # Chỉ thay nó khi đo được một thân dài trùng nắp và trùng hướng.
        single_split = self.dual_contrast and len(split) == 1 and not candidates and self.conflict is None
        if ((not split or single_split) and not other_pen and self.conflict is self.covered_conflict
                and self.confirmed is not None
                and abs(self.dim_delta) >= 20
                and (not candidates or len(candidates) == 1 and candidates[0][4] < 2.1)):
            dim = self._dim_pen(hsv, now, blobs)
            # Không cho nhánh chống nhòe thử lại sọc đã loại theo trục mới.
            if dim is not None and self._narrow_stripe(hsv, *dim[:4]):
                self.body_ref = None
                return None
            if dim is not None and single_split:
                cap, ref, _, direction, end, _ = split[0]
                if (dim[-1] and dim[4] >= 1.8 and dim[4]*dim[1] > end*ref
                        and np.linalg.norm(dim[0]-cap) < .45*ref and dim[3] @ direction > .88):
                    split.clear()
                    candidates = [dim]
            elif dim is not None:
                if not candidates or (np.linalg.norm(dim[0]-candidates[0][0]) < .55*dim[1]
                                      and dim[1]*dim[4] > candidates[0][1]*candidates[0][4]):
                    candidates = [dim]
        # Khi đã thấy hai đầu xanh, một ảnh nhòe mất đầu thứ hai
        # không đủ để nhận lại bằng một đoạn thân ngắn.
        if other_pen:
            self.tip_since = None
            self.other_tip_at = now
        if (self.other_tip_at is not None and 0 <= now-self.other_tip_at < .18
                and abs(self.dim_delta) >= 20 and len(candidates) == 1 and not split
                and not candidates[0][-1] and candidates[0][4] < 1.65):
            self.body_ref = None
            return None
        # Không để nhánh chịu nhòe hoặc che khuất vẽ lại đúng cây bút
        # vừa bị loại. Vẫn nhận bút trắng riêng có đủ bằng chứng.
        if other_pen and not candidates:
            self.body_ref = None
            return None
        # Đếm cả bút không trùng gợi ý SAM2 trước khi chọn. Nếu có
        # hai bút giống nhau, chờ xác nhận lại bên trong ô chọn gốc.
        if shifted is not None:
            if len(candidates) + len(split) > 1:
                self.start_ambiguous = True
            if not self._moving_start(shifted, now):
                return None
        if len(candidates) + len(split) > 1:
            self.body_ref = None
            if self.pose is not None and self.conflict is None:
                radius, _, previous = self.pose
                points = [item[0] for item in candidates + split]
                nearest = min(points, key=lambda pt: np.linalg.norm(pt-previous))
                others = [pt for pt in points if pt is not nearest]
                self.conflict = previous, radius, others
                self.veto_pair = self.conflict
            return None
        if self.conflict is not None:
            if not candidates:
                return None
            point = candidates[0][0]
            previous, radius, others = self.conflict
            distance = np.linalg.norm(point-previous)
            if (candidates[0][1] < .17*self.length
                    and (distance > radius or any(np.linalg.norm(point-pt) <= distance for pt in others))):
                return None
            if candidates[0] is dim:
                # Chỉ xác nhận lại sát tâm gốc và cách xa nắp vừa bị loại.
                # update vẫn đòi hai ảnh liên tiếp sau khi mất mốc.
                if (distance > .45*radius or not .72*radius < dim[1] < 1.35*radius
                        or any(np.linalg.norm(point-pt) < .70*radius for pt in others)):
                    return None
            elif not self._identity(hsv, candidates[0]):
                return None
            if distance > radius or any(np.linalg.norm(point-pt) <= distance for pt in others):
                if (now-self.confirmed < .20 or self.profile is None or np.ptp(self.profile) < 9
                        or any(np.linalg.norm(point-pt) < radius for pt in others)):
                    return None
        if self.backlit:
            if candidates:
                point = candidates[0][0]
                if self.confirmed is None:
                    low, high = self.origin
                    if np.any(point < low) or np.any(point > high):
                        return None
                if self.pose is not None and not candidates[0][-1] and 0 <= now-self.confirmed < .4:
                    # Vệt xanh nhỏ quay ngang đột ngột dễ ghép nhầm với cạnh cửa sổ.
                    old_size, old_axis, _ = self.pose
                    if candidates[0][1] < .72*old_size and abs(candidates[0][3] @ old_axis) < .6:
                        return None
        if split:
            self.cap_seen = now
            self.bridged = True
            return split[0]
        if candidates:
            if self.tip_since is not None:
                # Kiểm tra cả đường bám thường khi một bút khác thay chỗ
                # nắp tròn, trước khi tích lũy hai ảnh xác nhận.
                point, ref, span, direction, _, _ = candidates[0]
                measured = self._cap_direction(hsv, point, direction, ref, span, self.dim_delta)
                if ((measured is not None and measured @ direction < 0)
                        or self._blue_tail(hsv, point, direction, ref, span, min_sat=46)):
                    return None
            covered = self._covered(hsv, now, candidates[0][0])
            if covered is not None:
                if candidates[0] is dim:
                    # Vẫn thấy thân của bút gốc. Không để nắp bên cạnh
                    # tự xác nhận ở khung sau khi mốc theo dõi đã mất.
                    self.conflict = self.covered_conflict = covered[0], covered[1], [dim[0]]
                    self.veto_pair = self.conflict
                self.body_ref = None
                return None
            # Không gia hạn thời gian xác nhận chỉ bằng đoạn thân cụt.
            self.bridged = candidates[0] is edge_candidate or (candidates[0] is dim and self.bridged)
            return candidates[0]
        self.bridged = True
        tip = self._end_on(hsv, blobs, now)
        if tip is not None:
            return tip
        turned = self._return_from_tip(hsv, blobs, now)
        if turned is not None:
            return turned
        hit = self._blurred(hsv, now)
        if hit is not None and self._narrow_stripe(hsv, *hit[:4]):
            return None
        if hit is None and self.body_ref is not None:
            hit = self._sweep(hsv, now)
        if hit is None:
            hit = self._distant_body(hsv, now, blobs)
        if hit is None:
            hit = self._rotating_body(hsv, now, blobs)
        return hit

    def _sweep(self, hsv, now):
        """Vệt nhòe ngang có thể rộng hơn nắp. Đo thân dọc trục đã xác minh."""
        if self.pose is None or self.conflict is not None or not 0 < now-self.confirmed <= .42:
            return None
        size, axis, previous = self.pose
        if size < .21*self.length:
            return None
        faint = cv2.inRange(hsv, (self.hue-17, 40, 65), (self.hue+17, 255, 255))
        blobs = [g for g in cv2.findContours(faint, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
                 if cv2.contourArea(g) >= .25*size**2]
        if len(blobs) != 1:
            return None
        blob = blobs[0]
        x, y, w, h = cv2.boundingRect(blob)
        if not (.48*size < min(w, h) and max(w, h) < 2.35*size and cv2.contourArea(blob) > .35*w*h):
            return None
        m = cv2.moments(blob)
        center = np.array([m['m10'], m['m01']])/m['m00']
        if np.linalg.norm(center-previous) > 3.1*size:
            return None
        patch = hsv[y:y+h, x:x+w]
        strong = cv2.inRange(patch, (self.hue-15, self.sat, 50), (self.hue+15, 255, 255))
        if cv2.countNonZero(strong) < .045*size**2:
            return None
        span = np.clip(min(w, h)*.76, .42*size, .92*size)
        best = None
        for angle in (0., .36, -.36):
            a, b = np.cos(angle), np.sin(angle)
            ray = np.array([[a, -b], [b, a]]) @ axis
            shaft = self._shaft(hsv, center, ray, size, span)
            if shaft and shaft[0] @ axis > .75 and shaft[1] >= 1.6:
                if best is None or shaft[1] > best[1]:
                    best = shaft
        if best is None:
            return None
        self.warning_ok = True
        return center, size, span, *best, True

    def _blurred(self, hsv, now):
        candidates = []
        if (self.anchor is not None and 0 < now-self.confirmed <= .32
                and 0 < now-self.last[0] <= .15):
            # Vệt xanh nhòe khi lia. Bắt buộc thấy cả thân theo trục vừa đo.
            _, size, width, axis = self.anchor
            faint = cv2.inRange(hsv, (self.hue-15, int(self.sat*.5), 50), (self.hue+15, 255, 255))
            faint = cv2.morphologyEx(faint, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            for contour in cv2.findContours(faint, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
                if cv2.contourArea(contour) < .35*size*width:
                    continue
                points = contour[:, 0].astype(float)
                u = points @ axis
                v = points @ np.array([-axis[1], axis[0]])
                if not (.45*size < np.ptp(u) < 1.35*size and .55*width < np.ptp(v) < 2.4*width):
                    continue
                pt, (a, b), angle = cv2.minAreaRect(contour)
                center = np.array(pt)
                if np.linalg.norm(center-self.last[1]) > 2.55*size:
                    continue
                # Khi lia, trục đo trên vệt mới chính xác hơn trục cũ nếu
                # vẫn còn lõi màu đậm và chiều dài nắp gần như không đổi.
                x, y = map(round, pt)
                if (self.backlit and .8*size < max(a, b) < 1.2*size and 1.6*min(a, b) < max(a, b)
                        and 0 <= y < hsv.shape[0] and 0 <= x < hsv.shape[1]
                        and abs(int(hsv[y, x, 0])-self.hue) <= 15 and hsv[y, x, 1] >= self.sat):
                    theta = np.deg2rad(angle + (90 if b > a else 0))
                    ray = np.array([np.cos(theta), np.sin(theta)])
                    if abs(ray @ axis) > .94:
                        shaft = self._shaft(hsv, center, ray, max(a, b), min(a, b))
                        if shaft and shaft[1] >= 1.65 and shaft[0] @ axis > .9:
                            candidates.append((center, max(a, b), min(a, b), *shaft, True))
                            continue
                # Nắp sát mép có thể bị cắt ngắn.
                center += axis*(np.ptp(u)-size)*.5
                span = max(width, np.ptp(v))
                shaft = self._shaft(hsv, center, axis, size, span)
                if shaft is None:
                    # Thử dịch dọc trục khi mép nắp bị nhòe.
                    center += .10*size*axis
                    shaft = self._shaft(hsv, center, axis, size, span)
                if shaft and shaft[1] >= 1.38 and shaft[0] @ axis > .9:
                    candidates.append((center, size, span, *shaft, True))
        if not candidates:
            return self._covered(hsv, now)
        if len(candidates) != 1 or self._covered(hsv, now, candidates[0][0]) is not None:
            self.body_ref = None
            return None
        return candidates[0]

    def _hand_box(self, frame, now, center, size, width, axis, end):
        """Giữ chiều dài đã đo khi tay che thân. Không kéo dài mặt nạ qua tay."""
        if (self.conflict is not None or self.profile is None or abs(self.cap_delta) < 20
                or (self.other_tip_at is not None and now-self.other_tip_at < .3)):
            self.hand_pose = None
            return None
        if (not self.bridged and end >= 2.1 and .2*self.length < size < .48*self.length
                and np.ptp(self.profile) >= 24 and 2.1*width < size < 4.1*width):
            self.hand_pose = now, now, center+end*size*axis, axis, size, width, end
            return None
        if self.hand_pose is None:
            return None
        origin, stamp, tail, direction, ref, span, extent = self.hand_pose
        if (not 0 < now-stamp < .22 or now-origin > 1.6 or axis @ direction < .86
                or not .75*ref < size < 1.3*ref or np.linalg.norm(tail-center-extent*ref*axis) > 1.3*ref):
            return None
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        if (not hand_over_body(hsv, center, axis, ref)
                or self._blue_tail(hsv, center, axis, ref, span, 46)):
            return None
        self.hand_pose = origin, now, center+extent*ref*axis, axis, ref, span, extent
        return self._outline(frame, center, axis, ref, span, extent)

    def _hand_body(self, frame, now):
        if self.hand_pose is None:
            return None
        origin, stamp, tail, direction, size, width, end = self.hand_pose
        if (not 0 < now-stamp <= .38 or now-origin > 5 or self.conflict is not None
                or (self.other_tip_at is not None and now-self.other_tip_at < .3)):
            self.hand_pose = None
            return None
        found = exposed_shaft(frame, tail, direction, size, width, now-stamp)
        if found is None:
            return None
        tip, axis, start = found
        center = tip - end*size*axis
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        if self._blue_at_tip(hsv, tip, width) or self._blue_tail(hsv, center, axis, size, width, 46):
            self.hand_pose = self.body_ref = None
            return None
        mask = np.zeros(frame.shape[:2], np.uint8)
        cv2.line(mask, np.rint(start).astype(int), np.rint(tip).astype(int), 1, max(1, int(.6*width)))
        mask[hsv[..., 1] > 42] = 0
        if not mask.any() or abs(cv2.mean(hsv, mask)[2]-self.value) > 58:
            return None
        self.hand_pose = origin, now, tip, axis, size, width, end
        self.body_hit = now
        return self._outline(frame, center, axis, size, width, end), mask.view(bool)

    @staticmethod
    def _outline(frame, center, axis, size, width, end):
        normal = np.array([-axis[1], axis[0]])
        corners = [center + a*axis*size + b*normal*width for a in (-.54, end+.04) for b in (-.54, .54)]
        x, y, w, h = cv2.boundingRect(np.rint(corners).astype(np.int32))
        return max(0, x), max(0, y), min(frame.shape[1], x+w), min(frame.shape[0], y+h)

    def update(self, frame, now, fresh, blocked):
        evidence = []
        last = self.last
        if (fresh and not blocked and self.model_hint is not None
                and self.profile is not None and abs(self.dim_delta) < 20):
            frame, self.exposure = compensate_dimming(frame, self.exposure)
        hit = self._track(frame, now, fresh, blocked, evidence)
        guided = bool(evidence) and self.model_hint is not None
        if blocked:
            self.blocked_anchor = self.confirmed
            self.assist = None
        elif fresh:
            extra = support(self, frame, now, hit, self.assist, *evidence[0]) if guided else None
            if (extra is None and guided and self.assist is not None and self.conflict is None
                    and 0 < now-self.assist[0] < .19):
                # Chỉ lưu vị trí để tìm tiếp, tuyệt đối không vẽ lại ô đã mất.
                extra = (*self.assist[:-1], None)
            self.assist = extra
        if self.assist is not None and self.assist[-1] is not None and 0 <= now-self.assist[0] < .09:
            hit = self.assist[-1]
        # Khi đổi cách đo, dùng tâm và hướng vừa xác nhận để so ảnh mới.
        # Không phát lại ô cũ, không chuyển bằng chứng qua lần bị chặn.
        prior = self.recovery if self.recovery and self.recovery.hit else self.adaptive
        if fresh and guided and self.backlit and self.recovery is not None and self.recovery.hit:
            self.rescue = self.recovery
        if blocked or hit is not None:
            self.recovery = None
        elif fresh:
            self.recovery = recover(self, now, *evidence[0]) if guided else None
        if self.recovery is not None and 0 <= now-self.recovery.time < .09:
            hit = self.recovery.hit
        if blocked or hit is not None:
            self.rescue = None
        elif fresh:
            self.rescue = (recover(self, now, *evidence[0], backlit=True)
                           if evidence and self.backlit and self.signature is not None else None)
        if self.rescue is not None and 0 <= now-self.rescue.time < .09:
            hit = self.rescue.hit
        if blocked or hit is not None:
            self.adaptive = None
        elif fresh:
            self.adaptive = (follow(self, now, evidence[0][0], prior, last)
                             if guided and self.profile is not None and abs(self.dim_delta) < 20 else None)
        if self.adaptive is not None and 0 <= now-self.adaptive.time < .09:
            return self.adaptive.hit
        return hit

    def _track(self, frame, now, fresh, blocked, evidence):
        if blocked:
            self.hand_pose = None
            self.tip_since = None
            self.contrast_sample = None
            self.far_ready = False
            self.after_block = True
            self.body_ref = self.body_hit = None
            self.warning_ok = False
            self.anchor = self.pending = self.last = self.hit = None
            return None
        if not fresh:
            if self.tip_since is not None and not 0 <= now-self.tip_since < .12:
                return None
            if self.body_hit is not None:
                return self.hit if 0 <= now-self.body_hit < .09 else None
            return (self.hit if self.last and 0 <= now-self.last[0] < .12
                    and now-self.confirmed < (1.6 if self.bridged else .25) else None)
        self.body_hit = None
        self.warning_ok = False
        self.bridged = False
        if self.first_image is None:
            self.first_image = now
        resume, self.after_block = self.after_block, False
        if self.tip_since is not None and now-self.tip_since >= .28:
            self.tip_since = None
        p = self._locate(frame, now, evidence)
        self.hit = None
        if p is None:
            self.contrast_sample = None
            self.anchor = self.pending = self.last = None
            self.hit = self._hand_body(frame, now)
            if self.hit is not None:
                return self.hit
            if self.conflict is None and self.body_ref is not None and 0 < now-self.body_ref[0] <= .58:
                self.hit = self._visible_body(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), now)
                self.warning_ok = self.hit is not None
            return self.hit
        center, size, width, axis, end, near = p
        old, self.pending = self.pending, None
        # Khi xoay quanh tay, tâm nắp dịch xa nhưng phần thân gần tay vẫn ở cùng chỗ.
        if (not near and not resume and not self.bridged and self.scale_delta and self.pose is not None
                and self.conflict is None and self.tip_since is None and end >= 1.9
                and .21*self.length < size < .47*self.length and 0 < now-self.confirmed < .15
                and (self.other_tip_at is None or now-self.other_tip_at >= .3)):
            ref, direction, point = self.pose
            delta = center+1.7*size*axis - (point+1.7*ref*direction)
            if (.80*ref < size < 1.25*ref and -.3 < direction @ axis < .88
                    and np.linalg.norm(delta) < .85*size):
                hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
                tone = self._cap_direction(hsv, center, axis, size, width, self.dim_delta, 52)
                near = (tone is not None and tone @ axis > 0 and self._white_neck(hsv, center, axis, size, width)
                        and not self._blue_tail(hsv, center, axis, size, width, 46))
        # Sau một ảnh bị chặn, chỉ nhận ngay nếu ảnh mới tự xác nhận
        # được nắp và cả thân rất gần tư thế đã đo. Không dùng ô cũ.
        if (resume and not near and self.scale_delta and self.pose is not None and self.conflict is None
                and not self.bridged and end >= 1.9 and size >= .2*self.length and 0 < now-self.confirmed < .1):
            ref, direction, point = self.pose
            near = (.85*ref < size < 1.16*ref and direction @ axis > .45
                    and np.linalg.norm(point-center) < .85*ref)
        if not near and not (old and 0 < now-old[0] < .18 and np.linalg.norm(center-old[1]) < size
                             and .65 < size/old[2] < 1.45):
            self.anchor = self.last = None
            self.pending = now, center, size
            return None
        return self._accept(frame, now, center, size, width, axis, end, near)

    def probe_return(self, frame, now):
        """Chỉ dùng trên bản sao. Đòi hỏi cả hai tông nắp và thân trắng độc lập với SAM2."""
        self.last = self.anchor = self.pending = self.model_hint = None
        self.bridged = self.after_block = False
        self.body_hit = self.hit = None
        p = self._locate(frame, now)
        if p is None or self.bridged or self.conflict is not None:
            return None
        center, size, width, axis, end, _ = p
        if end < 1.8:
            return None
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        tone = self._cap_direction(hsv, center, axis, size, width, self.dim_delta, 48)
        if (tone is None or tone @ axis < .9 or not self._white_neck(hsv, center, axis, size, width)
                or any(self._blue_tail(hsv, center, d, size, width, 46) for d in (axis, -axis))):
            return None
        return self._accept(frame, now, *p)

    def _accept(self, frame, now, center, size, width, axis, end, near):
        if self.backlit and 10 <= abs(self.dim_delta) < 20 and now-self.first_image < 1.2:
            if end >= 1.9 and not self.bridged and near:
                self._calibrate_cap(cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), center, axis, size, width, now)
            else:
                self.contrast_sample = None
        if end >= 1.18 and not self.bridged:
            self.conflict = self.covered_conflict = None
            self.tip_since = None
            self.far_ready = end >= 1.65
            self.pose = size, axis, center
            self.cap_seen = self.confirmed = now
            self.anchor = center, size, width, axis
            self.warning_ok = end >= 1.65
            if self.profile is not None and np.ptp(self.profile) >= 24:
                self.body_ref = now, center+1.55*size*axis, axis, size, width
        elif self.bridged and self.body_ref is not None and end >= 1.65 and self.conflict is None:
            # Có đo được thân dài, chỉ dịch vùng tìm. Mốc xác nhận vẫn giữ nguyên.
            _, _, _, ref, span = self.body_ref
            self.body_ref = now, center+1.55*size*axis, axis, ref, span
        if (self.tip_since is None and near and self.last is not None and axis @ self.last[3] > .90
                and now-self.confirmed < .22):
            # Giảm co giãn theo trục, giữ tâm nắp đo được ở ảnh hiện tại.
            if abs(self.cap_delta) >= 20 and end >= 1.18 and self.last[4] >= 1.18:
                # Giới hạn biến động chiều dài dọc thân, không làm trễ tâm nắp.
                length = np.clip(end*size, .87*self.last[4]*self.last[2],
                                 1.13*self.last[4]*self.last[2])
                end = length/(.7*size + .3*self.last[2])
            end = max(end, self.last[4]-.29)
            size = .7*size + .3*self.last[2]
        if (near and self.last is not None and self.scale_delta and not self.bridged
                and 0 < now-self.last[0] < .12 and .15 < axis @ self.last[3] < .98
                and min(end, self.last[4]) >= 1.4 and .74 < size/self.last[2] < 1.30):
            # Ổn định chiều dài dọc bút, không làm trễ góc xoay và tâm nắp.
            previous = (self.last[4]+.58)*self.last[2]
            length = np.clip((end+.58)*size, .92*previous, 1.08*previous)
            end = np.clip(length/size-.58, end-.25, min(end+.32, 2.65))
        self.last = now, center, size, axis, end
        normal = np.array([-axis[1], axis[0]])
        corners = [center + a*axis*size + b*normal*width for a in (-.54, end+.04) for b in (-.54, .54)]
        shape = np.rint(np.array(corners)[[0, 1, 3, 2]]).astype(np.int32)
        mask = np.zeros(frame.shape[:2], np.uint8)
        cv2.fillConvexPoly(mask, shape, 1)
        x, y, w, h = cv2.boundingRect(mask)
        box = self._hand_box(frame, now, center, size, width, axis, end)
        if box is not None:
            roi = mask[y:y+h, x:x+w]
            roi[skin_pixels(cv2.cvtColor(frame[y:y+h, x:x+w], cv2.COLOR_BGR2HSV))] = 0
        self.hit = box or (x, y, x+w, y+h), mask.view(bool)
        return self.hit
