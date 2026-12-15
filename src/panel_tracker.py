"""Chức năng: phân biệt vật sáng dạng bảng phím bằng mẫu bố cục cố định.
Input: ô chọn ban đầu và ảnh BGR hiện tại.
Output: ô và vùng có bằng chứng trên ảnh mới, hoặc None.
Lưu ý: chỉ hỗ trợ hiển thị, không cập nhật bộ nhớ SAM2.
"""

import cv2
import numpy as np

from src.panel_occlusion import SideView
from src.panel_screen import locate_screen, track_margin, follow_motion, _key_texture
from src.panel_rotation import rotated_panels
from src.panel_parts import GLARE_SCORE, locate_part


def _surfaces(small, bright=False):
    if bright:
        # Tách vỏ trắng khỏi nền xám sáng và phần vỏ màu kem cắt ngang.
        warm = cv2.subtract(small[:, :, 2], small[:, :, 0])
        for level in (210, 220, 230):
            mask = cv2.inRange(small, (level, level - 6, level - 10), (255, 255, 255))
            mask[warm > 3] = 0
            yield (
                cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((5, 5), np.uint8)),
                True,
            )
        return
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    for level in (185, 205, 165):
        yield cv2.inRange(hsv, (0, 0, level), (180, 36, 255)), False

    # Hai vỏ sáng chạm nhau. Tách phần trắng trung tính khỏi vỏ ngả vàng
    # trước khi khép lỗ, không ghép bàn phím của hai vật thành một ô.
    warm = cv2.subtract(small[:, :, 2], small[:, :, 0])
    for level in (185, 205):
        mask = cv2.inRange(small, (level, level - 7, level - 12), (255, 255, 255))
        mask[warm > 3] = 0
        yield cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)), True


def _panels(frame, recent, bright=False):
    """Tách các hình chữ nhật sáng, chuẩn hóa trục dài theo chiều dọc."""
    small = cv2.resize(frame, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    kernel = np.ones((9, 9) if bright else (5, 5), np.uint8)
    for white, separated in _surfaces(small, bright):
        white = cv2.morphologyEx(white, cv2.MORPH_CLOSE, kernel)
        for contour in cv2.findContours(
            white, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )[0]:
            if cv2.contourArea(contour) < (650 if bright else 900):
                continue
            rect = cv2.minAreaRect(contour)
            w, h = sorted(rect[1])
            if (
                w < 15
                or not 1.12 * w < h < 4.3 * w
                or cv2.contourArea(contour) < (0.45 if bright else 0.60) * w * h
            ):
                continue
            pts = cv2.boxPoints(rect) * 2
            if np.linalg.norm(pts[1] - pts[0]) > w + h:
                pts = np.roll(pts, 1, axis=0)
            # Khi lia sát mép, chuẩn hóa theo chiều rộng đã thấy, chỉ vẽ phần còn trong ảnh.
            partial = h < 2.1 * w
            if (
                partial
                and not separated
                and (
                    recent is None or np.linalg.norm(pts.mean(axis=0) - recent) > 4 * w
                )
            ):
                continue
            for corners in (pts, np.roll(pts, 2, axis=0)):
                height = 119 if not partial else round(40 * h / w)
                mat = cv2.getAffineTransform(
                    corners[:3], np.float32([[0, 0], [39, 0], [39, height]])
                )
                panel = cv2.warpAffine(
                    frame, mat, (40, 120), borderMode=cv2.BORDER_REPLICATE
                )
                yield corners, panel, partial, separated


def _plain_lid(panel):
    area = panel[10:27, 9:31, 1]
    return area.mean() > 180 and area.std() < 3


def _warm(region):
    return region[:, :, 2].mean() - region[:, :, 0].mean()


def _features(panel):
    gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY).astype(np.float32)
    # Độ tương phản cục bộ giúp phân biệt bàn phím với nắp trơn khi lóa màn hình.
    keys = gray[52:104, 4:36]
    texture = cv2.absdiff(keys, cv2.GaussianBlur(keys, (9, 9), 2))
    red = cv2.subtract(panel[:, :, 2], panel[:, :, 1])
    key = red[29:59, 9:31]
    layout = cv2.resize(texture, (4, 7), interpolation=cv2.INTER_AREA)
    # Yêu cầu ít nhất 32 điểm đỏ ở vùng phím giữa để loại đốm nhiễu.
    return layout, float(np.partition(key.ravel(), -32)[-32]), gray[12:34, 10:30].mean()


