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
        self.check_return = False
        self.full_at = None
        self.allow_glare = False
        self.hint = self.model_hint = None
        self.cluster_at = None
        self.selection_at = self.body_size = self.continuous_at = None
        self.return_pending = None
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
                        # Kiểm cả đầu trước khi cắt. Không lưu phần LCD trong
                        # mẫu nối phím vì ảnh tiếp theo có thể đã bị tay che.
                        # Không tô lên phần đầu khi chỉ còn bằng chứng từ phím.
                        pts[:2] += 0.86 * along
                        pts[2:] -= 0.22 * along
                        best = match, pts, center, cross, panel
            if best is not None:
                hits.append(best)
        if len(hits) == 1:
            _, pts, center, axis, panel = hits[0]
            self.tail = now, center, axis * (width / np.linalg.norm(axis))
            # Ghi vùng phím bên dưới nút đỏ, không lấy nền xung quanh.
            middle = center + np.float32([-axis[1], axis[0]]) * 0.85
            x0, y0 = np.rint(middle - width * 0.32).astype(int)
            side = int(width * 0.64)
            if x0 >= 0 and y0 >= 0:
                patch = frame[y0 : y0 + side, x0 : x0 + side]
                if patch.shape[:2] == (side, side) and patch[:, :, 1].std() >= 8:
                    self.key_patch = now, pts, patch[:, :, 1].copy(), x0, y0
            if self.check_return and self._whole_panel(panel):
                gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
                lcd = cv2.matchTemplate(gray[:42], self.reference, cv2.TM_CCOEFF_NORMED)
                if lcd.max() >= .55 and gray[12:31, 10:30].mean() < gray[58:96, 6:34].mean() - 18:
                    along = np.float32([-axis[1], axis[0]])
                    body = pts.copy()
                    body[:2] -= .86 * along
                    body[2:] += .22 * along
                    if (body.min() >= 0 and body[:, 0].max() < frame.shape[1]
                            and body[:, 1].max() < frame.shape[0]):
                        return body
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

    @staticmethod
    def _corner_jump(pts, shape, recent):
        """Mảnh sát hai cạnh phải liên tục với vị trí vừa xác minh."""
        h, w = shape[:2]
        edge_x = pts[:, 0].min() <= 3 or pts[:, 0].max() >= w - 4
        edge_y = pts[:, 1].min() <= 3 or pts[:, 1].max() >= h - 4
        return edge_x and edge_y and (
            recent is None
            or np.linalg.norm(pts.mean(0) - recent) > np.linalg.norm(pts[1] - pts[0])
        )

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
                    # Khi LCD cháy sáng chỉ nối gần tâm cũ nếu còn đủ phím.
                    if (not self.allow_glare or recent is None or self.anchor is None
                            or np.linalg.norm(pts.mean(0) - recent) > np.linalg.norm(pts[1] - pts[0])
                            or not self._whole_panel(panel)):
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
            if self.check_return:
                if (partial and self._corner_jump(pts, shape, recent)
                        and not self._whole_panel(panel)):
                    continue
                # Vỏ bị ghép với dải sáng khi vừa vào ảnh. Dò lại bằng LCD.
                if not partial and recent is not None and self.anchor is not None:
                    prior = self.anchor[1]
                    if (np.linalg.norm(pts[3]-pts[0]) > 1.35 * np.linalg.norm(prior[3]-prior[0])
                            and not _key_cluster(panel)):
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

    def needs_confirmation(self, now):
        start = self.full_at if self.full_at is not None else self.selection_at
        if not self.check_return or start is None or now - start <= 1.2:
            return False
        # Cho phép che tạm khi vẫn thấy liên tục một phần vật đã xác minh.
        return not (self.full_at is not None and now - self.full_at <= 2.6
                    and self.continuous_at is not None and 0 <= now - self.continuous_at < .15)

    def _steady_body(self, frame, pts, now):
        """Lọc hai trục quanh tâm mới, không kéo ô theo vị trí cũ."""
        across, along = pts[1]-pts[0], pts[3]-pts[0]
        width, length = np.linalg.norm(across), np.linalg.norm(along)
        if min(width, length) < 12:
            return pts
        if self.body_size is not None:
            at, old_w, old_h = self.body_size
            if 0 < now-at < .15:
                # Vệt sáng dính vào đuôi làm cả hai trục phình vượt mép.
                # Giữ đầu LCD và góc mới, kiểm lại phím trước khi cắt đuôi.
                tail = pts[2:]
                if (length > 1.16 * old_h and width > 1.10 * old_w
                        and (tail.min() < 0 or tail[:, 0].max() >= frame.shape[1]
                             or tail[:, 1].max() >= frame.shape[0])):
                    start = pts[:2].mean(0)
                    dx = across * (.5 * old_w / width)
                    dy = along * (old_h / length)
                    fitted = start + np.float32([-dx, dx, dx + dy, dy - dx])
                    mat = cv2.getAffineTransform(fitted[:3], np.float32([[0,0],[40,0],[40,120]]))
                    if (fitted.min() >= 0 and fitted[:, 0].max() < frame.shape[1]
                            and fitted[:, 1].max() < frame.shape[0]
                            and self._whole_panel(cv2.warpAffine(frame, mat, (40,120)))):
                        pts = fitted
                        across, along = 2 * dx, dy
                        width, length = old_w, old_h
                # Vỏ dính tay làm chiều dài tăng mạnh dù chiều rộng không tăng.
                if length > 1.27*old_h and width < 1.12*old_w and length > 3.5*width:
                    trimmed = pts.copy()
                    trimmed[2:] = pts[[1,0]] + along * (old_h/length)
                    mat = cv2.getAffineTransform(trimmed[:3].astype(np.float32),
                                                 np.float32([[0,0],[40,0],[40,120]]))
                    if (trimmed.min() >= 0 and trimmed[:, 0].max() < frame.shape[1]
                            and trimmed[:, 1].max() < frame.shape[0]
                            and self._whole_panel(cv2.warpAffine(frame, mat, (40,120)))):
                        pts = trimmed
                        length = old_h
                        along = pts[3]-pts[0]
                if .78 < width/old_w < 1.28 and .78 < length/old_h < 1.28:
                    new_w = .55*old_w + .45*width
                    new_h = .55*old_h + .45*length
                    dx = across * (.5*new_w/width)
                    dy = along * (.5*new_h/length)
                    pts = pts.mean(0) + np.float32([-dx-dy, dx-dy, dx+dy, dy-dx])
                    width, length = new_w, new_h
        self.body_size = now, width, length
        return pts

    def _clipped_body(self, frame, pts, panel, now):
        """Dùng các hàng phím còn trong ảnh để nối tới mép, không học phần khuất."""
        if self.anchor is None or not 0 < now-self.anchor[0] < .28:
            return None
        prior = self.anchor[1]
        axis = pts[1]-pts[0]
        width = np.linalg.norm(axis)
        length = np.linalg.norm(prior[3]-prior[0])
        if (axis[0] < .94*width or not 2.2*width < length < 3.5*width
                or np.linalg.norm(pts[:2].mean(0)-prior[:2].mean(0)) > .52*length):
            return None
        body = pts.copy()
        body[2:] = pts[[1, 0]] + np.float32([-axis[1], axis[0]]) * (length/width)
        height, cols = frame.shape[:2]
        if (body[:, 0].min() > 2 and body[:, 0].max() < cols-3
                and body[2:, 1].max() < height-3):
            return None
        if (not _key_cluster(panel) or not _red_key(panel)
                or min(panel[55:79, j:j+7, 1].std() for j in (6,27)) < 5
                or not -25 < _warm(panel[55:79, 6:34]) < 7):
            return None
        # Không xem phần ngoài ảnh là bằng chứng, kể cả khi viền được lặp.
        for corner, base in zip(body[2:], body[[1,0]]):
            probe = base + .66 * (corner-base)
            if not (-.12*width <= probe[0] <= cols+.12*width and 0 <= probe[1] < height):
                return None
        return body

    def _restore_body(self, frame, pts, now, *, tail=False):
        """Khôi phục thân từ LCD chỉ khi phím và hai cột còn thấy trên ảnh mới."""
        if self.anchor is None or not 0 < now - self.anchor[0] <= (.25 if tail else .18):
            return None
        prior = self.anchor[1]
        axis = pts[1] - pts[0]
        width = np.linalg.norm(axis)
        old_width = np.linalg.norm(prior[1] - prior[0])
        length = np.linalg.norm(prior[3] - prior[0])
        if (not .74 * old_width < width < 1.30 * old_width
                or np.dot(axis, prior[1]-prior[0]) < .8 * width * old_width
                or np.linalg.norm(pts[:2].mean(0) - prior[:2].mean(0)) > .55 * length):
            return None
        base = pts.astype(np.float32).copy()
        along = np.float32([-axis[1], axis[0]]) / width
        base[2:] = base[[1, 0]] + along * length
        if tail:
            # Khi chỉ còn phần phím, lấy đáy làm mốc rồi kiểm cả LCD.
            base[2:] = pts[2:]
            base[:2] = pts[[3, 2]] - along * length
        pivot = base[2:].mean(0) if tail else base[:2].mean(0)
        for deg in (0, -3, 3, -6, 6, -10, 10, -15, 15):
            rot = cv2.getRotationMatrix2D((0, 0), deg, 1.)[:, :2]
            corners = np.float32((base-pivot) @ rot + pivot)
            if (corners.min() < 0 or corners[:, 0].max() >= frame.shape[1]
                    or corners[:, 1].max() >= frame.shape[0]):
                continue
            transform = cv2.getAffineTransform(corners[:3], np.float32([[0,0],[40,0],[40,120]]))
            patch = cv2.warpAffine(frame, transform, (40,120))
            if self._whole_panel(patch):
                if tail:
                    lcd = patch[10:30, 8:32, 1]
                    if lcd.mean() > patch[56:94, 6:34, 1].mean() - 15:
                        continue
                return corners
        return None

    def _near_model(self, corners, width):
        x, y, r, b = self.model_hint
        return (min(r-x, b-y) > .6*width and max(r-x, b-y) < 4.4*width
                and np.linalg.norm(corners.mean(0) - [(x+r)/2, (y+b)/2]) < 1.65*width)

    def _crosses_model(self, corners):
        if self.hint is None:
            return False
        x, y, r, b = self.hint
        if np.linalg.norm(corners.mean(0) - [(x+r)/2, (y+b)/2]) > .75 * max(r-x, b-y):
            return False
        dx, dy = np.abs(corners[3] - corners[0])
        return ((b-y > 1.6*(r-x) and dx > 1.6*dy)
                or (r-x > 1.6*(b-y) and dy > 1.6*dx))

    def _confirm_cluster(self, frame, now):
        """Ảnh chọn nén có thể mất màu phím. Xác minh lại ngay khi bắt đầu."""
        previous, self.cluster_at = self.cluster_at, None
        if (self.has_cluster or self.require_columns or self.model_hint is None
                or now - self.selection_at > .35):
            return
        x, y, r, b = self.model_hint
        if min(r-x, b-y) < 30:
            return
        screen = locate_screen(frame, self.reference, self.keys)
        if screen is None or not self._can_restart(screen, False, frame):
            return
        center = screen[1].mean(0)
        if np.linalg.norm(center - [(x+r)/2, (y+b)/2]) > .45 * min(r-x, b-y):
            return
        if previous is not None:
            stamp, prior = previous
            if 0 < now-stamp <= .15 and np.linalg.norm(center-prior) < min(r-x,b-y):
                self.has_cluster = self.check_return = True
        self.cluster_at = now, center

    def _verify_crop(self, frame):
        """Chỉ nối khi vùng gợi ý khớp rõ phím trên đúng một hướng."""
        x, y, r, b = map(int, self.hint)
        w, h = r-x, b-y
        if (min(x, y) < 0 or r > frame.shape[1] or b > frame.shape[0]
                or min(w, h) < 30 or not 1.8 < max(w, h)/min(w, h) < 3.35):
            return None
        corners = np.float32([[x,y],[r,y],[r,b],[x,b]])
        if w > h:
            corners = np.roll(corners, 1, axis=0)
        hits = []
        for pts in (corners, np.roll(corners, 2, axis=0)):
            mat = cv2.getAffineTransform(pts[:3], np.float32([[0,0],[40,0],[40,120]]))
            panel = cv2.warpAffine(frame, mat, (40,120))
            if not self._whole_panel(panel):
                continue
            gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
            score = cv2.matchTemplate(gray[50:112], self.keys[5:43,2:28], cv2.TM_CCOEFF_NORMED)
            if score.max() >= .50 and _red_key(panel):
                hits.append((score.max(), pts, False, panel, False))
        return hits[0] if len(hits) == 1 else None

    def _align_body(self, frame, corners, partial):
        """Đối chiếu trục SAM2, tìm lại phím quanh LCD ngay trên ảnh hiện tại."""
        if self.hint is None:
            return None
        x, y, r, b = self.hint
        w, h = r - x, b - y
        axis = corners[1] - corners[0]
        width = np.linalg.norm(axis)
        if (width < 20 or min(w, h) < .65 * width or (self.hint is self.model_hint and min(w, h) > 2.7 * width)
                or not 1.7 * width < max(w, h) < 4.6 * width):
            return None
        along = np.float32([-axis[1], axis[0]])
        lcd = corners[:2].mean(0) + .55 * along
        center = np.float32([(x+r)/2, (y+b)/2])
        conflict = self._crosses_model(corners)
        if not partial and not conflict:
            return None
        ref = self.keys[5:43, 2:28]
        if ref.std() < 4:
            return None
        candidates = []
        for cross in (axis, along, -along, -axis):
            direction = np.float32([-cross[1], cross[0]])
            if (h > 1.6*w and abs(direction[0]) > 1.4*abs(direction[1])
                    or w > 1.6*h and abs(direction[1]) > 1.4*abs(direction[0])):
                continue
            start = lcd - .55*direction - .5*cross
            if np.linalg.norm(lcd + .94*direction - center) > 1.25*width:
                continue
            best = None
            for ratio in (2.95, 3.18, 2.72, 2.55):
                end = start + ratio*direction
                pts = np.float32([start, start+cross, end+cross, end])
                if (pts.min() < 0 or pts[:, 0].max() >= frame.shape[1]
                        or pts[:, 1].max() >= frame.shape[0]):
                    continue
                mat = cv2.getAffineTransform(pts[:3], np.float32([[0,0],[39,0],[39,119]]))
                panel = cv2.warpAffine(frame, mat, (40,120))
                if not _key_cluster(panel) or not -28 < _warm(panel[56:102, 5:35]) < 7:
                    continue
                gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
                lower = gray[58:98, 6:34]
                if (lower.mean() < 105 or gray[13:30, 10:30].mean() > lower.mean()-20
                        or min(lower[:, :7].std(), lower[:, -7:].std()) < 5):
                    continue
                score = cv2.matchTemplate(gray[50:112], ref, cv2.TM_CCOEFF_NORMED).max()
                if score >= (.43 if conflict else .21) and (best is None or score > best[0]):
                    best = score, pts, False, panel, False
            if best is not None:
                candidates.append(best)
        if len(candidates) == 1:
            return candidates[0]
        if candidates:
            candidates.sort(key=lambda item: item[0], reverse=True)
            if candidates[0][0] >= .50 and candidates[0][0] - candidates[1][0] >= .12:
                return candidates[0]
        return None

    def _can_restart(self, best, part, frame):
        if part or best[4] or not self._whole_panel(best[3]):
            return False
        panel = best[3]
        if _warm(panel[56:102, 5:35]) < -14:
            # Khi phải bù màu sau mất dấu, đòi thêm LCD thật. Vệt đèn
            # nối với hộp trắng cũng có thể tạo hai cột cạnh giống phím.
            lcd = panel[12:32, 10:30, 1].mean()
            if lcd > 190 or lcd > panel[56:102, 5:35, 1].mean() - 15:
                return False
        pts = best[1]
        # Không dùng viền nội suy ngoài ảnh để xác minh LCD và hàng phím.
        x, y, w, h = cv2.boundingRect(pts.astype(np.float32))
        visible = max(0, min(x+w, frame.shape[1])-max(0,x)) * max(0, min(y+h, frame.shape[0])-max(0,y))
        return visible >= .85 * w * h

    @staticmethod
    def _body_color_matches(panel):
        """Ước lượng ám xanh từ hai viền sáng, không sửa mẫu hoặc ảnh nguồn."""
        bias = _warm(panel[56:102, 5:35])
        if bias >= -14:
            return bias <= 14
        rims = (panel[58:98, 2:7], panel[58:98, 33:38])
        left, right = (_warm(rim) for rim in rims)
        if max(left, right) > -8 or abs(left - right) > 12:
            return False
        if any(rim.mean() < 100 for rim in rims):
            return False
        correction = min(24., -(left + right) / 2)
        return abs(bias + correction) <= 10

    def _whole_panel(self, panel):
        """Yêu cầu cả phím đỏ lẫn hai cột phím dưới của mẫu ban đầu."""
        if panel is None or not _key_cluster(panel):
            return False
        if not self._body_color_matches(panel):
            return False
        gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
        if min(gray[58:96, j:j+7].std() for j in (6, 27)) < 4:
            return False
        ref = self.keys[5:43, 2:28]
        if ref.std() < 4:
            return False
        scores = cv2.matchTemplate(gray[50:112], ref, cv2.TM_CCOEFF_NORMED)
        return cv2.minMaxLoc(scores)[1] >= .24

    def update(self, frame, now, fresh, blocked):
        """Chỉ xác nhận lại sau hai ảnh khác nhau, không kế thừa ô từ SAM2."""
        if self.selection_at is None:
            self.selection_at = now
        if blocked:
            self.cluster_at = None
            self.body_size = self.continuous_at = None
            self.return_pending = None
            self.tail = self.key_patch = self.tail_start = None
            self.side = None
            self.covered_until = 0.0
            self.last = self.pending = self.visible = None
            self.key_anchor = self.anchor = self.verified_at = None
            self.independent = False
            return None
        if not fresh:
            return self.visible if self.last and now - self.last[0] < 0.15 else None
        # Chỉ hai lần xác minh liên tiếp sau khi mất vật mới được
        # dùng để mở khóa. Không dùng lại tâm LCD trước lúc mất.
        self._confirm_cluster(frame, now)
        returning = self.needs_confirmation(now)
        if returning:
            self.last = None
            self.pending = self.return_pending
        self.return_pending = None
        self.visible = None
        self.independent = False
        recent = self.last[1] if self.last and now - self.last[0] < 0.15 else None
        # Bằng chứng một phần chỉ được nối từ lần gần nhất thấy đủ bàn phím.
        self.allow_glare = (self.check_return and self.full_at is not None
                            and 0 < now - self.full_at <= .8 and not returning)
        allow_partial = self.anchor is not None and now - self.anchor[0] < 0.45
        self.hint = self.model_hint
        if (self.check_return and recent is not None and self.anchor is not None
                and 0 < now - self.anchor[0] < .35):
            old = self.anchor[1]
            width = np.linalg.norm(old[1] - old[0])
            # Mô hình mất hoặc trùm cả nền: chỉ dùng thân vừa thấy làm
            # mốc tìm kiếm. Mọi ô mới vẫn phải khớp phím trên ảnh mới.
            if self.hint is None or not self._near_model(old, width):
                self.hint = None
        best = self._best(
            _panels(frame, recent if allow_partial else None), frame.shape, recent
        )
        # Ưu tiên bàn phím đủ hàng khi đường bao chỉ chứa LCD.
        if best is None or best[4]:
            rotated = (
                c
                for c in rotated_panels(frame, self.keys, recent)
                if not (recent is not None and allow_partial
                        and not self._crosses_model(self.anchor[1])
                        and self._crosses_model(c[0]))
                and _key_cluster(c[1]) and _keyboard(_features(c[1])[0])
            )
            full = self._best(rotated, frame.shape, recent)
            if full is not None:
                # Không đảo đầu phím 180 độ trong một nhịp khi dò mẫu xoay.
                # Để bộ dò LCD xác minh độc lập nếu hướng thay đổi đột ngột.
                if self.check_return and recent is not None and allow_partial:
                    old = self.anchor[1]
                    axis = full[1][1] - full[1][0]
                    prior = old[1] - old[0]
                    # Mẫu bị cắt ở biên hoặc phình lên do nền không đủ
                    # tin cậy để phủ quyết hướng mới.
                    width = np.linalg.norm(prior)
                    if (old.min() > 2 and old[:, 0].max() < frame.shape[1] - 3
                            and old[:, 1].max() < frame.shape[0] - 3
                            and .75 * width < np.linalg.norm(axis) < 1.3 * width
                            and np.dot(axis, prior) < -.8 * np.linalg.norm(axis) * width):
                        full = None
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
        if best is None and self.check_return:
            best = locate_screen(frame, self.reference, self.keys, verify=self._whole_panel)
            screen_hit = best is not None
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
            if (self.check_return and best is not None
                    and self._corner_jump(best[1], frame.shape, recent)):
                best = None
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
        if (self.check_return and self.hint is None and recent is not None
                and self.anchor is not None and 0 < now - self.anchor[0] <= 1.1):
            # Khi đã đổi hướng, chỉ so kích thước và vùng lân cận.
            previous = self.anchor[1]
            radius = 1.15 * np.linalg.norm(previous[1] - previous[0])
            self.hint = (*(recent - radius), *(recent + radius))
        if (self.hint is not None and recent is not None and not returning
                and self.anchor is not None and 0 < now - self.anchor[0] <= 1.1
                and bridge is None):
            source = best
            if (self.hint is not self.model_hint and source is not None
                    and len(source) == 5 and not source[4]):
                # Khi thiếu SAM2, hướng cũ không được phủ quyết vòng xoay.
                # Chỉ thử lại nếu LCD trên ảnh mới cũng khớp phím.
                prior = self.anchor[1][1] - self.anchor[1][0]
                axis = source[1][1] - source[1][0]
                if abs(np.dot(axis, prior)) < .70 * np.linalg.norm(axis) * np.linalg.norm(prior):
                    screen = locate_screen(frame, self.reference, self.keys)
                    if screen is not None:
                        source = screen
            if source is None or (followed and part):
                source = locate_screen(frame, self.reference, self.keys)
            aligned = None
            if source is not None and len(source) == 5:
                aligned = self._align_body(frame, source[1], source[4])
            if aligned is None and self.hint is self.model_hint and (
                    best is None or self._crosses_model(best[1])
                    or np.linalg.norm(best[1][1] - best[1][0]) > 1.3 * min(
                        self.hint[2]-self.hint[0], self.hint[3]-self.hint[1])):
                aligned = self._verify_crop(frame)
            if aligned is not None:
                best = aligned
                self.side = None
                self.covered_until = 0.
                part = screen_hit = False
                followed = True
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
        if returning and (followed or bridge is not None or not self._can_restart(best, part, frame)):
            self.pending = None
            return None
        if (self.check_return and not self.glared and not part and not followed
                and not best[4] and _plain_lid(best[3])):
            if not self.allow_glare or recent is None or not self._whole_panel(best[3]):
                self.pending = None
                return None
            # Ô nối không được gia hạn mốc xác minh và mẫu thân.
            followed = True
        pts = best[1]
        center = pts.mean(axis=0)
        length = np.linalg.norm(pts[2] - pts[1])
        # Đường chéo từ tay tới vệt sáng không thể dài gấp đôi thân
        # vừa xác minh mà chiều rộng vẫn gần như không đổi.
        if self.check_return and part and not followed and self.anchor is not None:
            stamp, prior = self.anchor[:2]
            if (0 <= now - stamp < .25
                    and length > 1.65 * np.linalg.norm(prior[3] - prior[0])
                    and np.linalg.norm(pts[1] - pts[0]) < 1.35 * np.linalg.norm(prior[1] - prior[0])):
                return None
        if best[2] and (
            recent is None or np.linalg.norm(center - recent) > length * 0.8
        ):
            return None
        if not any(
            prev
            and 0 < now - prev[0] < 0.18
            and np.linalg.norm(center - prev[1]) < length * 0.8
            for prev in (self.last, self.pending)
        ):
            self.last = self.key_anchor = self.anchor = None
            self.pending = now, center
            if returning:
                self.return_pending = self.pending
            return None
        # Khi vật chắn đi ngang, chỉ mở rộng lại ô sau khi thấy ổn định
        # phần thân. Không giữ vị trí cũ hoặc vẽ khi thiếu bằng chứng.
        if recent is None:
            self.covered_until = 0.0
        if (self.check_return and part and followed and self.anchor is not None
                and length < .8 * np.linalg.norm(self.anchor[1][3] - self.anchor[1][0])):
            restored = self._restore_body(frame, pts, now, tail=True)
            if restored is not None:
                pts = restored
                center = pts.mean(axis=0)
        if (screen_hit or (self.check_return and not part and not followed)) and best[4]:
            restored = self._restore_body(frame, pts, now) if self.check_return else None
            if restored is None and self.check_return and screen_hit:
                restored = self._clipped_body(frame, pts, best[3], now)
            if restored is None:
                if screen_hit:
                    self.covered_until = now + 0.48
            else:
                pts = restored
                center = pts.mean(axis=0)
                self.covered_until = 0.
                followed = True
        # Bỏ trạng thái che ngay khi thấy lại thân và mẫu phím.
        # Ô toàn thân cũ không phải bằng chứng cho ảnh hiện tại.
        if (now < self.covered_until and self.check_return
                and not part and not best[4] and self._whole_panel(best[3])):
            self.covered_until = 0.0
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
            if self.check_return:
                self.full_at = now
            previous = self.side
            self.side = None
            if (
                self.has_cluster
                and abs(pts[2, 0] - pts[1, 0]) > 0.94 * length
                and _key_cluster(best[3])
            ):
                self.side = SideView(now, pts, best[3], previous)
        if self.check_return:
            if not part and not best[4] and not followed and bridge is None:
                pts = self._steady_body(frame, pts, now)
                center = pts.mean(axis=0)
            if self.independent:
                self.continuous_at = now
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
