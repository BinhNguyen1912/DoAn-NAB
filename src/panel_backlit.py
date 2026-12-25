"""Chức năng: tìm lại điều khiển ngược sáng từ nút đỏ và LCD khi ô chọn lệch.
Input: vùng chọn ban đầu, ảnh BGR mới và thời gian đơn điệu.
Output: ô hiển thị đã đối chiếu hoặc None.
Lưu ý: không thay đổi mẫu SAM2, không sử dụng màu nút đơn lẻ.
"""

from src.panel_shell import ShellMatch, reject_bottom_jump
from src.panel_detail import PanelDetail, PanelFlow
from src.panel_edge import SideView, locate
from src.panel_rotation import rotated_panels
from src.panel_tracker import (
    PanelTracker,
    _features,
    _keyboard,
    _red_key,
    _key_cluster,
    _warm,
)
import cv2
import numpy as np


def _keys(frame, min_neutral=0.55):
    s = cv2.resize(frame, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    b, g, r = cv2.split(s.astype(np.int16))
    mask = ((r - g > 16) & (r - b > 12) & (r - 2 * g + b > 17) & (b > 55)).astype(
        np.uint8
    )
    for c in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        area = cv2.contourArea(c)
        if area < 8:
            continue
        (x, y), (w, h), _ = cv2.minAreaRect(c)
        if min(w, h) < 2 or max(w, h) > 18 or area < 0.42 * w * h:
            continue
        z = round(max(w, h) * 1.7)
        roi = s[
            max(0, int(y) - z) : int(y) + z, max(0, int(x) - z) : int(x) + z
        ].astype(np.int16)
        q = ((roi[:, :, 1] > 95) & (abs(roi[:, :, 2] - roi[:, :, 0]) < 14)).mean()
        if q > min_neutral:
            yield (
                round(2 * x + 0.5),
                round(2 * y + 0.5),
                round(2 * max(w, h)),
                round(float(q), 2),
            )


def _grid():
    # Lấy mẫu LCD, bốn cạnh viền và hai phía ngoài vỏ. Đơn vị là
    # chiều rộng phím đỏ, quét góc theo bước 6 độ cho cả hai chiều.
    angle = np.deg2rad(np.arange(0, 360, 6))
    u = (
        (
            np.stack([np.cos(angle), np.sin(angle)], axis=1)
            * np.arange(2.8, 6.7, 0.35)[:, None, None]
        )
        .reshape(-1, 2)
        .astype(np.float32)
    )
    v = u[:, ::-1] * np.float32([-1, 1])
    points = [(x, y) for x in [-0.21, 0, 0.21] for y in [-0.73, -0.54, -0.35]]
    points += [(x, y) for x in [-0.41, 0.41] for y in [-0.73, -0.54, -0.35]]
    points += [(x, y) for x in [-0.22, 0, 0.22] for y in [-0.97, -0.17]]
    points += [(x, y) for x in [-0.32, 0.32] for y in [-0.05, 0.05]]
    points += [(x, y) for x in [-0.59, 0.59] for y in [-0.73, -0.54, -0.35]]
    return (
        u,
        v,
        u[:, None, :] * np.float32(points)[None, :, 0:1]
        + v[:, None, :] * np.float32(points)[None, :, 1:2],
    )


U, V, GRID = _grid()


def _find(frame, min_neutral=0.55):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    for x, y, size, q in sorted(_keys(frame, min_neutral), key=lambda a: -a[3])[:4]:
        center = np.float32([x, y])
        a = cv2.remap(gray, center + GRID * size, None, cv2.INTER_LINEAR).astype(
            np.float32
        )
        lcd = a[:, :9].mean(1)
        rim = a[:, 9:21].reshape(-1, 4, 3).mean(2)
        score = (
            rim.mean(1) * 0.6
            + rim.min(1) * 0.4
            - lcd
            - 0.32 * a[:, :9].std(1)
            + 0.23 * (rim[:, :2].mean(1) - a[:, 25:].mean(1))
        )
        score -= np.abs(np.linalg.norm(U, axis=1) - 4.25) * 6
        i = score.argmax()
        if score[i] < 28:
            continue
        u = U[i] * size
        v = V[i] * size
        top = center - 0.5 * u - 1.14 * v
        pts = np.float32([top, top + u, top + u + 2.94 * v, top + 2.94 * v])
        mat = cv2.getAffineTransform(pts[:3], np.float32([[0, 0], [40, 0], [40, 120]]))
        p = cv2.warpAffine(frame, mat, (40, 120))
        yield pts, p, center


def _plain_rows(p):
    # Một LCD giống mẫu không đủ khi vùng bàn phím còn trong ảnh nhưng trơn.
    green = p[:, :, 1]
    for strip in (
        green[54:68, 6:34],
        green[58:94, 4:13],
        green[58:94, 27:36],
        green[88:102, 8:30],
    ):
        visible = strip[strip.min(axis=1) > 0]
        if len(visible) >= 8 and visible.std() < 3.5:
            return True
    return False


def _match(panel, ref):
    gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
    return cv2.minMaxLoc(cv2.matchTemplate(gray[50:112], ref, cv2.TM_CCOEFF_NORMED))[1]


def _consistent(p):
    key = p[40:52, 16:24].astype(np.int16)
    b, g, r = cv2.split(key)
    screen = p[15:30, 11:29, 1].mean()
    rim = min(
        p[4:10, 10:30, 1].mean(), p[16:30, 2:6, 1].mean(), p[16:30, 34:38, 1].mean()
    )
    return (
        rim > screen + 14
        and rim > 95
        and _warm(p[8:38, 4:36]) < 8
        and (r - g).mean() > 12
        and (r - 2 * g + b).mean() > 9
        and _red_key(p)
    )


class BacklitPanel:
    @classmethod
    def create(cls, patch, box):
        h, w = patch.shape[:2]
        if min(h, w) < 35 or not 2.2 < max(h, w) / min(h, w) < 4.1:
            return None
        if w > h:
            patch = cv2.rotate(patch, cv2.ROTATE_90_CLOCKWISE)
        sample = cv2.resize(patch, (40, 120), interpolation=cv2.INTER_AREA)
        if not 78 < sample.mean() <= 150:
            return None
        for p in (sample, sample[::-1, ::-1]):
            layout, red, lcd = _features(p)
            if (
                red > 25
                and _keyboard(layout)
                and lcd < p[60:96, 6:34, 1].mean() - 15
                and abs(_warm(p[60:95, 5:35])) < 8
            ):
                return cls(box)

    def __init__(self, box):
        self.selection = box
        self.template = None
        self.rows = None
        self.pending = None
        self.last = None
        self.visible = None
        self.attempts = 0
        self.started = None
        self.pose = None
        self.head = None
        self.initial = None
        self.visible_at = None
        self.rows_at = None
        self.cover = False
        self.rows_confirmed = False
        self.row_point = None
        self.ambiguous = False
        self.conflicting_keys = None

    def seed(self, frame):
        # Lưu mẫu tại lúc chọn để đối chiếu khi góc thay đổi trong lúc
        # SAM2 khởi động. Mẫu này không tính vào hai ảnh xác nhận.
        x, y, r, b = self.selection
        candidates = []
        for pts, p, center in _find(frame):
            length = np.linalg.norm(pts[2] - pts[1])
            if (
                x < center[0] < r
                and y < center[1] < b
                and 0.68 * max(r - x, b - y) < length < 1.4 * max(r - x, b - y)
                and _consistent(p)
                and _key_cluster(p)
                and _keyboard(_features(p)[0])
                and not _plain_rows(p)
            ):
                candidates.append(
                    cv2.cvtColor(p, cv2.COLOR_BGR2GRAY)[61:99, 7:33].copy()
                )
        if len(candidates) == 1:
            self.initial = candidates[0]

    def _similarity(self, p):
        score = _match(p, self.template)
        if self.initial is not None:
            score = max(score, _match(p, self.initial))
        return score

    def _visible_rows(self, frame, now):
        """Chỉ hiện bàn phím khớp mẫu khi tay che LCD vừa xác minh."""
        self.cover = False
        if self.head is None or not 0 <= now - self.head[0] < 1.8:
            return None
        corners = self.head[1]
        u = (corners[1] - corners[0]) / 40
        v = (corners[3] - corners[0]) / 120
        mat = np.column_stack((u, v, corners[0] - 35 * u - 32 * v))
        patch = cv2.warpAffine(
            frame, mat, (110, 184), flags=cv2.WARP_INVERSE_MAP | cv2.INTER_LINEAR
        )
        gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
        # Khi tay chuyển từ dưới lên còn có thể tìm trong vùng cũ, nhưng
        # không vẽ khi chỉ có tay. Ngắt tìm ngay nếu nền trống.
        self.cover = _warm(patch[48:115, 42:68]) > 12
        scores = cv2.matchTemplate(gray[68:165], self.template, cv2.TM_CCOEFF_NORMED)
        if self.initial is not None:
            scores = np.maximum(
                scores,
                cv2.matchTemplate(gray[68:165], self.initial, cv2.TM_CCOEFF_NORMED),
            )
        _, score, _, (x, y) = cv2.minMaxLoc(scores)
        if score < 0.52 or not 7 <= x <= 77:
            return None
        y += 68
        # Nếu LCD khuất nhưng nút màu cam lộ ra, đó là vật khác.
        b, g, r = cv2.split(patch[y - 26 : y - 6, x + 3 : x + 23].astype(np.int16))
        if ((g - b > 40) & (r - g > 16)).sum() >= 12:
            return None
        keys = patch[y : y + 38, x : x + 26]
        if abs(_warm(keys)) > 8 or _warm(patch[y - 42 : y - 16, x : x + 26]) < 14:
            return None
        if min(a.std() for a in np.array_split(keys[:, :, 1], 3, axis=1)) < 5:
            return None
        # Không nối hai cụm phím khác vị trí, kể cả khi chúng giống nhau.
        point = np.float32([x, y])
        nearby = (
            self.rows_at is not None
            and now - self.rows_at <= 0.15
            and np.linalg.norm(point - self.row_point) <= 14
        )
        if now - self.head[0] > 0.7 and not (nearby and self.rows_confirmed):
            self.head = None
            return None
        self.rows_at = now
        self.row_point = point
        self.rows_confirmed = nearby or (
            now - self.head[0] <= 0.15 and np.linalg.norm(point - [42, 93]) <= 14
        )
        if not self.rows_confirmed:
            return None
        top = mat[:, 2] + (x - 7) * u + (y - 6) * v
        return np.float32([top, top + 40 * u, top + 40 * u + 62 * v, top + 62 * v])

    def _resolve_reflection(self, found, now):
        return None

    def update(self, frame, now, fresh, blocked):
        self.ambiguous = False
        self.conflicting_keys = None
        if blocked:
            if self.template is None:
                self.attempts = 6
            self.pose = self.head = None
            self.pending = self.last = self.visible = None
            return None
        if not fresh:
            return (
                self.visible
                if self.visible is not None and now - self.visible_at < 0.12
                else None
            )
        if self.visible_at is not None and now - self.visible_at >= 0.15:
            self.head = None
        self.visible_at = now
        self.visible = None
        if self.template is None:
            if self.started is None:
                self.started = now
            if self.attempts >= 6 or now - self.started > 0.65:
                return None
            self.attempts += 1
        found = []
        heads = []
        # Tay có thể che một phần vành trung tính. Chỉ xét thêm phím
        # khi có tư thế gần đây, vẫn kiểm viền LCD và hai nút bên.
        continuing = (
            self.pose is not None
            and now - self.pose[0] < 2
            and (
                now - self.pose[0] < 0.15
                or (self.head is not None and now - self.head[0] < 0.15)
            )
        )
        for pts, p, center in _find(frame, 0.46 if continuing else 0.55):
            if not _consistent(p):
                continue
            length = np.linalg.norm(pts[2] - pts[1])
            if (
                self.template is not None
                and continuing
                and _key_cluster(p)
                and _warm(p[60:95, 5:35]) > 14
                and _warm(p[38:52, 3:12]) < 8
                and _warm(p[38:52, 28:37]) < 8
            ):
                # Cụm phím và LCD còn rõ, vùng ấm cắt ngang bàn phím.
                anchor = self.pose[1]
                axis = anchor[3] - anchor[0]
                if (
                    np.linalg.norm(center - self.pose[2]) < 0.35 * length
                    and 0.75 * length < np.linalg.norm(axis) < 1.3 * length
                    and np.dot(axis, pts[3] - pts[0])
                    > 0.85 * np.linalg.norm(axis) * length
                ):
                    heads.append(pts)
                continue
            if _plain_rows(p):
                continue
            if self.template is None:
                x, y, r, b = self.selection
                if not (
                    x < center[0] < r
                    and y < center[1] < b
                    and 0.68 * max(b - y, r - x) < length < 1.4 * max(b - y, r - x)
                ):
                    continue
                if not _key_cluster(p) or not _keyboard(_features(p)[0]):
                    continue
            else:
                cut = (
                    pts.min() < 0
                    or pts[:, 0].max() >= frame.shape[1]
                    or pts[:, 1].max() >= frame.shape[0]
                )
                if cut:
                    # Không nhận lại chỉ bằng LCD và nút nguồn. Khi vừa bám
                    # mới được nối nếu hàng phím kế tiếp đã khuất khỏi ảnh.
                    continuous = (
                        self.last is not None
                        and now - self.last[0] < 0.15
                        and np.linalg.norm(center - self.last[1]) < 0.35 * length
                    )
                    if (
                        not continuous
                        and np.count_nonzero(p[54:68, 6:34, 1].min(axis=1)) < 8
                    ):
                        continue
                    if not _key_cluster(p) or p[39:48, 3:37, 1].min() == 0:
                        continue
                else:
                    recent = (
                        self.last is not None
                        and now - self.last[0] < 0.13
                        and np.linalg.norm(center - self.last[1]) < 0.33 * length
                    )
                    if _warm(p[60:95, 5:35]) > 9 or self._similarity(p) < (
                        0.13 if recent and _key_cluster(p) else 0.21
                    ):
                        continue
            found.append((pts, p, center, length))
        # LCD bị lóa khi xoay. Chỉ nối bằng hàng phím trong vùng gần.
        if (
            not found
            and self.rows is not None
            and self.last is not None
            and now - self.last[0] < 0.2
        ):
            for pts, p, *_ in rotated_panels(frame, self.rows):
                length = np.linalg.norm(pts[2] - pts[1])
                center = pts[0] + 0.5 * (pts[1] - pts[0]) + 0.4 * (pts[3] - pts[0])
                if (
                    np.linalg.norm(center - self.last[1]) < 0.4 * length
                    and _key_cluster(p)
                    and _keyboard(_features(p)[0])
                    and not _plain_rows(p)
                    and _warm(p[60:95, 5:35]) < 8
                    and self._similarity(p) > 0.21
                ):
                    found.append((pts, p, center, length))
        if not found and len(heads) == 1:
            self.rows_at = None
            self.head = now, heads[0]
            pts = heads[0].copy()
            pts[2:] = pts[[1, 0]] + 0.47 * (pts[2:] - pts[[1, 0]])
            self.visible = pts
            return pts
        if len(found) == 2 and not heads:
            resolved = self._resolve_reflection(found, now)
            if resolved is not None:
                found = [resolved]
        if len(found) != 1 or heads:
            if found or heads:
                self.ambiguous = True
                if len(found) == 2 and not heads:
                    self.conflicting_keys = np.float32([item[2] for item in found])
                self.pending = self.last = self.head = self.pose = None
            else:
                self.visible = self._visible_rows(frame, now)
                if (
                    self.visible is None
                    and self.head is not None
                    and (
                        not self.cover
                        or (
                            now - self.head[0] > 0.7
                            and (self.rows_at is None or now - self.rows_at > 0.15)
                        )
                    )
                ):
                    self.head = None
            return self.visible
        self.head = None
        pts, p, center, length = found[0]
        # Mẫu được cố định sau khi khớp hai ảnh mới trong vùng chọn.
        if self.template is None:
            # Không thay mẫu người dùng chọn bằng vật khác trong lúc nạp SAM2.
            if self.initial is not None and _match(p, self.initial) < 0.36:
                self.pending = None
                return None
            if (
                self.pending is None
                or now - self.pending[0] > 0.22
                or np.linalg.norm(center - self.pending[1]) > 0.4 * length
                or _match(p, self.pending[2]) < 0.36
            ):
                self.pending = (
                    now,
                    center,
                    cv2.cvtColor(p, cv2.COLOR_BGR2GRAY)[61:99, 7:33].copy(),
                )
                return None
            self.template = self.pending[2]
            self.rows = cv2.cvtColor(p, cv2.COLOR_BGR2GRAY)[56:102, 5:35].copy()
            self.pending = None
        elif (
            self.last is None
            or now - self.last[0] > 0.16
            or np.linalg.norm(center - self.last[1]) > 0.7 * length
        ):
            if (
                self.pending is None
                or now - self.pending[0] > 0.18
                or np.linalg.norm(center - self.pending[1]) > 0.55 * length
            ):
                self.pending = now, center, None
                return None
        self.pending = None
        # Ổn định kích thước quanh phím vừa đo. Không làm chậm tâm phím
        # và không kéo dài ô qua lần mất dấu hoặc khi thay đổi cỡ lớn.
        if self.last is not None and now - self.last[0] < 0.14:
            ratio = self.last[2] / length
            if (
                0.78 < ratio < 1.28
                and np.linalg.norm(center - self.last[1]) < 0.55 * length
            ):
                scale = 1 + 0.6 * (ratio - 1)
                pts = center + (pts - center) * scale
                length *= scale
        self.pose = now, pts, center
        self.head = None
        self.last = now, center, length
        self.visible = pts
        return self.visible


class CalibratedPanel:
    """Căn mẫu theo LCD và phím đỏ nếu ô chọn lệch hoặc bị ám màu."""

    def __init__(self, tracker, offset, scale):
        self.tracker = tracker
        self.offset = offset
        self.scale = scale
        self.detail = PanelDetail()
        self.flow = PanelFlow()
        self.dim = _DimPanel()
        self.shell = ShellMatch()
        self.repeat = None
        self.shape = None
        if isinstance(tracker, PanelTracker):
            tracker.check_return = tracker.has_cluster and not tracker.require_columns and not any(offset)
        self.turn_anchor = self.turn_pose = self.turn_size = self.turn_hit = None
        self.side_view = None

    @property
    def independent(self):
        return self.tracker.independent

    @classmethod
    def create(cls, frame, box):
        x, y, right, bottom = map(int, box)
        h, w = frame.shape[:2]
        short, long = sorted((bottom - y, right - x))
        if short < 35 or not 1.9 * short < long < 4.5 * short:
            return None
        patch = frame[max(0, y) : bottom, max(0, x) : right]
        if min(patch.shape[:2]) < 35:
            return None
        # Chỉ đo các điểm sáng ít bão hòa trong ô gốc, loại da và nút màu.
        sample = cv2.resize(patch, (48, 96), interpolation=cv2.INTER_AREA)
        light = sample[:, :, 1]
        shell = sample[
            (light >= max(95, np.median(light))) & (np.ptp(sample, axis=2) <= 32)
        ]
        if len(shell) < sample.shape[0] * sample.shape[1] * 0.20:
            return None
        median = np.median(shell, axis=0)
        offset = tuple(map(float, np.clip(median[1] - median, -20, 20)))
        # Chừa viền để khôi phục phần vỏ nằm ngoài ô kéo. Không tìm sang vật bên cạnh.
        pad = short // 2
        left, top = max(0, x - pad), max(0, y - pad)
        region = frame[top : min(h, bottom + pad), left : min(w, right + pad)]
        zoom = min(1.0, 200 / long)
        small = cv2.resize(region, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_AREA)
        candidates = []
        for pts, panel, center in _find(cv2.add(small, offset)):
            cx, cy = center / zoom + (left, top)
            length = np.linalg.norm(pts[2] - pts[1]) / zoom
            width = np.linalg.norm(pts[1] - pts[0]) / zoom
            if not (
                x < cx < right
                and y < cy < bottom
                and 0.7 * long < length < 1.35 * long
                and 0.58 * short < width < 1.5 * short
            ):
                continue
            layout, red, _ = _features(panel)
            if (
                red > 25
                and _consistent(panel)
                and _key_cluster(panel)
                and _keyboard(layout)
                and not _plain_rows(panel)
                and abs(_warm(panel[60:95, 5:35])) < 8
            ):
                candidates.append((layout, panel, width))
        if len(candidates) != 1:
            return None
        layout, panel, width = candidates[0]
        tracker = PanelTracker(layout, panel, require_columns=True)
        scale = min(1.0, 270 / long)
        tracker.seed_width = width * scale
        return cls(tracker, offset, scale)

    def _follow_turn(self, corrected, now):
        """LCD lóa ngắn khi xoay. Dò quanh nút đỏ, không gia hạn mẫu gốc."""
        if self.turn_pose is None or not 0 < now - self.turn_pose[0] <= .105:
            return None
        _, origin, offsets = self.turn_pose
        keys = list(_keys(corrected, .46))
        if len(keys) != 1:
            return None
        center = np.float32(keys[0][:2])
        if np.linalg.norm(center - origin) > .32 * self.turn_size[1]:
            return None
        best = .40
        result = None
        for angle in range(-36, 37, 4):
            rot = cv2.getRotationMatrix2D((0, 0), angle, 1.)[:, :2]
            pts = np.float32(center + offsets @ rot)
            mat = cv2.getAffineTransform(pts[:3], np.float32([[0, 0], [40, 0], [40, 120]]))
            patch = cv2.warpAffine(corrected, mat, (40, 120))
            score = _match(patch, self.tracker.keys[5:43, 2:28])
            if (score > best and _key_cluster(patch) and not _plain_rows(patch)
                    and _warm(patch[60:95, 5:35]) < 9):
                best, result = score, pts
        return result

    def _turn(self, corrected, now):
        """Xác minh lại thân đang xoay bằng mẫu phím gốc, không học từ ô nối."""
        _, origin, length = self.turn_anchor
        matches = []
        for pts, patch, center in _find(corrected, .46):
            size = np.linalg.norm(pts[2] - pts[1])
            if not (.6 * length < size < 1.55 * length
                    and np.linalg.norm(center - origin) < .8 * length
                    and _key_cluster(patch) and not _plain_rows(patch)
                    and _warm(patch[60:95, 5:35]) < 9
                    and _match(patch, self.tracker.keys[5:43, 2:28]) >= .36):
                continue
            matches.append((pts, center, size))
        if not matches:
            pts = self._follow_turn(corrected, now)
            return None if pts is None else (pts, None, None)
        if len(matches) != 1:
            return False
        pts, center, size = matches[0]
        if self.turn_pose is not None:
            at, key, _ = self.turn_pose
            if 0 <= now - at < .12 and np.linalg.norm(center - key) > .45 * self.turn_size[1]:
                return False
        # Giữ tâm phím, giảm dao động chiều dài do ước lượng từ nút đỏ.
        if self.turn_size is not None:
            at, previous = self.turn_size
            if 0 < now - at < .14 and .78 < previous / size < 1.28:
                filtered = .55 * previous + .45 * size
                pts = center + (pts - center) * (filtered / size)
                size = filtered
        return pts, center, size

    def _turn_mask(self, frame, pts):
        mask = np.zeros(frame.shape[:2], np.uint8)
        cv2.fillConvexPoly(mask, np.rint(pts).astype(np.int32), 1)
        x, y, w, h = cv2.boundingRect(mask)
        box = x, y, x + w, y + h
        if w and h and not reject_bottom_jump(box, frame.shape):
            return box, mask.astype(bool)
        return None

    def update(self, frame, now, fresh, blocked):
        if blocked or self.shape != frame.shape:
            self.turn_anchor = self.turn_pose = self.turn_size = self.turn_hit = None
        hit = self._track(frame, now, fresh, blocked)
        if getattr(self.tracker, "check_return", False):
            # Không cho nhánh dò vỏ hoặc luồng quang học vượt qua bước nhận lại.
            if self.tracker.needs_confirmation(now):
                return None
            last = self.tracker.continuous_at
            if (fresh and not blocked and hit is not None and last is not None
                    and 0 < now - last < .15):
                self.tracker.continuous_at = now
        if blocked or self.scale != 1 or not any(self.offset) or not self.tracker.has_cluster:
            return hit
        if fresh and hit is not None and self.independent:
            x, y, r, b = hit[0]
            self.turn_anchor = now, np.float32([(x+r)/2, (y+b)/2]), max(r-x, b-y)
            self.turn_pose = self.turn_size = self.turn_hit = None
            return hit
        if self.turn_anchor is None:
            return hit
        age = now - self.turn_anchor[0]
        if self.tracker.pending is not None or self.detail.split_since is not None:
            self.turn_hit = self.turn_pose = None
            return None if self.turn_size is not None else hit
        if not fresh:
            if (self.turn_hit is not None and 0 <= age <= 1.2
                    and 0 <= now - self.turn_hit[0] < .12
                    and 0 <= now - self.turn_size[0] <= .105):
                return self.turn_hit[1]
        else:
            self.turn_hit = None
            if 0 < age <= 1.2:
                pose = self._turn(cv2.add(frame, self.offset), now)
                if pose is False:
                    # Hai vật cùng khớp hoặc nhảy xa. Không dùng lại ô dự đoán.
                    self.turn_pose = self.repeat = None
                    return None
                if pose is not None:
                    pts, center, size = pose
                    confirmed = self._turn_mask(frame, pts)
                    if confirmed is None:
                        self.turn_pose = self.repeat = None
                        return None
                    if center is not None:
                        self.turn_size = now, size
                        self.turn_pose = now, center, pts - center
                    self.turn_hit = now, confirmed
                    return confirmed
        # Khi mẫu xoay vừa mất, không quay sang ô dự đoán ở tay hoặc mặt.
        if self.turn_size is not None and now - self.turn_size[0] <= .65:
            return None
        return hit

    def _track(self, frame, now, fresh, blocked):
        # Không dùng vị trí hay mẫu cắt của khung cũ khi độ phân giải đổi.
        if self.shape is not None and frame.shape != self.shape:
            self.tracker.update(frame, now, False, True)
        if blocked or frame.shape != self.shape:
            self.side_view = None
            self.detail = PanelDetail()
            self.flow = PanelFlow()
            self.dim = _DimPanel()
            self.shell = ShellMatch()
        if blocked or fresh or frame.shape != self.shape:
            self.repeat = None
        # MotionRates chỉ báo ảnh lặp khi từng điểm ảnh giống hệt.
        if self.repeat is not None:
            stamp, hit, deadline = self.repeat
            since = self.detail.split_since
            if since is not None and now - since > 0.18:
                return None
            return hit if stamp <= now <= deadline else None
        self.shape = frame.shape
        # Bù cố định trên bản sao dành cho bộ dò. Không học lại theo vật mới.
        if self.scale < 1:
            small = cv2.resize(
                frame, None, fx=self.scale, fy=self.scale, interpolation=cv2.INTER_AREA
            )
        else:
            small = frame
        corrected = cv2.add(small, self.offset) if any(self.offset) else small
        hit = self.tracker.update(corrected, now, fresh, blocked)
        if self.side_view is not None and (self.tracker.pending is not None or self.detail.split_since is not None):
            self.side_view = None
        if hit is not None and reject_bottom_jump(hit[0], corrected.shape):
            self.side_view = None
            self.tracker.update(corrected, now, False, True)
            hit = None
        if hit is None and fresh and not blocked:
            hit = self.detail.recover(frame, now, self.tracker, self.scale, self.offset)
            if hit is None:
                hit = self.dim.recover(frame, now, self.tracker)
            bridged = False
            if hit is None:
                hit = self.shell.recover(frame, now, self.tracker)
                bridged = hit is not None and self.shell.last[0] < now
            elif self.dim.last is not None and self.dim.last[0] == now:
                self.shell.observe(*self.dim.last)
            elif self.detail.last is not None and self.detail.last[0] == now:
                self.shell.observe(*self.detail.last)
            if hit is not None and reject_bottom_jump(hit[0], frame.shape):
                self.detail = PanelDetail()
                self.dim = _DimPanel()
                self.shell = ShellMatch()
                self.flow = PanelFlow()
                return None
            deadline = now + 0.12
            if hit is None:
                hit = self.flow.follow(frame, now)
                if hit is not None and reject_bottom_jump(hit[0], frame.shape):
                    return None
                if hit is not None:
                    deadline = min(deadline, self.flow.sample[0] + 0.14)
            elif bridged:
                deadline = min(deadline, self.shell.last[0] + 0.21)
            else:
                self.flow.observe(frame, hit, now)
            if (hit is None and self.tracker.tail is not None and self.tracker.pending is None
                    and self.detail.split_since is None and self.tracker.tail_start is not None
                    and 0 < now - self.tracker.tail_start <= .32):
                _, center, axis = self.tracker.tail
                pts = locate(frame, center/self.scale, axis/self.scale,
                             self.tracker.keys[5:43, 2:28], self.side_view, now)
                if pts is not None:
                    mask = np.zeros(frame.shape[:2], np.uint8)
                    cv2.fillConvexPoly(mask, np.rint(pts).astype(np.int32), 1)
                    x, y, w, h = cv2.boundingRect(mask)
                    box = (x, y, x+w, y+h)
                    if w and h and not reject_bottom_jump(box, frame.shape):
                        hit = box, mask.astype(bool)
                        deadline = min(deadline, self.tracker.tail_start + .32)
            if hit is not None:
                self.repeat = now, hit, deadline
            return hit
        if fresh and hit is not None:
            key = getattr(self.tracker, "key_anchor", None)
            self.side_view = None
            if key is not None and key[0] == now and self.tracker.tail_start == now:
                self.side_view = SideView.capture(frame, now, key[1]/self.scale)
            self.detail = PanelDetail()
            self.detail.observe(hit[0], now, self.scale)
            self.dim.observe(hit[0], self.scale, now, self.tracker)
            if self.dim.anchor is not None:
                self.shell.observe(*self.dim.anchor)
            if self.scale == 1:
                self.flow.observe(frame, hit, now)
        if hit is None or self.scale == 1:
            return hit
        h, w = frame.shape[:2]
        mask = cv2.resize(
            hit[1].astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST
        )
        x, y, bw, bh = cv2.boundingRect(mask)
        if not bw or not bh:
            return None
        result = (x, y, x + bw, y + bh), mask.astype(bool)
        if fresh:
            self.flow.observe(frame, result, now)
        return result


class _DimPanel:
    """Tìm cục bộ khi điều khiển bị ngược sáng, không thay mẫu đã chọn."""

    def __init__(self):
        self.anchor = self.last = self.pending = None

    def observe(self, box, scale, now, tracker):
        self.pending = self.last = self.anchor = None
        if tracker.tail is None:
            return
        x, y, r, b = np.array(box) / scale
        if b - y > 1.65 * (r - x):
            self.anchor = now, np.array([(x + r) / 2, y + 0.39 * (b - y)]), (b - y) / 3
        elif 0 <= now - tracker.tail[0] < 0.24:
            _, key, axis = tracker.tail
            self.anchor = now, key / scale, np.linalg.norm(axis) / scale

    def recover(self, frame, now, tracker):
        if self.anchor is None or not 0 <= now - self.anchor[0] <= 5.5:
            return None
        stamp, center, width = self.last or self.anchor
        if not 0 <= now - stamp < 0.55 or width > 120:
            return None
        pad = round(max(84, 3.15 * width))
        x, y = np.maximum(0, np.int32(center) - pad)
        r, b = np.int32(center) + pad
        patch = frame[y:b, x:r]
        if min(patch.shape[:2]) < 40:
            return None
        matches = []
        for z in (2, 1) if width < 58 else (1,):
            large = cv2.resize(patch, None, fx=z, fy=z) if z > 1 else patch
            for pts, p, key in _find(large, 0.42):
                w = np.linalg.norm(pts[1] - pts[0]) / z
                key = key / z + (x, y)
                if (
                    not 0.56 * width < w < 1.58 * width
                    or np.linalg.norm(key - center) > 1.65 * width
                ):
                    continue
                if (
                    _match(p, tracker.keys) < 0.40
                    or _plain_rows(p)
                    or abs(_warm(p[58:100, 6:34])) > 14
                ):
                    continue
                blue, green, red = cv2.split(p[38:55, 13:27].astype(np.int16))
                if ((red - green > 14) & (red - 2 * green + blue > 12)).sum() < 12:
                    continue
                matches.append((pts / z + (x, y), key, w))
            if matches:
                break
        if len(matches) > 1:
            return None
        if matches:
            pts, key, w = matches[0]
        else:
            if now - self.anchor[0] > 2.3 or self.anchor[2] < 38:
                return None
            # Khi phím bị cắt theo chiều ngang, đường viền nền dễ khớp nhầm.
            if min(center[0], frame.shape[1] - center[0]) < 0.65 * self.anchor[2]:
                return None
            partial = _lower_keys(patch, center - (x, y), self.anchor[2], tracker.keys)
            if partial is None and now - self.anchor[0] < 1.5:
                partial = _angled(patch, center - (x, y), self.anchor[2], tracker.keys)
            if partial is None:
                return None
            pts, key, w = partial
            pts = pts + (x, y)
            key = key + (x, y)
        if now - stamp > 0.18:
            old = self.pending
            self.pending = now, key
            if not old or now - old[0] > 0.15 or np.linalg.norm(key - old[1]) > 0.7 * w:
                return None
        self.pending = None
        self.last = now, key, w
        mask = np.zeros(frame.shape[:2], np.uint8)
        cv2.fillConvexPoly(mask, pts.astype(np.int32), 1)
        x, y, w, h = cv2.boundingRect(mask)
        return (x, y, x + w, y + h), mask.astype(bool)


def _lower_keys(patch, center, width, keys):
    # Đối chiếu ba hàng cuối bằng tương quan chuẩn hóa, không tăng sáng màu da.
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    x, y = np.maximum(0, np.int32(center - width * np.array([1.2, 0.05])))
    r, b = np.int32(center + width * np.array([1.2, 2.55]))
    area = gray[y:b, x:r]
    best = None
    for ratio in (0.92, 1.04, 1.14):
        w = width * ratio
        ref = cv2.resize(keys[-34:], None, fx=w / 40, fy=w / 40)
        h, cols = ref.shape
        if area.shape[0] < h or area.shape[1] < cols:
            continue
        scores = cv2.matchTemplate(area, ref, cv2.TM_CCOEFF_NORMED)
        _, score, _, (u, v) = cv2.minMaxLoc(scores)
        if score >= 0.49:
            # Loại hai cụm khác nhau có độ giống mẫu tương đương.
            margin = round(0.65 * w)
            scores[
                max(0, v - margin) : v + margin + 1, max(0, u - margin) : u + margin + 1
            ] = -1
            if scores.max() >= score - 0.04:
                return None
        if score < 0.49 or (best and score <= best[0]):
            continue
        u += x
        v += y
        sample = patch[v : v + h, u : u + cols].astype(np.int16)
        if abs((sample[:, :, 2] - sample[:, :, 0]).mean()) > 16 or sample.mean() < 70:
            continue
        if (
            min(sample[:, j : j + cols // 4, 1].std() for j in (0, cols - cols // 4))
            < 6
        ):
            continue
        # Kiểm tra nét phím dọc hai cột, tránh hai mép cửa song song.
        strips = cv2.resize(sample[:, :, 1].astype(np.float32), (30, 34))
        if min(np.std(strips[:, j : j + 7].mean(axis=1)) for j in (1, 22)) < 3:
            continue
        cover = patch[max(0, v - int(0.9 * w)) : v, u : u + cols].astype(np.int16)
        if not len(cover) or (cover[:, :, 2] - cover[:, :, 0]).mean() < 9:
            continue
        key = np.array([u + cols / 2, v - 0.56 * w])
        if np.linalg.norm(key - center) > 0.95 * width:
            continue
        kx, ky = np.rint(key).astype(int)
        radius = round(0.18 * w)
        button = patch[
            max(0, ky - radius) : ky + radius, max(0, kx - radius) : kx + radius
        ]
        if not button.size:
            continue
        blue, green, red = cv2.split(button.astype(np.int16))
        if (
            (red - green > 16) & (green - blue > 30) & (red - 2 * green + blue < 0)
        ).mean() > 0.12:
            return None
        pts = np.array(
            [
                [u - 0.09 * w, v],
                [u + cols + 0.09 * w, v],
                [u + cols + 0.09 * w, v + h + 0.3 * w],
                [u - 0.09 * w, v + h + 0.3 * w],
            ]
        )
        best = score, pts, key, w
    return best[1:] if best else None


def _angled(patch, center, width, keys):
    """Kiểm tra bảng phím nhìn xiên theo nút đỏ và viền LCD."""
    b, g, r = cv2.split(patch.astype(np.int16))
    mask = ((r - g > 16) & (b - g > -5) & (g > 60)).astype(np.uint8)
    matches = []
    for t in sorted(
        cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0],
        key=cv2.contourArea,
        reverse=True,
    )[:18]:
        x, y, w, h = cv2.boundingRect(t)
        key = np.float32([x + w / 2, y + h / 2])
        if not (
            0.12 * width < w < 0.47 * width
            and 0.1 * width < h < 0.36 * width
            and cv2.contourArea(t) > 0.45 * w * h
            and np.linalg.norm(key - center) < 2.6 * width
        ):
            continue
        best = None
        for ratio in (0.72, 0.9, 1.06):
            for skew in (-0.45, -0.23, 0.0, 0.23, 0.45):
                u = np.float32([1, skew]) * width * ratio
                v = np.float32([-skew * 0.10, 1]) * width * 1.08
                top = key - 0.4 * u - 1.16 * v
                pts = np.float32([top, top + u, top + u + 3 * v, top + 3 * v])
                mat = cv2.getAffineTransform(
                    pts[:3], np.float32([[0, 0], [40, 0], [40, 120]])
                )
                p = cv2.warpAffine(patch, mat, (40, 120))
                gray = p[:, :, 1]
                lcd = gray[14:30, 10:25].mean()
                rim = min(gray[3:8, 8:26].mean(), gray[16:28, 2:6].mean())
                if rim < 107 or rim - lcd < 30:
                    continue
                lower = p[56:100, 5:29].astype(np.int16)
                if (
                    # Nhánh này chỉ phục hồi ảnh tối có nét ở cả hai cột phím.
                    not 96 <= lower.mean() <= 165
                    or min(gray[57:96, j : j + 4].std() for j in (5, 24)) < 4
                    or abs((lower[:, :, 2] - lower[:, :, 0]).mean()) > 16
                    or _plain_rows(p)
                ):
                    continue
                sim = _match(p, keys)
                if sim > 0.34 and (best is None or sim > best[0]):
                    best = sim, pts
        if best:
            matches.append((best[1], key, width))
    return matches[0] if len(matches) == 1 else None