def _key_cluster(panel):
    # So màu và vị trí nút chính, không nhầm nút cam lệch sang cạnh.
    b, g, r = cv2.split(panel.astype(np.int16))
    key = ((r - g > 30) & (r - b > 24) & (r - 2 * g + b > 18))[32:57, 12:28]
    if key.sum() < 23:
        return False
    y, x = np.where(key)
    if abs(x.mean() - 7.5) > 4:
        return False
    row = int(np.median(y)) + 32
    gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
    sides = gray[row - 5 : row + 6]
    return min(sides[:, 3:12].std(), sides[:, 28:37].std()) >= 5


def _red_key(panel):
    """Khi lia, màu đỏ có thể nhạt đi nhưng vẫn phải thấy hai phím cạnh."""
    b, g, r = cv2.split(panel[30:59, 10:30].astype(np.int16))
    ys, xs = np.where((r - g > 13) & (r - 2 * g + b > 10) & (r - b > 10))
    if len(ys) < 20 or abs(xs.mean() - 9.5) > 5:
        return False
    row = int(np.median(ys)) + 30
    sides = panel[row - 5 : row + 6, :, 1]
    return min(sides[:, 3:12].std(), sides[:, 28:37].std()) >= 5


def _keyboard(layout):
    return layout.mean() > 4 and min(layout[:3].mean(), layout[-2:].mean()) > 3


