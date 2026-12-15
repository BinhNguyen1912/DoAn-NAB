"""Chức năng: tách vật mảnh theo màu hoặc độ sáng khỏi tay cầm.
Input: ô chọn gốc, ảnh BGR và kết quả hiển thị.
Output: ô và mask của dải liên tục, hoặc ẩn khi chưa đủ bằng chứng.
Lưu ý: đo theo trục vật, kể cả khi xoay ngang, không sửa bộ nhớ SAM2.
"""
from dataclasses import replace

import cv2
import numpy as np


class SlenderTarget:
    @classmethod
    def create(cls, patch, hue=None):
        h, w = patch.shape[:2]
        w, h = sorted((w, h))
        if w < 8 or h < 4 * w:
            return None
        hsv = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
        if hue is not None:
            # Chỉ dùng màu nếu dải cùng màu phủ liên tục dọc ô chọn.
            target = cls(w, h, 0)
            target.hue = hue
            mask = target.threshold(hsv) > 0
            strips = mask if patch.shape[0] == h else mask.T
            ratio = float(np.median(strips.sum(axis=1))) / (h - 1)
            if (np.mean(strips.mean(axis=1) >= 0.35) >= 0.70
                    and 0.045 <= ratio <= 0.20):
                target.ratio = ratio
                # Thân trong và nhãn nhạt dễ làm đứt dải màu. Chỉ hạ độ
                # bão hòa khi mẫu có cả phần nhạt lẫn phần màu đậm.
                delta = cv2.absdiff(hsv[:, :, 0], hue)
                pixels = hsv[(delta <= 13) | (delta >= 167)]
                low, mid, high = np.percentile(pixels[:, 1], [10, 50, 90])
                if low < 45 and mid < 85 and high >= 100:
                    # Chừa biên khi nhãn bị lóa hơn so với lúc chọn.
                    target.min_sat = int(np.clip(low * 0.72, 22, 40))
                    target.minimum = max(80, int(np.median(pixels[:, 2]) * 0.89))
                    # Nắp đậm đôi khi tối hơn hẳn thân trong. Giữ đủ điểm
                    # màu đậm của mẫu để chính nó qua kiểm tra khi nhận lại.
                    strong = pixels[pixels[:, 1] >= 85, 2]
                    needed = int(np.ceil(0.08 * len(pixels)))
                    if len(strong) >= needed:
                        target.minimum = min(target.minimum, int(np.sort(strong)[-needed]))
                    # Lấy sắc độ từ phần đậm, tránh học màu nền qua thân trong.
                    vivid = pixels[pixels[:, 1] >= 85]
                    offset = (vivid[:, 0].astype(int) - hue + 90) % 180 - 90
                    target.core_hue = (hue + int(np.median(offset))) % 180
                    # Thân và nắp có thể khác sắc độ. Chỉ thu hẹp dải
                    # khi màu thân vẫn nằm trong dải mới.
                    body = pixels[pixels[:, 1] < 85, 0].astype(int)
                    distance = np.abs(body - target.core_hue)
                    if np.median(np.minimum(distance, 180 - distance)) <= 8:
                        target.hue = target.core_hue
                        target.radius = 10
                    target.minimum = max(target.minimum, int(np.percentile(strong, 20) * 0.9))
                    target.core_area = len(vivid)
                    if target.minimum < 140:
                        target.min_sat = max(28, target.min_sat)
                    selected = hsv[target.threshold(hsv) > 0]
                    if len(selected):
                        target.body_share = float(np.mean(selected[:, 1] < 85))
                return target
        pixels = hsv[:, :, 2][hsv[:, :, 1] < 40]
        if len(pixels) < 0.35 * h * w:
            return None
        peak = float(np.percentile(pixels, 85))
        if peak < 195:
            return None
        # Lấy dải sáng sát đỉnh của mẫu để loại vệt phản sáng yếu trên nền.
        target = cls(w, h, int(peak * 0.91))
        # Nền da phản sáng vẫn có thể sáng như vật trắng. Học độ bão
        # hòa ở vùng sáng nhất của mẫu, giữ biên cho thay đổi ánh sáng.
        bright = hsv[(hsv[:, :, 2] >= peak * 0.91) & (hsv[:, :, 1] <= 40)]
        target.max_sat = min(40, int(np.median(bright[:, 1])) + 17)
        selected = target.threshold(hsv) > 0
        if np.mean(selected) < 0.14:
            return None
        # Mẫu cố định từ ô chọn. Không học lại từ ô SAM2 khi mất vật.
        target.white_floor = max(target.minimum, int(peak) - 13)
        target.white_share = target._white_fraction(hsv, selected)
        # Hai đầu ô chọn có thể chứa nắp khác màu thân. Lấy mẫu ở
        # giữa bề ngang để hạn chế nền và ngón tay ở cạnh vật.
        upright = patch if patch.shape[0] == h else patch.transpose(1, 0, 2)
        middle = upright[:, w // 3:w - w // 3]
        for end in (middle[:h // 6], middle[-(h // 6):]):
            color = np.median(end.reshape(-1, 3), axis=0)
            # Nắp lóa vẫn xanh hơn thân dù kênh B đã gần bão hòa.
            blue = end[:, :, 0].astype(int) - end[:, :, 2]
            glare = (color[0] - color[2] >= 28 and color[1] - color[2] >= 5
                     and np.mean(blue >= 22) >= 0.70
                     and color[2] < np.median(middle[h//3:2*h//3, :, 2]) - 15)
            if (color.min() >= 95 and 18 <= np.ptp(color) <= 75
                    and (color.max() < peak - 12 or glare) and color[0] > color[2]):
                target.cap_color = color
                break
        return target

    def __init__(self, width, height, threshold):
        self.width, self.height = width, height
        self.minimum = threshold
        self.hue = None
        self.min_sat = 50
        self.max_sat = 40
        self.white_floor = 0
        self.white_share = 0.
        self.cap_color = None
        self.white_verified = False
        self.from_cap = False
        self.sweep_steps = 0
        self.sweeping = False
        self.cap_track = None
        self.cap_age = 0
        self.cap_rescue = False
        self.clear_axis = None
        self.rescue_count = 0
        self.still_sweeps = 0
        self.repeat_image = False
        self.distinct_images = 0
        self.occluded = False
        self.missing_cap = 0
        self.core_area = 0
        self.body_share = 0.
        self.core_hue = None
        self.radius = 13
        self.blur_steps = 0
        self.using_blur = False
        self.ratio = width / height
        self.previous = None
        self.hits = 0
        self.reconfirm_white = False
        # Đếm riêng ảnh thật khớp mẫu, không cộng số lần mô hình gợi ý.
        self.confirmed_frames = 0
        self.seq = None
        self.ambiguous = False
        self.kernel = np.ones((5, 5), np.uint8)
        self.velocity = np.zeros(2)
        self.gaps = 0

    def trace_fields(self):
        """Ghi trạng thái mẫu và lần đo gần nhất để phân biệt mất và chờ xác nhận."""
        return dict(cap_bgr=None if self.cap_color is None else self.cap_color.tolist(),
                    cap_verified=self.white_verified, cap_axis=self.from_cap,
                    slender_confirmed=int(self.confirmed_frames), slender_ambiguous=bool(self.ambiguous),
                    slender_gaps=self.gaps, cap_occluded=bool(self.occluded), cap_sweep=bool(self.sweeping),
                    cap_rescue=self.cap_rescue, repeat_image=bool(self.repeat_image),
                    distinct_images=self.distinct_images)

    def threshold(self, hsv):
        if self.hue is not None:
            delta = cv2.absdiff(hsv[:, :, 0], self.hue)
            radius = self.radius
            # Cho phép thân nhạt bị tối nhẹ giữa các lần phơi sáng.
            # Phần màu đậm vẫn phải đạt ngưỡng gốc trong _has_core.
            floor = int(self.minimum * 0.94) if self.core_area and self.minimum >= 140 else self.minimum
            return (((delta <= radius) | (delta >= 180 - radius)) & (hsv[:, :, 1] >= self.min_sat)
                    & (hsv[:, :, 2] >= max(40, floor))).astype(np.uint8) * 255
        return cv2.inRange(hsv, (0, 0, self.minimum), (179, self.max_sat, 255))

    def _white_fraction(self, hsv, region):
        bright = (hsv[:, :, 1] <= 10) & (hsv[:, :, 2] >= self.white_floor)
        return np.count_nonzero(region & bright) / max(1, np.count_nonzero(region))

    def _cap_matches(self, frame, rect, remember=False):
        """Đối chiếu nắp ở một trong hai đầu, không phụ thuộc góc xoay."""
        corners = cv2.boxPoints(rect)
        edges = corners[1:3] - corners[:2]
        axis = edges[np.argmax(np.linalg.norm(edges, axis=1))]
        near = (self.previous is not None and not self.gaps and self.hits >= 3
                and np.linalg.norm(self.previous + self.velocity - rect[0]) < 0.30 * self.height)
        for sign in (-1, 1):
            points = rect[0] + sign * np.linspace(0.515, 0.705, 12)[:, None] * axis
            x, y = np.rint(points).astype(int).T
            inside = (x >= 0) & (x < frame.shape[1]) & (y >= 0) & (y < frame.shape[0])
            if inside.sum() < 7:
                continue
            pixels = frame[y[inside], x[inside]].astype(float)
            delta = pixels - self.cap_color
            strong = ((np.ptp(delta, axis=1) <= 22)
                      & (np.abs(delta.mean(axis=1)) <= 65)
                      & (pixels[:, 0] - pixels[:, 2] >= 12))
            if not near and strong.sum() < 5:
                continue
            # Nắp bạc màu khi xoay dưới đèn phải còn nổi trên cả hai mép.
            gray = ((np.ptp(pixels, axis=1) <= 29) & (pixels[:, 0] - pixels[:, 2] >= 3)
                    & (pixels[:, 0] >= 125) & (pixels[:, 0] < self.white_floor))
            normal = np.array([-axis[1], axis[0]])
            # Ít nhất một điểm phải sát thân, tránh ghép một mảng xanh rời.
            at_base = np.flatnonzero(inside) < 5
            distinct = strong.sum() >= 5 and strong[at_base].any()
            for side in (-1, 1):
                i, j = np.rint(points[inside] + side * 0.16 * normal).astype(int).T
                ref = frame[j.clip(0, frame.shape[0]-1), i.clip(0, frame.shape[1]-1)]
                # Kiểm từng mép riêng, tránh lấy ranh giới nền xanh làm nắp.
                distinct &= np.count_nonzero(strong & (np.max(np.abs(pixels - ref), axis=1) >= 12)) >= 4
                gray &= pixels[:, 0] - ref[:, 0] > 20
            if distinct or (near and gray.sum() >= 5 and gray[at_base].any()):
                if remember and distinct:
                    width, length = sorted(rect[1])
                    self.clear_axis = (rect[0]+sign*0.61*axis, -sign*axis/length,
                                       width, 0.22*length, 1.11*length)
                return True
        return False

    def _moving_white(self, frame, hsv):
        """Đo lại trên ảnh hiện tại khi thân tối đi, cần xác nhận nắp và độ dày."""
        if self.cap_color is None:
            return None
        match = self._follow_cap(frame, hsv)
        if match is not None or self.ambiguous:
            return match
        if self.cap_track is None and self.clear_axis is not None:
            self.cap_track = self.clear_axis
        match = self._near_cap(frame, hsv)
        if match is not None or self.ambiguous:
            return match
        # Tách đoạn thân ngắn còn rõ trước khi hạ ngưỡng, tránh dính tay.
        match = self._find_dim_body(frame, hsv, 0.86, 5, partial=True)
        if match is None and not self.ambiguous:
            match = self._find_dim_body(frame, hsv, 0.76, 7)
        if match is not None or self.ambiguous or self.previous is None:
            return match
        # Khi quét nhanh có thể chỉ còn một dải mờ sát vị trí cũ.
        return self._find_dim_body(frame, hsv, 0.68, 9, local=True)

    def _near_cap(self, frame, hsv):
        """Tìm nắp nhòe cạnh quỹ đạo đã xác nhận. Không khởi tạo bằng vệt mờ."""
        if (self.cap_track is None or self.previous is None or self.gaps
                or self.hits < 3 or self.rescue_count >= 16):
            return None
        old, direction, width, length, reach = self.cap_track
        normal = np.array([-direction[1], direction[0]])
        predicted = old + self.velocity
        radius = int(0.67*self.height)
        x, y = np.maximum(0, np.rint(predicted).astype(int) - radius)
        crop = frame[y:y+2*radius, x:x+2*radius]
        if not crop.size:
            return None
        # Màu nền lẫn vào khi lia nhanh. Dò tương phản xanh trên vùng nhỏ.
        blue, green, red = cv2.split(crop)
        mask = ((blue >= 137) & (cv2.subtract(blue, red) >= 16)
                & (cv2.subtract(blue, green) >= 9) & (cv2.subtract(blue, red) <= 82)
                & (green.astype(int)-red >= 2))
        mask = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, self.kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE, offset=(int(x), int(y)))
        if len(contours) > 24:
            return None
        options = []
        for c in contours:
            if cv2.contourArea(c) < 0.24*width*length:
                continue
            points = c[:, 0, :]
            along, across = points @ direction, points @ normal
            span, thick = np.ptp(along), np.ptp(across)
            if not (0.48*length <= span <= 1.65*length and 0.48*width <= thick <= 3.6*width):
                continue
            center = direction*(along.min()+along.max())/2 + normal*(across.min()+across.max())/2
            shift = center - old
            if (abs(shift @ direction) > 0.26*self.height
                    or np.linalg.norm(center-predicted) > 0.49*self.height):
                continue
            moving = max(abs(shift @ normal), abs(self.velocity @ normal)) > 0.055*self.height
            if not moving and thick > 1.55*width:
                continue
            u, v = np.rint(center).astype(int)
            color = np.median(frame[max(0,v-2):v+3, max(0,u-2):u+3], axis=(0,1))
            delta = color - self.cap_color
            if np.ptp(delta) > 32 or abs(delta.mean()) > 78 or color[0]-color[2] < 15:
                continue
            # Chỉ chuyển ô khi có bằng chứng ở ảnh hiện tại theo đúng trục cũ.
            distances = np.linspace(span/2 + 2, reach, 19)
            if distances[-1] <= distances[0]:
                continue
            side = max(width, thick)
            grid = (center + distances[:, None, None]*direction
                    + np.array([-3, -1.1, 0, 1.1, 3])[None, :, None]*side*normal)
            i, j = np.rint(grid).astype(int).transpose(2, 0, 1)
            valid = (i >= 0) & (i < frame.shape[1]) & (j >= 0) & (j < frame.shape[0])
            pixels = hsv[j.clip(0, frame.shape[0]-1), i.clip(0, frame.shape[1]-1)]
            white = valid & (pixels[..., 1] <= (50 if moving else 37)) & (pixels[..., 2] >= self.minimum*0.78)
            body = white[:, 2]
            clear = body & ~white[:, 1] & ~white[:, 3]
            cross = body & ((white[:, 0] & white[:, 1]) | (white[:, 3] & white[:, 4]))
            covered = cross.sum() >= 4 and clear.sum() >= 2
            if (body[:6].sum() < 3 or body.sum() < 9
                    or not (covered or (moving and clear.sum() >= 8))):
                continue
            options.append((center, distances, clear, bool(covered)))
        if not options:
            if self.sweep_steps >= 12:
                return None
            match = self._swept_body(frame, predicted, 0.75)
            if (match is None and not self.ambiguous
                    and (self.sweep_steps or np.linalg.norm(self.velocity) > 0.035*self.height)):
                match = self._swept_body(frame, predicted, 0.69)
            return match
        self.ambiguous = len(options) > 1
        if len(options) != 1:
            return None
        center, distances, clear, covered = options[0]
        if not covered and self.sweep_steps >= 12:
            return None
        match = self._project_body(frame, center, width, length, direction, reach, distances, clear, covered)
        if match is not None:
            self.cap_track = (center, direction, width, length, reach)
            self.cap_rescue = self.white_verified = self.from_cap = True
            self.occluded = covered
            self.sweeping = not covered
        return match

    def _swept_body(self, frame, predicted, floor):
        """Khi nắp hòa vào thân, đo dải nhòe có đầu xanh và thân sáng hơn."""
        old, axis, width, length, reach = self.cap_track
        normal = np.array([-axis[1], axis[0]])
        b, g, r = cv2.split(frame)
        bright = ((b >= self.minimum*floor) & (cv2.subtract(r, b) <= 10)
                  & (cv2.subtract(b, g) <= 40) & (cv2.subtract(b, r) <= 40))
        mask = cv2.morphologyEx(bright.astype(np.uint8), cv2.MORPH_OPEN, self.kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        options = []
        for c in contours:
            if cv2.contourArea(c) < self.height*width*0.34:
                continue
            points = c[:, 0, :]
            d, u = points @ axis, points @ normal
            extent = np.ptp(d)
            if not (0.62*reach <= extent <= 1.65*reach and 0.9*width <= np.ptp(u) <= 5*width):
                continue
            # Đo theo lát, tránh kéo tâm sang phía bàn tay ở cuối thân.
            offsets = np.arange(np.floor(u.min()), np.ceil(u.max())+1)
            distances = np.linspace(-0.08, 0.76, 22)*extent
            grid = (d.min()+distances[:, None, None])*axis + offsets[None, :, None]*normal
            x, y = np.rint(grid).astype(int).transpose(2, 0, 1)
            inside = (x >= 0) & (x < frame.shape[1]) & (y >= 0) & (y < frame.shape[0])
            x, y = x.clip(0,frame.shape[1]-1), y.clip(0,frame.shape[0]-1)
            occupied = inside & (mask[y, x] > 0)
            rows = occupied.sum(axis=1) >= width*0.55
            if rows.sum() < 12:
                continue
            centers = (occupied @ offsets)/np.maximum(1, occupied.sum(axis=1))
            lateral = np.median(centers[rows])
            center = (d.min()+0.055*extent)*axis + lateral*normal
            motion = max(abs((center-old) @ normal), abs(self.velocity @ normal))
            if ((motion < self.height*0.04 and not self.sweep_steps) or np.linalg.norm(center-predicted) > self.height*0.55
                    or abs((center-old) @ axis) > 0.34*self.height):
                continue
            mid = np.abs(offsets-lateral) < 0.32*width
            if not mid.any() or not inside[:, mid].all():
                continue
            colors = np.median(frame[y[:, mid], x[:, mid]], axis=1)
            cap, body = colors[:8], colors[10:]
            tint = cap[:, 0]-cap[:, 2]
            if (np.count_nonzero(tint >= 15) < 4 or np.median(cap[:, 0]-cap[:, 1]) < 10
                    or np.median(body[:, 0]) < np.median(cap[:4, 0])+8
                    or np.median(body[:, 0]-body[:, 2]) < -6
                    or np.median(body[:, 0]-body[:, 1]) < 7):
                continue
            options.append(center)
        self.ambiguous = len(options) > 1
        if len(options) != 1:
            return None
        center = options[0]
        distances = np.linspace(length/2, reach, 22)
        xy = np.rint(center + distances[:, None]*axis).astype(int)
        x, y = xy.T
        inside = (x >= 0) & (x < frame.shape[1]) & (y >= 0) & (y < frame.shape[0])
        exposed = inside & (mask[y.clip(0,frame.shape[0]-1), x.clip(0,frame.shape[1]-1)] > 0)
        if exposed.sum() < 10:
            return None
        result = self._project_body(frame, center, width, length, axis, reach,
                                    distances, exposed, False)
        if result is not None:
            self.cap_track = (center, axis, width, length, reach)
            self.sweeping = self.cap_rescue = self.white_verified = self.from_cap = True
        return result

    def _follow_cap(self, frame, hsv):
        """Khi hai thân trắng dính nhau, dò dải hẹp từ nắp theo hai hướng."""
        mask = cv2.inRange(hsv, (86, 24, 135), (122, 110, 255))
        mask[cv2.subtract(frame[:, :, 1], frame[:, :, 2]) < 4] = 0
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self.kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if len(contours) > 32:
            return None
        candidates = []
        for c in contours:
            center, sides, _ = cv2.minAreaRect(c)
            short, long = sorted(sides)
            # Lia ngang làm nắp bè ra. Chỉ mở rộng khi có quỹ đạo gần.
            moving = (self.previous is not None and self.hits >= 3 and not self.gaps and self.sweep_steps < 12
                      and np.linalg.norm(self.previous + self.velocity - center) < self.height*0.85)
            wide = (short > min(self.width*1.65, 0.21*self.height) or long < short*1.25
                    or (moving and short > self.width*1.25 and long < short*1.55))
            if wide and not moving:
                continue
            if not (0.13*self.height <= long <= 0.39*self.height
                    and 0.05*self.height <= short <= (0.29 if moving else 0.21)*self.height
                    and (moving or long >= short*1.25) and cv2.contourArea(c) >= short*long*0.51):
                continue
            x, y = np.rint(center).astype(int)
            color = np.median(frame[max(0, y-2):y+3, max(0, x-2):x+3], axis=(0, 1))
            if (np.ptp(color - self.cap_color) > (35 if moving else 26)
                    or abs(np.mean(color - self.cap_color)) > (96 if wide else 75)):
                continue
            match = self._body_from_cap(frame, hsv, c, center, short, long, wide)
            if match is not None:
                candidates.append((match, wide, self._candidate_track, self._candidate_hidden))
        self.ambiguous = len(candidates) > 1
        if len(candidates) == 1:
            self.from_cap = self.white_verified = True
            match, self.sweeping, self.cap_track, self.occluded = candidates[0]
            return match
        return None

    def _body_from_cap(self, frame, hsv, contour, center, width, length, wide):
        # Lấy mẫu dọc trục và ở hai mép. Vật cắt ngang chỉ được che một
        # phần, không cho một dải trên mặt tuýp rộng thay thế cả thân.
        dx, dy = cv2.fitLine(contour, cv2.DIST_L2, 0, 0.01, 0.01).ravel()[:2]
        span = 88 if wide else 24
        angles = np.arctan2(dy, dx) + np.deg2rad(np.arange(-span, span+1, 4))
        axes = np.column_stack((np.cos(angles), np.sin(angles)))
        axes = np.vstack((axes, -axes))
        normals = np.column_stack((-axes[:, 1], axes[:, 0]))
        distances = length/2 + np.linspace(0.02, 0.82, 33)*self.height
        points = center + axes[:, None, :]*distances[None, :, None]
        offsets = np.array([-1.25, -0.22, 0, 0.22, 1.25, -3.2, 3.2, -0.83, 0.83])*width
        grid = points[:, :, None, :] + normals[:, None, None, :]*offsets[None, None, :, None]
        x, y = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
        valid = (x >= 0) & (x < frame.shape[1]) & (y >= 0) & (y < frame.shape[0])
        pixels = hsv[y.clip(0, frame.shape[0]-1), x.clip(0, frame.shape[1]-1)]
        sat, floor = (48, 0.78) if wide else (36, 0.85)
        white = valid & (pixels[..., 1] <= sat) & (pixels[..., 2] >= self.minimum*floor)
        body = white[:, :, 1:4].sum(axis=2) >= 2
        thin = body & ~white[:, :, 0] & ~white[:, :, 4]
        # Một nhánh sáng vươn xa khỏi trục là vật cắt ngang. Giới hạn
        # số lát bị che, vẫn cần đoạn thân mảnh độc lập với nhánh đó.
        cross = body & ((white[:, :, 0] & white[:, :, 5]) | (white[:, :, 4] & white[:, :, 6]))
        scores = thin.sum(axis=1) + body.sum(axis=1)
        best = scores.argmax()
        if wide and self.cap_track is not None:
            # Nhòe làm nắp gần vuông. Dùng trục gần nhất để loại tia lệch sang tay.
            alignment = axes @ self.cap_track[1]
            best = np.where(alignment > 0.92, scores, -1).argmax()
            if alignment[best] <= 0.92:
                return None
        if scores[(best+len(angles)) % len(axes)] >= 30:
            return None
        if wide:
            # Độ bè do lia chỉ hợp lệ khi tâm dịch ngang hoặc còn vận tốc ngang.
            normal = normals[best]
            shift = abs((center - self.previous) @ normal)
            if max(shift, abs(self.velocity @ normal)) < self.height*0.04 and not self.sweep_steps:
                return None
            if self.cap_track is not None and alignment[best] > 0.96:
                old, direction, thick, span, reach = self.cap_track
                if (np.linalg.norm(center-old) < self.height*0.50 and thin[best, :16].sum() >= 8
                        and body[best, :5].sum() >= 3 and 0.55*span <= length <= 1.6*span):
                    axis = axes[best] + direction
                    axis /= np.linalg.norm(axis)
                    self._candidate_track = (np.asarray(center), axis, thick, span, reach)
                    return self._project_body(frame, center, min(width, thick*1.5), length,
                                              axis, reach, distances, thin[best], False)
        # Dừng ở khoảng trống đầu tiên kéo dài hai lát cắt.
        gaps = np.flatnonzero(~body[best, :-1] & ~body[best, 1:])
        if wide:
            gaps = gaps[gaps >= 2]
        end = int(gaps[0]) if len(gaps) else len(distances)
        complete = (body[best, :4].sum() >= 2 and body[best, :18].sum() >= 15
                    and thin[best].sum() >= 6 and scores[best] >= 30 and end >= 16
                    and thin[best, :end].sum() + 0.5*cross[best, :end].sum() >= 0.48*end)
        if not complete:
            if wide:
                return None
            return self._covered_body(frame, center, width, length, axes, body, thin, cross, distances)
        # Kiểm tra cả hai mép gần nắp, bỏ các lát bị vật ngang che.
        clear = thin[best, :end]
        broad = white[best, :end, 7] & white[best, :end, 8]
        if (clear & broad).sum() > 0.45*clear.sum():
            return None
        side = normals[best]*width*0.5
        start = points[best, 0]
        stop = points[best, end-1]
        polygon = np.rint([start-side, start+side, stop+side, stop-side]).astype(np.int32)
        region = cv2.fillConvexPoly(np.zeros(frame.shape[:2], np.uint8), polygon, 1)
        region &= cv2.inRange(hsv, (0, 0, int(self.minimum*floor)), (179, sat, 255))
        x, y, w, h = cv2.boundingRect(region)
        if not w or not h:
            return None
        self._candidate_track = None if wide else (np.asarray(center), axes[best], width, length, distances[end-1])
        self._candidate_hidden = False
        return (x, y, x+w-1, y+h-1), region.astype(bool)

    def _covered_body(self, frame, center, width, length, axes, body, thin, cross, distances):
        """Nối theo nắp thật và trục đã đo, chỉ khi có vật cắt ngang."""
        if self.cap_track is None:
            return None
        old, direction, thick, span, reach = self.cap_track
        if (np.linalg.norm(center - old) > 0.32*self.height
                or not 0.65*thick <= width <= 1.55*thick or not 0.65*span <= length <= 1.5*span):
            return None
        alignment = axes @ direction
        count = int(np.clip(np.searchsorted(distances, reach)+1, 14, len(distances)))
        # Vẫn cần dải hẹp lộ ra và vật che vươn xa sang bên. Không tự
        # nhận lại bằng nắp đơn lẻ, không học chiều dài từ phần bị che.
        visible = thin[:, :count].sum(axis=1)
        crossing = cross[:, :count].sum(axis=1)
        support = body[:, :count].sum(axis=1)
        valid = ((alignment > 0.94) & (visible >= 2)
                 & ((crossing >= 3) | ((visible >= 5) & (crossing >= 1)))
                 & (support >= 0.45*count) & (body[:, :5].sum(axis=1) >= 2))
        if not valid.any():
            return None
        score = support + visible + 80*alignment
        best = np.where(valid, score, -np.inf).argmax()
        axis = axes[best]
        self._candidate_track = (np.asarray(center), axis, thick, span, reach)
        return self._project_body(frame, center, width, length, axis, reach,
                                  distances, thin[best, :count], True)

    def _project_body(self, frame, center, width, length, axis, reach, distances, exposed, hidden):
        side = np.array([-axis[1], axis[0]])*width*0.5
        start = center + axis*length*0.5
        stop = center + axis*reach
        polygon = np.rint([start-side, start+side, stop+side, stop-side]).astype(np.int32)
        # Chỉ tô phần thân lộ ra, tránh tô vật cắt ngang.
        region = np.zeros(frame.shape[:2], np.uint8)
        for i in np.flatnonzero(exposed & (distances[:len(exposed)] <= reach)):
            p = center + axis*distances[i]
            d = axis*self.height*0.014
            strip = np.rint([p-side-d, p+side-d, p+side+d, p-side+d]).astype(np.int32)
            cv2.fillConvexPoly(region, strip, 1)
        if not region.any():
            return None
        lo = np.maximum(polygon.min(axis=0), 0)
        hi = np.minimum(polygon.max(axis=0), np.array(frame.shape[1::-1])-1)
        self._candidate_hidden = hidden
        return tuple(map(int, (*lo, *hi))), region.astype(bool)

    def _find_dim_body(self, frame, hsv, fraction, kernel_size, partial=False, local=False):
        loose = cv2.inRange(hsv, (0, 0, int(self.minimum * fraction)), (179, 32, 255))
        kernel = np.ones((kernel_size, kernel_size), np.uint8)
        loose = cv2.morphologyEx(loose, cv2.MORPH_OPEN, kernel)
        contours, _ = cv2.findContours(loose, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        candidates = []
        predicted = None if self.previous is None else self.previous + self.velocity
        for c in contours:
            if cv2.contourArea(c) < self.height * 3:
                continue
            rect = cv2.minAreaRect(c)
            short, long = sorted(rect[1])
            if not ((0.42 if partial else 0.5) * self.height <= long <= 1.35 * self.height
                    and 0.06 * long <= short <= 0.35 * long
                    and cv2.contourArea(c) >= 0.48 * short * long
                    and not self._wide_surface(hsv, c)):
                continue
            near = (predicted is not None and self.hits >= 3 and not self.gaps
                    and np.linalg.norm(predicted - rect[0]) <= 0.48 * self.height)
            if local and (predicted is None or np.linalg.norm(predicted - rect[0]) > 0.48 * self.height):
                continue
            # Dải ngắn và bè xa quỹ đạo dễ là phần tay bị lóa.
            if not near and short > (0.22 if long < 0.60*self.height else 0.26)*long:
                continue
            cap = self._cap_matches(frame, rect)
            if partial and (not cap or short > 0.23 * long):
                continue
            if not cap:
                # Không nhận lại bằng thân mờ. Chỉ nối vài khung gần quỹ đạo
                # khi có chuyển động và độ sáng giảm do nhòe.
                if (not near or self.blur_steps >= 5 or self.white_share >= 0.60
                        or np.linalg.norm(predicted - rect[0]) > 0.32 * self.height
                        or np.linalg.norm(self.velocity) < 0.03 * self.height
                        or long < 0.60 * self.height or short > long * 0.28):
                    continue
                x, y, w, h = cv2.boundingRect(c)
                patch = np.zeros((h, w), np.uint8)
                cv2.drawContours(patch, [c], -1, 1, cv2.FILLED, offset=(-x, -y))
                pixels = frame[y:y+h, x:x+w][patch > 0]
                if np.median(pixels[:, 0].astype(float) - pixels[:, 1]) < 6:
                    continue
            candidates.append((cap, c))
        if len(candidates) != 1:
            self.ambiguous = len(candidates) > 1
            return None
        cap, candidate = candidates[0]
        x, y, w, h = cv2.boundingRect(candidate)
        clean = cv2.drawContours(np.zeros_like(loose), [candidate], -1, 1, cv2.FILLED)
        self.white_verified = cap
        self.using_blur = not cap
        return (x, y, x+w-1, y+h-1), (clean > 0) & (loose > 0)

    @staticmethod
    def _wide_surface(hsv, contour):
        """Vệt sáng trên vật rộng còn nền sáng chạy dọc bên ngoài một mép."""
        rect = cv2.minAreaRect(contour)
        length = max(rect[1])
        if length < 1:
            return True
        corners = cv2.boxPoints(rect)
        edges = corners[1:3] - corners[:2]
        axis = edges[np.argmax(np.linalg.norm(edges, axis=1))] / length
        normal = np.array([-axis[1], axis[0]])
        points = rect[0] + np.linspace(-0.4, 0.4, 35)[:, None] * length * axis
        def sample(offset):
            x, y = np.rint(points + offset * normal * length).astype(int).T
            inside = (x >= 0) & (x < hsv.shape[1]) & (y >= 0) & (y < hsv.shape[0])
            samples = hsv[y[inside], x[inside]].astype(float)
            # Kênh tối nhất trong BGR, kể cả phần nhãn hơi ngả màu.
            return samples[:, 2] * (1 - samples[:, 1] / 255)

        for side in (-1, 1):
            near = sample(side * 0.115)
            if np.count_nonzero(near > 180) <= 0.70 * len(points):
                continue
            # Nếu nền sáng đều còn kéo dài ra xa thì có thể chỉ là tường.
            far = sample(side * 0.38)
            if len(far) < 12 or abs(np.median(near) - np.median(far)) > 16:
                return True
        return False

    def _white_parts(self, contours, hsv):
        """Ghép hai đoạn thẳng bị vật có màu cắt ngang, giữ riêng mask gốc."""
        parts = []
        for c in contours:
            area = cv2.contourArea(c)
            if area < self.height:
                continue
            rect = cv2.minAreaRect(c)
            width, length = sorted(rect[1])
            if (width < 4 or length < 1.7 * width or area < 0.56 * width * length
                    or length < 0.10 * self.height):
                continue
            corners = cv2.boxPoints(rect)
            edges = corners[1:3] - corners[:2]
            axis = edges[np.argmax(np.linalg.norm(edges, axis=1))] / length
            parts.append((c, np.array(rect[0]), axis, width, length))
        # Giới hạn chi phí trên nền nhiều vệt sáng.
        if len(parts) > 16:
            return [(p[0], None) for p in parts]
        pairs = []
        for i, (_, center, axis, width, length) in enumerate(parts):
            for j in range(i):
                _, other, direction, thick, span = parts[j]
                delta = other - center
                along = float(delta @ axis)
                gap = abs(along) - (length + span) / 2
                total = length + span + gap
                if (abs(axis @ direction) < 0.96 or min(width, thick) < 0.62 * max(width, thick)
                        or np.linalg.norm(delta - along * axis) > 0.65 * max(width, thick)
                        or not 2 <= gap <= min(2.6 * max(width, thick), total * 0.25)
                        or not 0.50 * self.height <= total <= 1.45 * self.height):
                    continue
                # Cần màu cản giữa hai đầu, tránh nối hai vật riêng trên nền trống.
                mid = center + np.sign(along) * axis * (length + gap) / 2
                x, y = np.rint(mid).astype(int)
                patch = hsv[max(0, y-3):y+4, max(0, x-3):x+4]
                if patch.size and np.median(patch[:, :, 1]) >= 55:
                    pairs.append((i, j))
        used = set()
        joined = []
        for i, j in pairs:
            if any(i in pair or j in pair for pair in pairs if pair != (i, j)):
                continue
            pieces = [parts[i][0], parts[j][0]]
            hull = cv2.convexHull(np.vstack(pieces))
            if self._measure(hull, hsv) is not None:
                joined.append((hull, pieces))
                used.update((i, j))
        return joined + [(p[0], None) for i, p in enumerate(parts) if i not in used]

    def _measure(self, contour, hsv):
        # Đo độ dày trên các lát cắt vuông góc trục dài, không dùng
        # chiều rộng ô song song màn hình để loại một vật đang xoay.
        center, (w, h), angle = cv2.minAreaRect(contour)
        if w > h:
            w, h, angle = h, w, angle + 90
        max_scale = 1.8 if self.hue is not None else 1.45
        if not (0.47 * self.height <= h <= max_scale * self.height and 4 <= w <= 0.45 * h):
            return None
        rows, cols = round(h) + 1, round(w) + 1
        matrix = cv2.getRotationMatrix2D(center, angle, 1.)
        matrix[:, 2] += np.array([w / 2, h / 2]) - center
        local = np.zeros((rows, cols), np.uint8)
        points = cv2.transform(contour.astype(np.float32), matrix)
        cv2.drawContours(local, [np.rint(points).astype(np.int32)], -1, 1, cv2.FILLED)
        widths = local.sum(axis=1)
        thick = float(np.median(widths))
        if not 0.045 * h <= thick <= 0.20 * h or thick > self.width * 1.6:
            return None
        # Một thanh khác cùng màu vẫn có thể qua ngưỡng chung của vật mảnh.
        if self.hue is not None and not 0.55 <= (thick / h) / self.ratio <= 1.65:
            return None
        valid = np.flatnonzero((widths >= thick * 0.55) & (widths <= thick * 1.6))
        if len(valid) < rows * 0.70:
            return None
        mid = (local.argmax(1) + cols - 1 - local[:, ::-1].argmax(1)) / 2
        inv = cv2.invertAffineTransform(matrix)
        xy = np.column_stack((mid[valid], valid)) @ inv[:, :2].T + inv[:, 2]
        side = (thick * 0.8 + 3) * inv[:, 0]

        def brightness(coords):
            x, y = np.rint(coords).astype(int).T
            samples = hsv[y.clip(0, hsv.shape[0] - 1), x.clip(0, hsv.shape[1] - 1)]
            if self.hue is not None:
                return self.threshold(samples[:, None, :]).ravel()
            return samples[:, 2]

        contrast = brightness(xy).astype(float) - np.minimum(brightness(xy + side), brightness(xy - side))
        if np.median(contrast) < 35:
            return None
        # Đệm hai đầu như nhau vì chiều trục có thể đảo khi vật xoay.
        margin = np.abs(inv[:, 0]) * thick * 0.65 + np.abs(inv[:, 1]) * h * 0.03
        lo = np.maximum(0, np.floor(xy.min(0) - margin)).astype(int)
        hi = np.minimum(np.array(hsv.shape[1::-1]) - 1, np.ceil(xy.max(0) + margin)).astype(int)
        box = tuple(map(int, (*lo, *hi)))
        return box, (lo + hi) / 2, thick / h

    def _has_core(self, crop, region, blurred=False):
        # So cả vùng màu đậm, không chỉ phần viền vô tình trùng màu.
        delta = cv2.absdiff(crop[:, :, 0], self.core_hue)
        vivid = region & (crop[:, :, 1] >= 85) & (crop[:, :, 2] >= self.minimum)
        count = np.count_nonzero(vivid & ((delta <= 7) | (delta >= 173)))
        if not blurred:
            # Vật cùng màu nhưng đặc một màu không có phần thân nhạt của mẫu.
            matched = region & (self.threshold(crop) > 0)
            body = np.count_nonzero(matched & (crop[:, :, 1] < 85))
            # So tỷ lệ trên phần màu đã khớp để nền lọt vào ô không
            # làm sai mẫu. Chừa biên cho thay đổi ánh sáng khi xoay.
            share = body / max(1, np.count_nonzero(matched))
            if (body < 0.09 * region.sum() or share < self.body_share * 0.4
                    or abs(share - self.body_share) > 0.45):
                return False
        return count >= max(0.20 * self.core_area, 0.55 * vivid.sum(), 0.08 * region.sum())

    def detect(self, frame, hint=None):
        self.occluded = False
        self.white_verified = False
        self.from_cap = False
        self.sweeping = False
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        mask = self.threshold(hsv)
        if self.min_sat < 50:
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, self.kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self.kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        matches = []
        blurred = []
        self.using_blur = False
        predicted = None if self.previous is None else self.previous + self.velocity
        candidates = (self._white_parts(contours, hsv) if self.hue is None
                      else [(c, None) for c in contours])
        for contour, pieces in candidates:
            if cv2.contourArea(contour) < self.height * 2:
                continue
            measure = self._measure(contour, hsv)
            if measure is None:
                # Vệt nhòe ngắn chỉ được nối từ quỹ đạo đã xác nhận.
                if not self.core_area or self.hits < 3 or self.gaps:
                    continue
                if self.blur_steps >= 10:
                    continue
                center, sides, _ = cv2.minAreaRect(contour)
                short, long = sorted(sides)
                # Video có thể lặp ảnh, làm vận tốc lọc giảm đột ngột.
                # Kiểm cả bước dịch hiện tại, nhưng không dùng thay đổi
                # chiều dài do nhòe làm bằng chứng vật đang di chuyển ngang.
                displacement = np.asarray(center) - self.previous
                corners = cv2.boxPoints(cv2.minAreaRect(contour))
                edges = corners[1:3] - corners[:2]
                normal = edges[np.argmin(np.linalg.norm(edges, axis=1))]
                sideways = abs(displacement @ normal) / max(1., short)
                if (np.linalg.norm(self.velocity) < self.height * 0.025
                        and sideways < self.height * 0.065):
                    continue
                if not (0.28 * self.height <= long <= self.height
                        and 0.10 * long <= short <= 0.60 * long
                        and np.linalg.norm(predicted - center) < 0.48 * self.height):
                    continue
            else:
                box, center, ratio = measure
            has_cap = False
            if self.white_share >= 0.60 or self.cap_color is not None:
                # Tuýp có chữ và bút trắng đều có thể tạo ra một dải sáng.
                # So toàn bộ phần nhìn thấy, bỏ vùng bị vật khác che.
                u, v, w, h = cv2.boundingRect(contour)
                region = np.zeros((h, w), np.uint8)
                cv2.drawContours(region, pieces or [contour], -1, 1, cv2.FILLED, offset=(-u, -v))
                selected = (region > 0) & (mask[v:v+h, u:u+w] > 0)
                share = self._white_fraction(hsv[v:v+h, u:u+w], selected)
                near = (predicted is not None and self.hits >= 3 and not self.gaps
                        and np.linalg.norm(center - predicted) < 0.30 * self.height)
                has_cap = self.cap_color is not None and self._cap_matches(frame, cv2.minAreaRect(contour))
                # Không khởi động lại bằng một thanh trắng thiếu nắp, dù
                # SAM2 đang gợi ý chính thanh đó. Giới hạn lúc bị che ngắn.
                if self.cap_color is not None and not has_cap and (not near or self.missing_cap >= 3):
                    continue
                if ((not has_cap and share < self.white_share * (0.40 if near else 0.55))
                        or self._wide_surface(hsv, contour)):
                    continue
            if self.core_area:
                # Nền nhạt cùng tông không đủ để nhận lại vật.
                u, v, w, h = cv2.boundingRect(contour)
                region = np.zeros((h, w), np.uint8)
                cv2.drawContours(region, [contour], -1, 1, cv2.FILLED, offset=(-u, -v))
                crop = hsv[v:v+h, u:u+w]
                if not self._has_core(crop, region > 0, blurred=measure is None):
                    continue
                if measure is None:
                    blurred.append((0., (u, v, u + w - 1, v + h - 1), [contour], False))
                    continue
            # Ưu tiên quỹ đạo đã xác nhận. Ô AI quá rộng có thể chứa cả hai vật.
            score = -abs(ratio - self.ratio) * 1.5
            if predicted is not None:
                score -= min(2., np.linalg.norm(center - predicted) / self.height)
            if hint is not None and not ((self.white_share >= 0.60 or self.cap_color is not None) and self.hits < 3):
                x, y, r, b = hint
                if x < center[0] < r and y < center[1] < b and min(r - x, b - y) < self.width * 2:
                    score += 0.32
                elif (self.core_area and predicted is not None and self.hits >= 3
                      and 0 < min(r - x, b - y) < self.width * 2
                      and np.linalg.norm(predicted - center) > self.height * 0.35):
                    # Mâu thuẫn cả với ô mô hình đã kiểm và quỹ đạo cũ.
                    continue
            matches.append((score, box, pieces or [contour], has_cap))
        if not matches and blurred:
            matches = blurred
            self.using_blur = True
        if self.cap_track is not None and matches:
            # Dải ngang có thể trùng màu nắp ở mép. Kiểm nắp cũ khi
            # trục đổi đột ngột, vẫn cho phép xoay nếu nắp cũng xoay.
            direction = self.cap_track[1]
            if any((abs(direction[0]) > abs(direction[1])) != (r-x > b-y)
                   for _, (x, y, r, b), _, _ in matches):
                tracked = self._follow_cap(frame, hsv)
                if tracked is not None or self.ambiguous:
                    return tracked
                matches = [item for item in matches if item[3]]
        if self.cap_color is not None and any(item[3] for item in matches):
            matches = [item for item in matches if item[3]]
        elif self.cap_color is not None and matches:
            # Vật trắng sát quỹ đạo không được che mất bút tối hơn có đúng nắp.
            alternative = self._moving_white(frame, hsv)
            if self.ambiguous or self.white_verified:
                return alternative
            self.using_blur = False
        matches.sort(key=lambda item: item[0], reverse=True)
        self.ambiguous = len(matches) > 1 and matches[0][0] - matches[1][0] < 0.20
        if not matches:
            return self._moving_white(frame, hsv)
        if self.ambiguous:
            return None
        _, box, pieces, self.white_verified = matches[0]
        x, y, r, b = box
        clean = np.zeros_like(mask)
        cv2.drawContours(clean, pieces, -1, 1, cv2.FILLED)
        if self.hue is None:
            clean[mask == 0] = 0
        clean[:y] = clean[b + 1:] = 0
        clean[:, :x] = clean[:, r + 1:] = 0
        return box, clean.astype(bool)

    def _same_cap(self, frame):
        """Giữ trục qua đoạn thiếu thân chỉ khi nắp vẫn hiện ngay sát mốc cũ."""
        if self.cap_track is None or self.cap_color is None:
            return False
        center, axis, width, length, _ = self.cap_track
        normal = np.array([-axis[1], axis[0]])
        # Nắp có thể dịch ngang vài bề rộng trong lúc thân bị che.
        # Chỉ giữ mốc cũ, không dời ô theo mẫu dò dự phòng này.
        offsets = np.linspace(-1, 1, 21)*min(2.6*width, 0.22*self.height)
        points = center + np.linspace(-0.28, 0.28, 9)[:, None]*length*axis
        lateral = offsets[:, None] + np.array([-1.25, 0, 1.25])*width
        samples = points[None, :, None, :] + lateral[:, None, :, None]*normal
        x, y = np.rint(samples).astype(int).transpose(3, 0, 1, 2)
        valid = (x >= 0) & (y >= 0) & (x < frame.shape[1]) & (y < frame.shape[0])
        x, y = x[valid.all(axis=(1, 2))], y[valid.all(axis=(1, 2))]
        pixels = frame[y, x].astype(float)
        middle = pixels[:, :, 1]
        delta = middle - self.cap_color
        contrast = np.abs(pixels[:, :, [0, 2]] - middle[:, :, None]).max(axis=3).min(axis=2)
        same = ((np.ptp(delta, axis=2) <= 26) & (np.abs(delta.mean(axis=2)) <= 70)
                & (middle[:, :, 0]-middle[:, :, 2] >= 18) & (contrast >= 12))
        return np.any(same.sum(axis=1) >= 5)

    def refine(self, frame, seq, result, blocked, face_pause=False):
        if blocked or self.seq != seq:
            self.seq = seq
            self.cap_rescue = False
            if blocked:
                self.white_verified = self.from_cap = self.ambiguous = False
                self.occluded = self.sweeping = False
                if not face_pause:
                    self.cap_track = None
            self.match = None if blocked else self.detect(frame, result.bbox)
            # Một vài ảnh nhòe liên tiếp có thể trùng vị trí. Không dùng
            # vận tốc quá khứ để xác nhận vật bè đứng yên vô thời hạn.
            if self.sweeping and self.match is not None and self.previous is not None:
                x, y, r, b = self.match[0]
                shift = np.linalg.norm(self.previous - [(x+r)/2, (y+b)/2])
                self.still_sweeps = self.still_sweeps + 1 if shift < self.height*0.025 else 0
                if self.still_sweeps >= 4:
                    self.match = self.cap_track = None
                    self.sweeping = self.cap_rescue = self.white_verified = self.from_cap = False
            else:
                self.still_sweeps = 0
            self.rescue_count = self.rescue_count + 1 if self.cap_rescue else 0
            self.cap_age = 0 if self.from_cap else self.cap_age + 1
            if self.cap_age > 14 or (self.match is None and not self._same_cap(frame)):
                self.cap_track = None
            self.sweep_steps = self.sweep_steps + 1 if not blocked and self.sweeping else 0
            if self.cap_color is not None:
                self.missing_cap = self.missing_cap + 1 if self.match is not None and not self.white_verified else 0
            self.blur_steps = self.blur_steps + 1 if self.match is not None and self.using_blur else 0
            if self.match is None:
                self.hits = 0
                if self.white_share >= 0.60 or self.cap_color is not None:
                    self.reconfirm_white = True
                self.confirmed_frames = 0
                self.gaps += 1
                if blocked or self.gaps >= 3:
                    self.previous = None
                    self.velocity.fill(0)
            else:
                x, y, r, b = self.match[0]
                center = np.array([(x + r) / 2, (y + b) / 2])
                if self.previous is None or np.linalg.norm(center - self.previous) > self.height * 0.55:
                    if self.previous is not None and (self.white_share >= 0.60 or self.cap_color is not None):
                        self.reconfirm_white = True
                    self.hits = 0
                    self.confirmed_frames = 0
                    self.velocity.fill(0)
                else:
                    self.velocity = 0.5 * self.velocity + 0.5 * (center - self.previous) / (1 + self.gaps)
                self.gaps = 0
                self.hits += 1
                if self.hits < 3 and not self.occluded:
                    self.cap_track = None
                if (self.core_area or self.white_verified) and not self.using_blur:
                    self.confirmed_frames += 1
                else:
                    self.confirmed_frames = 0
                self.previous = center
            self.clear_axis = None
            if (self.hits >= 3 and self.white_verified and not self.from_cap
                    and self.cap_color is not None and self.match is not None):
                contour = cv2.findNonZero(self.match[1].astype(np.uint8))
                if contour is not None:
                    rect = cv2.minAreaRect(contour)
                    if max(rect[1]) >= self.height*0.5 and min(rect[1]) >= 5:
                        self._cap_matches(frame, rect, remember=True)
        if self.match is not None:
            box, mask = self.match
            x, y, r, b = box
            l0, t0, r0, b0 = result.bbox
            supported = l0 < (x + r) / 2 < r0 and t0 < (y + b) / 2 < b0
            if supported and self.hue is not None:
                supported = result.mask is not None and np.mean(result.mask[mask] > 0) >= 0.25
            # SAM2 có thể đã chuyển sang vật trắng thứ hai. Sau khi mất
            # hoặc nhảy xa phải xác nhận bằng ba ảnh độc lập.
            if supported and not self.reconfirm_white:
                # Đã có cả mask và hình học xác nhận, giữ mốc cho bước tiếp
                # theo nếu AI nhảy sang vật khác. Mất dấu vẫn xóa số lần khớp.
                self.hits = max(self.hits, 3)
            if self.hits >= 3:
                self.reconfirm_white = False
                if self.using_blur:
                    return replace(result, bbox=box, mask=mask), "slender_blur"
                return replace(result, bbox=box, mask=mask), "slender_refine" if supported else "slender_return"
        elif (not blocked and not self.ambiguous and not self.reconfirm_white and result.mask is not None
              and self.previous is not None and self.gaps <= 2):
            # Chỉ nối khoảng trống ngắn ngay cạnh mốc cũ, không tự nhận lại vật.
            x, y, r, b = result.bbox
            center = np.array([(x + r) / 2, (y + b) / 2])
            if (np.linalg.norm(center - self.previous) < self.height * 0.45
                    and 0 < min(r - x, b - y) <= self.width * 1.65
                    and 0.5 * self.height <= max(r - x, b - y) <= 1.35 * self.height
                    and np.count_nonzero(result.mask) < self.width * self.height * 1.3):
                roi = frame[y:b, x:r]
                support = result.mask[y:b, x:r].astype(bool)
                crop = cv2.cvtColor(roi, cv2.COLOR_BGR2HSV)
                matched = self.threshold(crop)
                if self.core_area and not self._has_core(crop, support):
                    return replace(result, bbox=(0, 0, 0, 0), mask=None), "slender_missing"
                if support.any() and np.mean(matched[support] > 0) >= 0.35:
                    if self.hue is not None:
                        # Đo cả phần màu trong mask dự phòng để không nối sang
                        # vật mỏng hơn ngay tại vị trí cũ.
                        points = cv2.findNonZero((matched > 0).astype(np.uint8) * support)
                        short, long = sorted(cv2.minAreaRect(points)[1])
                        if not 0.55 <= (short + 1) / max(1, long) / self.ratio <= 1.65:
                            return replace(result, bbox=(0, 0, 0, 0), mask=None), "slender_missing"
                    return result, "slender_model"
        return replace(result, bbox=(0, 0, 0, 0), mask=None), "slender_missing"