def _follow_keys(frame, pts, partial, key):
    """Tìm cụm phím trên ảnh mới theo hướng vừa xác nhận, kể cả khi đảo chiều."""
    width = np.linalg.norm(pts[1] - pts[0])
    length = np.linalg.norm(pts[2] - pts[1])
    height = round(40 * length / width) if partial else 119
    axis = (pts[2] - pts[1]) / height
    if not partial:
        key = (45, 19.5)
    origin = (
        pts[:2].mean(axis=0) + key[0] * axis + (key[1] - 19.5) * (pts[1] - pts[0]) / 39
    )
    radius = int(2.4 * width)
    x, y = np.maximum(0, origin.astype(int) - radius)
    roi = frame[y : int(origin[1]) + radius, x : int(origin[0]) + radius]
    if min(roi.shape[:2]) < 8:
        return
    small = cv2.resize(roi, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    b, g, r = cv2.split(small.astype(np.int16))
    mask = (r - g > 15) & (r - b > 12) & (r - 2 * g + b > 12) & (b > 100)
    for c in cv2.findContours(
        mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
    )[0]:
        u, v, w, h = cv2.boundingRect(c)
        if not 0.12 * width < 2 * max(w, h) < 0.52 * width or cv2.contourArea(c) < 10:
            continue
        offset = np.float32([x + 2 * u + w, y + 2 * v + h]) - origin
        moved = pts + offset
        mat = cv2.getAffineTransform(
            moved[:3], np.float32([[0, 0], [39, 0], [39, height]])
        )
        panel = cv2.warpAffine(frame, mat, (40, 120))
        if not _red_key(panel) or _warm(panel[8:34, 5:35]) > 8:
            continue
        gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
        if (
            max(gray[8:32, :6].mean(), gray[8:32, -6:].mean()) < 180
            or gray[2:10, 6:34].mean() < 160
        ):
            continue
        if min(gray[36:54, 5:14].mean(), gray[36:54, 26:35].mean()) < 135:
            continue
        if partial:
            # Phải còn họa tiết hàng phím ngay dưới nút chính. Nắp trơn
            # có cùng ba nút không đủ để chuyển vị trí của ô.
            start = round(key[0]) + 10
            if gray[start : start + 9, 6:34].std() < 5:
                continue
        yield moved, panel


class PanelTracker:
    def __init__(self, layout, sample, *, require_columns=False):
        self.require_columns = require_columns
        self.seed_width = None
        self.tail = self.key_patch = self.tail_start = None
        self.reference = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY)[5:35, 7:33]
        self.layout = layout
        self.keys = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY)[56:102, 5:35]
        self.has_cluster = _key_cluster(sample)
        self.glared = _features(sample)[2] >= 180
        self.side = None
        self.verified_at = None
        self.independent = False
        self.key_anchor = self.anchor = None
        self.last = self.pending = self.visible = None
        self.covered_until = 0.0

    @classmethod
    def create(cls, patch):
        h, w = patch.shape[:2]
        if min(h, w) < 35 or not 2.2 < max(h, w) / min(h, w) < 4.1:
            return None
        if w > h:
            patch = cv2.rotate(patch, cv2.ROTATE_90_CLOCKWISE)
        sample = cv2.resize(patch, (40, 120), interpolation=cv2.INTER_AREA)
        for panel in (sample, sample[::-1, ::-1]):
            layout, red, screen = _features(panel)
            if (
                panel.mean() > 150
                and red > 25
                and (screen < 180 or (_keyboard(layout) and _key_cluster(panel)))
                and layout.mean() > 4
                and _warm(panel[60:95, 5:35]) < 8
                and _warm(panel[10:34, 6:34]) < 12
            ):
                tracker = cls(layout, panel)
                tracker.seed_width = min(h, w)
                return tracker

    def _visible_keys(self, frame, now):
        """Tìm nút đỏ và hàng phím dưới gần vị trí đã biết khi LCD bị che."""
        if not self.tail or not 0 <= now - self.tail[0] <= 0.65:
            return None
        if self.tail_start is None:
            self.tail_start = self.tail[0]
        # Giới hạn cả chuỗi, kể cả khi một mảnh giống phím liên tục di chuyển.
        if now - self.tail_start > 2.6:
            return None
        _, origin, axis = self.tail
        width = np.linalg.norm(axis)
        radius = round(2.3 * width)
        x, y = np.maximum(0, origin.astype(int) - radius)
        crop = frame[y : int(origin[1]) + radius, x : int(origin[0]) + radius]
        if min(crop.shape[:2]) < 12:
            return None
        small = cv2.resize(crop, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
        b, g, r = cv2.split(small.astype(np.int16))
        red = (r - g > 20) & (r - b > 17) & (r - 2 * g + b > 14)
        contours = cv2.findContours(
            red.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )[0]
        hits = []
        for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:8]:
            u, v, w, h = cv2.boundingRect(contour)
            if (
                not 0.12 * width < 2 * max(w, h) < 0.51 * width
                or cv2.contourArea(contour) < 9
            ):
                continue
            center = np.float32([x + 2 * u + w, y + 2 * v + h])
            if (
                np.linalg.norm(center - origin)
                > (1.1 if self.key_patch else 1.85) * width
            ):
                continue
            best = None
            for scale in (1, 1.12, 0.9):
                for degrees in (0, -8, 8, -16, 16):
                    cross = np.float32(
                        cv2.getRotationMatrix2D((0, 0), degrees, scale)[:, :2] @ axis
                    )
                    along = np.float32([-cross[1], cross[0]])
                    start = center - 0.5 * cross - 1.05 * along
                    pts = np.float32(
                        [
                            start,
                            start + cross,
                            start + cross + 3 * along,
                            start + 3 * along,
                        ]
                    )
                    mat = cv2.getAffineTransform(
                        pts[:3], np.float32([[0, 0], [39, 0], [39, 119]])
                    )
                    panel = cv2.warpAffine(frame, mat, (40, 120))
                    if _plain_lid(panel):
                        continue
                    # Không gia hạn khi hai cạnh thân biến mất trên nền đồng màu.
                    sides = np.rint(
                        center
                        + 0.82 * along
                        + np.float32([-0.66, 0.66])[:, None] * cross
                    ).astype(int)
                    if all(
                        0 <= px < frame.shape[1]
                        and 0 <= py < frame.shape[0]
                        and min(frame[py, px]) > 210
                        for px, py in sides
                    ):
                        continue
                    lower = panel[54:101, 5:35]
                    if (
                        not _red_key(panel)
                        or abs(_warm(lower)) > 10
                        or lower.mean() < 108
                    ):
                        continue
                    gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
                    match = cv2.matchTemplate(
                        gray[47:114], self.keys, cv2.TM_CCOEFF_NORMED
                    ).max()
                    if match < 0.28 or gray[58:98, 6:34].std() < 6:
                        continue
                    if not _key_texture(gray):
                        continue
                    if best is None or match > best[0]:
                        # Không tô lên phần đầu khi chỉ còn bằng chứng từ phím.
                        pts[:2] += 0.86 * along
                        pts[2:] -= 0.22 * along
                        best = match, pts, center, cross
            if best is not None:
                hits.append(best)
        if len(hits) == 1:
            _, pts, center, axis = hits[0]
            self.tail = now, center, axis * (width / np.linalg.norm(axis))
            # Ghi vùng phím bên dưới nút đỏ, không lấy nền xung quanh.
            middle = center + np.float32([-axis[1], axis[0]]) * 0.85
            x0, y0 = np.rint(middle - width * 0.32).astype(int)
            side = int(width * 0.64)
            if x0 >= 0 and y0 >= 0:
                patch = frame[y0 : y0 + side, x0 : x0 + side]
                if patch.shape[:2] == (side, side) and patch[:, :, 1].std() >= 8:
                    self.key_patch = now, pts, patch[:, :, 1].copy(), x0, y0
            return pts
        if hits or not self.key_patch or now - self.key_patch[0] > 0.30:
            return None
        # Khi che cả nút đỏ chỉ nối theo họa tiết vừa thấy, không gia hạn.
        _, pts, patch, px, py = self.key_patch
        margin = patch.shape[0]
        left, top = max(0, px - margin), max(0, py - margin)
        roi = frame[top : py + 2 * margin, left : px + 2 * margin]
        if min(roi.shape[:2]) < margin:
            return None
        scores = cv2.matchTemplate(roi[:, :, 1], patch, cv2.TM_CCOEFF_NORMED)
        _, peak, _, (dx, dy) = cv2.minMaxLoc(scores)
        if np.hypot(left + dx - px, top + dy - py) > 0.3 * width:
            return None
        if peak >= 0.76 and abs(_warm(roi[dy : dy + margin, dx : dx + margin])) < 9:
            moved = pts + np.float32([left + dx - px, top + dy - py])
            mat = cv2.getAffineTransform(
                moved[:3], np.float32([[0, 34], [39, 34], [39, 110]])
            )
            panel = cv2.warpAffine(frame, mat, (40, 120))
            b, g, r = cv2.split(panel[35:50, 12:28].astype(np.int16))
            amber = (r - g > 18) & (g - b > 20) & (r - b > 45)
            if amber.sum() >= 12 or not _key_texture(
                cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
            ):
                return None
            return moved
        return None

    def _bridge(self, frame, now):
        """Nối ngắn khi hai vật dính thành một đường bao, không tự gia hạn."""
        if self.anchor is None or now - self.anchor[0] > 0.15:
            return None
        _, pts, template, x, y = self.anchor
        h, w = template.shape
        pad = max(h, w)
        left, top = max(0, x - pad), max(0, y - pad)
        region = frame[top : y + h + pad, left : x + w + pad]
        if region.shape[0] < h or region.shape[1] < w:
            return None
        gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
        scores = cv2.matchTemplate(gray, template, cv2.TM_CCOEFF_NORMED)
        _, peak, _, (dx, dy) = cv2.minMaxLoc(scores)
        if peak < 0.80:
            return None
        moved = pts + np.float32([left + dx - x, top + dy - y])
        mat = cv2.getAffineTransform(
            moved[:3], np.float32([[0, 0], [39, 0], [39, 119]])
        )
        return moved, cv2.warpAffine(frame, mat, (40, 120)), False, False

    def _best(self, candidates, shape, recent=None):
        best = None
        for pts, panel, partial, separated in candidates:
            # Vỏ trắng dính tường có thể tạo một vùng rất lớn cắt sát mép.
            # Chỉ cho phép tăng cỡ mạnh khi đã thấy cả thân và bàn phím.
            if self.require_columns and partial and self.seed_width:
                base = self.seed_width
                if recent is not None and self.anchor is not None:
                    corners = self.anchor[1]
                    base = max(base, np.linalg.norm(corners[1] - corners[0]))
                if np.linalg.norm(pts[1] - pts[0]) > 1.6 * base:
                    continue
            layout, red, screen = _features(panel)
            norm = np.linalg.norm(layout) * np.linalg.norm(self.layout)
            similarity = np.sum(layout * self.layout) / (norm + 1e-6)
            if _warm(panel[10:34, 6:34]) > 12 or red < 15:
                continue
            if self.has_cluster and not partial:
                # Loại vùng trơn sáng ở vị trí màn hình từng thấy rõ.
                if not self.glared and _plain_lid(panel):
                    continue
                if not _red_key(panel):
                    continue
                # Khi nhận lại từ xa phải thấy đủ cụm phím. Khi lia có thể
                # dùng dấu đỏ bị nhòe nếu quỹ đạo còn liên tục.
                if (
                    recent is None
                    or np.linalg.norm(pts.mean(axis=0) - recent)
                    > 0.8 * np.linalg.norm(pts[2] - pts[1])
                ) and not _key_cluster(panel):
                    continue
            # Tránh nhận ngược phần nắp trơn là màn hình khi vật bị che.
            if (
                screen > 200
                and panel[8:35, 6:34, 1].std() < 3
                and not (_keyboard(layout) and _key_cluster(panel))
            ):
                continue
            if partial and separated:
                if (
                    not _key_cluster(panel)
                    or screen > 234
                    or _warm(panel[6:33, 5:35]) > 6
                ):
                    continue
                if panel[50:62, 5:35, 1].std() < 5:
                    continue
            elif partial:
                # Trong ảnh, một nửa điều khiển khác có thể giống hệt mẫu.
                h, w = shape[:2]
                if (
                    pts.min() > 4
                    and pts[:, 0].max() < w - 5
                    and pts[:, 1].max() < h - 5
                ):
                    continue
                if red < 32 or screen > 205 or _warm(panel[30:52, :]) > 12:
                    continue
            elif (
                _warm(panel[60:95, 5:35]) > 8
                or layout.mean() < 2
                or similarity < 0.70
                or layout[-2:].mean() < max(1.4, layout.mean() * 0.34)
            ):
                continue
            score = (
                similarity + min(red, 90) / 150 + min(layout.mean(), 10) / 20 - partial
            )
            if best is None or score > best[0]:
                best = score, pts, partial and not separated, panel, partial
        return best

    def update(self, frame, now, fresh, blocked):
        """Chỉ xác nhận lại sau hai ảnh khác nhau, không kế thừa ô từ SAM2."""
        if blocked:
            self.tail = self.key_patch = self.tail_start = None
            self.side = None
            self.covered_until = 0.0
            self.last = self.pending = self.visible = None
            self.key_anchor = self.anchor = self.verified_at = None
            self.independent = False
            return None
        if not fresh:
            return self.visible if self.last and now - self.last[0] < 0.15 else None
        self.visible = None
        self.independent = False
        recent = self.last[1] if self.last and now - self.last[0] < 0.15 else None
        # Bằng chứng một phần chỉ được nối từ lần gần nhất thấy đủ bàn phím.
        allow_partial = self.anchor is not None and now - self.anchor[0] < 0.45
        best = self._best(
            _panels(frame, recent if allow_partial else None), frame.shape, recent
        )
        # Ưu tiên bàn phím đủ hàng khi đường bao chỉ chứa LCD.
        if best is None or best[4]:
            rotated = (
                c
                for c in rotated_panels(frame, self.keys, recent)
                if _key_cluster(c[1]) and _keyboard(_features(c[1])[0])
            )
            full = self._best(rotated, frame.shape, recent)
            if full is not None:
                best = full
        screen_hit = False
        if best is None and self.has_cluster:
            best = locate_screen(frame, self.reference, self.keys)
            # Tóc và da đôi khi giống LCD và nút đỏ. Một phần đầu phình
            # đột ngột không đủ để xác nhận, kể cả sau khi mất dấu.
            if best is not None and best[4] and self.seed_width:
                width = np.linalg.norm(best[1][1] - best[1][0])
                limit = self.seed_width
                if self.anchor and now - self.anchor[0] < 0.35:
                    corners = self.anchor[1]
                    limit = max(limit, np.linalg.norm(corners[1] - corners[0]))
                if width > 1.65 * limit:
                    best = None
            screen_hit = best is not None
        bridge = None
        if best is None and recent is not None:
            bridge = self._bridge(frame, now)
            if bridge is not None:
                best = self._best([bridge], frame.shape, recent)
        if best is None:
            # Chỉ mở rộng tìm kiếm cho mẫu có đủ ba phím đặc trưng.
            candidates = (
                item
                for item in _panels(frame, recent, bright=True)
                if _key_cluster(item[1])
            )
            best = self._best(candidates, frame.shape, recent)
        # Khi vỏ sáng dính nhau, đường bao phình ra nhưng vị trí phím
        # trên điều khiển không đổi. Giữ kích thước theo cụm vừa xác nhận.
        if (
            not screen_hit
            and best is not None
            and best[4]
            and recent is not None
            and self.key_anchor
        ):
            stamp, corners, partial, _ = self.key_anchor
            if partial and now - stamp < 0.45:
                width = np.linalg.norm(corners[1] - corners[0])
                if np.linalg.norm(best[1][1] - best[1][0]) > 1.25 * width:
                    best = None
        followed = False
        if best is None and recent is not None and self.key_anchor is not None:
            stamp, corners, partial, key = self.key_anchor
            if now - stamp < 0.45:
                hits = list(_follow_keys(frame, corners, partial, key))
                if len(hits) == 1:
                    moved, panel = hits[0]
                    if partial or (
                        (self.glared or not _plain_lid(panel))
                        and _keyboard(_features(panel)[0])
                        and _warm(panel[60:95, 5:35]) < 8
                    ):
                        best = (0, moved, True, panel, partial)
                        followed = True
        part = best is None
        if part:
            glare = self.verified_at is not None and now - self.verified_at < 0.18
            best = locate_part(frame, recent, self.layout, self.reference, glare)
        if (
            best is None
            and recent is not None
            and self.has_cluster
            and self.anchor is not None
        ):
            best = track_margin(frame, self.anchor, now) or follow_motion(
                frame, self.anchor, now, self.keys
            )
            followed = best is not None
        if recent is None and best is not None and not part:
            # Không khởi tạo lại từ vùng quá lớn bị cắt cả hai cạnh
            # hoặc đường viền đi qua nền và cạnh thiết bị.
            h, w = frame.shape[:2]
            corners = best[1]
            if (
                screen_hit
                and best[4]
                and np.linalg.norm(corners[1] - corners[0]) > 0.4 * w
                and (corners[:, 0].min() < 0 or corners[:, 0].max() >= w)
                and (corners[:, 1].min() < 0 or corners[:, 1].max() >= h)
            ):
                best = None
            elif (
                not best[4]
                and best[3][76:103, 5:35, 1].std() > 40
                and best[3][5:10, 8:32, 1].mean() < 125
            ):
                best = None
        if self.side is not None:
            # Chỉ ưu tiên hướng trước nếu còn khớp một đầu trên ảnh mới.
            if self.side.expired(now):
                self.side = None
            elif (
                best is None
                or part
                or best[4]
                or abs(best[1][2, 0] - best[1][1, 0])
                < abs(best[1][2, 1] - best[1][1, 1])
            ):
                side = self.side.locate(frame, now)
                if side is not None:
                    best = (0, side, True, None, True)
                    followed = part = True
                    screen_hit = False
                    self.covered_until = 0
                elif not part and best is not None and not best[4]:
                    # Một LCD lệch trên vật chắn có thể ghép với phím đỏ
                    # của mục tiêu. Đổi trục khi có cả màn hình và phím.
                    gray = cv2.cvtColor(best[3], cv2.COLOR_BGR2GRAY)
                    if gray[6:39, 4:36].std() < 28 or not _key_cluster(best[3]):
                        best = None
        # Mẫu đã bù màu cần hai cột phím ngoài. Chỉ so vùng còn
        # nhìn thấy, tránh nhầm nắp trơn có một cột giữa với mẫu gốc.
        if (
            self.require_columns
            and best is not None
            and not part
            and not followed
            and not best[4]
            and best[3] is not None
        ):
            keys = best[3][57:94, :, 1]
            if min(keys[:, 5:12].std(), keys[:, 28:35].std()) < 4:
                self.pending = None
                return None
        if best is None and self.has_cluster:
            tail = self._visible_keys(frame, now)
            if tail is not None:
                best = (0, tail, False, None, True)
                part = followed = True
        if best is None:
            self.pending = None
            return None
        pts = best[1]
        center = pts.mean(axis=0)
        length = np.linalg.norm(pts[2] - pts[1])
        if best[2] and (
            recent is None or np.linalg.norm(center - recent) > length * 0.8
        ):
            return None
        if not any(
            prev
            and now - prev[0] < 0.18
            and np.linalg.norm(center - prev[1]) < length * 0.8
            for prev in (self.last, self.pending)
        ):
            self.last = self.key_anchor = self.anchor = None
            self.pending = now, center
            return None
        # Khi vật chắn đi ngang, chỉ mở rộng lại ô sau khi thấy ổn định
        # phần thân. Không giữ vị trí cũ hoặc vẽ khi thiếu bằng chứng.
        if recent is None:
            self.covered_until = 0.0
        if screen_hit and best[4]:
            self.covered_until = now + 0.48
        if now < self.covered_until and (not part or followed):
            width = np.linalg.norm(pts[1] - pts[0])
            if length > 2.1 * width:
                pts = pts.copy()
                pts[2:] = pts[[1, 0]] + (pts[2:] - pts[[1, 0]]) * (1.4 * width / length)
                followed = True
        if not part and not followed and bridge is None and _key_cluster(best[3]):
            patch = best[3][32:57, 12:28].astype(np.int16)
            ys, xs = np.where(patch[:, :, 2] - patch[:, :, 1] > 30)
            if self.has_cluster:
                cross = pts[1] - pts[0]
                along = np.float32([-cross[1], cross[0]])
                self.tail_start = now
                self.key_patch = None
                self.tail = now, pts[:2].mean(axis=0) + 1.05 * along, cross
            self.key_anchor = (
                now,
                pts,
                best[4],
                (float(np.median(ys)) + 32, float(np.median(xs)) + 12),
            )
        if not followed and (not part or best[0] != GLARE_SCORE):
            self.verified_at = now
        # Không dùng ô nối tạm hoặc phần bị che để xác minh cú nhảy của SAM2.
        self.independent = (
            not followed
            and not part
            and not best[4]
            and bridge is None
            and _features(best[3])[1] > 23
            and _red_key(best[3])
        )
        if self.independent:
            previous = self.side
            self.side = None
            if (
                self.has_cluster
                and abs(pts[2, 0] - pts[1, 0]) > 0.94 * length
                and _key_cluster(best[3])
            ):
                self.side = SideView(now, pts, best[3], previous)
        self.last = now, center
        self.pending = None
        mask = np.zeros(frame.shape[:2], np.uint8)
        cv2.fillConvexPoly(mask, pts.astype(np.int32), 1)
        x, y, w, h = cv2.boundingRect(mask)
        if (
            not followed
            and not part
            and not best[4]
            and bridge is None
            and min(w, h) > 0
        ):
            # Chỉ bổ sung mẫu LCD một lần khi đã xác nhận bàn phím gốc.
            if self.glared:
                sample = best[3]
                layout, _, screen = _features(sample)
                if screen < 175 and _key_cluster(sample) and _keyboard(layout):
                    self.reference = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY)[
                        5:35, 7:33
                    ]
                    self.glared = False
            template = cv2.cvtColor(frame[y : y + h, x : x + w], cv2.COLOR_BGR2GRAY)
            self.anchor = now, pts, template, x, y
        self.visible = (x, y, x + w, y + h), mask.astype(bool)
        return self.visible
