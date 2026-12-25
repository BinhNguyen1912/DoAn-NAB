"""Hiệu chỉnh ánh sáng và nối ngắn cho điều khiển ngược sáng.

Chỉ dùng bản tăng sáng để xác minh bàn phím. Mẫu nối lấy từ ảnh gốc,
không thay đổi ảnh đầu vào SAM 2 hoặc học từ các ô tạm.
"""
import cv2
import numpy as np

from src.panel_backlit import BacklitPanel, _consistent, _find, _key_cluster, _plain_rows, _warm
from src.panel_edge import SideView, locate


def _estimate(frame, box, previous):
    x, y, r, b = box
    patch = frame[max(0, y):b:4, max(0, x):r:4]
    if patch.size < 60:
        return previous
    blue, green, red = cv2.split(patch)
    neutral = green[(cv2.absdiff(red, blue) < 16) & (green > 47) & (green < 205)]
    if neutral.size < green.size * .22:
        return previous
    goal = min(1.55, max(1., 132 / float(np.median(neutral))))
    return previous + .32 * (goal - previous)


class AdaptivePanel(BacklitPanel):
    bridge_seconds = 7 / 30

    def __init__(self, box):
        super().__init__(box)
        self.gain = self.estimate = 1.
        self.dim_start = self.dark = False
        self.start_time = None
        self.region = tuple(map(int, box))
        self.confirmed_at = self.candidate = None
        self.pattern = self.corners = self.display = None
        self.display_at = self.interior = None

        self.side_view = self.edge_center = None
        self.retry_dark = False
        self.next_probe = None
        self.edge_axis = self.edge_at = None

    @classmethod
    def probe_selection(cls, frame, patch, box):
        """Chỉ thử lại khi ảnh tối chứa đúng một bàn phím có thể đối chiếu."""
        level = patch.mean() if min(patch.shape[:2]) >= 35 else 0
        if not 52 < level < 105:
            return None
        # Ảnh hơi tối có thể mất nét phím sau khi nén. Chỉ thử một
        # mức sáng ở lúc chọn, vẫn cần một mẫu gốc và hai ảnh xác nhận.
        gain = 1.48 if level < 80 else 1.24
        panel = cls.create(cv2.convertScaleAbs(patch, alpha=gain), box)
        if panel is not None:
            panel.seed(cv2.convertScaleAbs(frame, alpha=gain))
            if panel.initial is not None:
                panel.retry_dark = level < 80
                return panel
        return None

    def probe(self, frame, now, fresh, blocked):
        # Sau đợt đầu chỉ dò lại gần ô chọn khi còn mẫu gốc.
        if blocked:
            if self.template is not None:
                return self.update(frame, now, fresh, True)
            self.pending = self.candidate = None
            return None
        if not fresh:
            return None
        # Khi đã thấy dấu hiệu khớp, kiểm tra ngay ảnh kế tiếp trong
        # cửa sổ xác nhận. Nếu không, chỉ bắt đầu lượt dò mới sau 200 ms.
        if self.template is None:
            if self.next_probe is not None and now < self.next_probe and self.pending is None:
                return None
            if self.started is not None and (self.attempts >= 6 or now - self.started > .65):
                self.attempts = 0
                self.started = now
                self.next_probe = now
            if self.next_probe is not None:
                self.next_probe = now + .2
            if self.pending is not None and now - self.pending[0] > .22:
                self.pending = None
        hit = self.update(frame, now, True, False)
        if hit is None and self.template is None and self.pending and self.pending[0] != now:
            self.pending = None
        return hit

    def _expose(self, frame, now, age):
        first = self.start_time is None
        if first:
            self.start_time = now
            self.dim_start = self.dark = _estimate(frame, self.region, 1.) > 1.045
            self.estimate = 1.28 if self.dark else 1.
        if first or age <= 8 / 30:
            # Khi vỏ bị cắt, LCD tối có thể chiếm gần hết phần còn lại.
            x, y, r, b = self.region
            if first or self.dim_start or (min(x, y) > 0 and r < frame.shape[1] and b < frame.shape[0]):
                self.estimate = _estimate(frame, self.region, self.estimate)
            # Hai ngưỡng khác nhau để tránh đổi chế độ liên tục.
            if self.estimate >= 1.14:
                self.dark = True
            elif self.estimate <= 1.04:
                self.dark = False
            self.gain = max(1.24, min(self.estimate, 1.48)) if self.dark else 1.
        elif age > .4:
            self.gain = 1.28 if self.dark else 1.
        if self.retry_dark and self.dark:
            self.gain = 1.48
        return cv2.convertScaleAbs(frame, alpha=self.gain) if self.gain != 1. else frame

    def _bridge(self, frame):
        if self.pattern is None:
            return None
        x, y, r, b = self.region
        h, w = self.pattern.shape
        pad = max(10, int(max(h, w) * .32))
        u, v = max(0, x//2-pad), max(0, y//2-pad)
        search = frame[v*2:b+pad*2:2, u*2:r+pad*2:2]
        if h > search.shape[0] or w > search.shape[1]:
            return None
        gray = cv2.cvtColor(search, cv2.COLOR_BGR2GRAY)
        scores = cv2.matchTemplate(gray, self.pattern, cv2.TM_CCOEFF_NORMED)
        _, score, _, (a, t) = cv2.minMaxLoc(scores)
        # Một khung bị nhòe chỉ được nối khi chính bàn phím còn khớp.
        weak = score < .79
        if weak and (score < .70 or not self.retry_dark or self.template is None):
            return None
        # Khi xoay chéo, phần lớn hình chữ nhật có thể là nền tĩnh.
        # Kiểm tra lại tương quan chỉ trên phần bên trong vỏ.
        crop = gray[t:t+h, a:a+w]
        # Lọc bằng mặt nạ trả về mảng 1D. OpenCV 5.1 cần ảnh 2D có bước hàng hợp lệ.
        current = crop[self.interior].reshape(-1, 1)
        reference = self.pattern[self.interior].reshape(-1, 1)
        if cv2.matchTemplate(current, reference, cv2.TM_CCOEFF_NORMED)[0, 0] < .65:
            return None
        shifted = self.corners + np.float32([(u+a)*2-x, (v+t)*2-y])
        # Hai điều khiển giao nhau có thể cho đỉnh khớp ở phần LCD.
        # Chỉ nối nếu còn thấy phần vỏ trung tính quanh các hàng phím.
        transform = cv2.getAffineTransform(
            shifted[:3].astype(np.float32), np.float32([[0, 0], [40, 0], [40, 120]])
        )
        aligned = cv2.warpAffine(frame, transform, (40, 120))
        if weak and self._similarity(aligned) < .34:
            return None
        keypad = aligned[60:106, 5:35]
        hsv = cv2.cvtColor(keypad, cv2.COLOR_BGR2HSV)
        if cv2.inRange(hsv, (0, 0, 66), (180, 47, 255)).mean() < .55 * 255:
            return None
        return shifted

    @staticmethod
    def _single_key(points, keys):
        """Chỉ chấp nhận một nút giữa và một phản chiếu sát mép vỏ."""
        if points is None or keys is None:
            return False
        transform = cv2.getAffineTransform(
            points[:3].astype(np.float32), np.float32([[0, 0], [40, 0], [40, 120]])
        )
        x, y = cv2.transform(keys[None], transform)[0].T
        middle = (abs(x - 20) <= 4) & (abs(y - 46) <= 4)
        edge = (abs(x - 20) >= 15) & (abs(x - 20) <= 24) & (y >= 14) & (y <= 80)
        return middle.sum() == 1 and edge.sum() == 1

    def _resolve_reflection(self, found, now):
        # Một viền phản sáng có thể tạo thêm nút giả khi vật xoay nhanh.
        if self.last is None or self.template is None or not 0 < now-self.last[0] <= .10:
            return None
        good, other = sorted(found, key=lambda item: self._similarity(item[1]), reverse=True)
        pts, panel, center, length = good
        if (self._similarity(panel) < .43 or self._similarity(other[1]) > .2
                or other[3] < 1.65*length or not .76*length < self.last[2] < 1.22*length
                or np.linalg.norm(center-self.last[1]) > .31*length or not _key_cluster(panel)):
            return None
        if min(panel[58:100, col:col+7, 1].std() for col in (5, 28)) < 7:
            return None
        mat = cv2.getAffineTransform(pts[:3], np.float32([[0, 0], [40, 0], [40, 120]]))
        x, y = cv2.transform(np.float32([[other[2]]]), mat)[0, 0]
        if not (14 <= y <= 104 and (-5 <= x <= 8 or 32 <= x <= 45)):
            return None
        return pts, panel, center, length

    def _edge(self, frame, age):
        if (not 0 <= age <= .75 or self.corners is None or self.template is None
                or self.head is not None):
            return None
        # Không bật lại một ô đơn lẻ sau một khoảng dài không thấy phím.
        if age > self.bridge_seconds and (
                self.edge_at is None or not 0 < self.display_at - self.edge_at <= .12):
            return None
        a, b, _, end = self.corners
        center = (a + b) / 2 + .383 * (end - a)
        axis = b - a if self.edge_axis is None else self.edge_axis
        # Chỉ dịch vùng tìm kiếm, không dịch mẫu gốc.
        if (self.edge_axis is not None and self.edge_center is not None
                and 0 < self.display_at - self.edge_at <= .12):
            delta = self.edge_center - center
            distance = np.linalg.norm(delta)
            if distance > np.linalg.norm(axis):
                center += delta * (.8*np.linalg.norm(axis) / distance)
        hit = locate(frame, center, axis, self.template, self.side_view, self.display_at)
        if hit is not None:
            # Chỉ giữ hướng xoay, không tích lũy sai số kích thước hay vị trí.
            direction = hit[1] - hit[0]
            self.edge_center = (hit[0]+hit[1])/2 + .383*(hit[3]-hit[0])
            self.edge_at = self.display_at
            self.edge_axis = direction * (np.linalg.norm(b-a) / np.linalg.norm(direction))
        else:
            self.edge_at = self.edge_axis = None
        return hit

    def _relit_pose(self, frame, age):
        """Thử lại phím trên ảnh đổi sáng, không cập nhật mẫu hoặc mốc tin cậy."""
        if (not 0 < age <= .14 or self.template is None or self.corners is None
                or self.head is not None or self.pending is not None):
            return None
        previous = self.corners
        length = np.linalg.norm(previous[3] - previous[0])
        alternate = cv2.convertScaleAbs(frame, alpha=1.24) if self.gain == 1. else frame
        result = None
        for pts, patch, _ in _find(alternate, .46):
            size = np.linalg.norm(pts[3] - pts[0])
            if not (_consistent(patch) and _key_cluster(patch) and not _plain_rows(patch)
                    and _warm(patch[60:95, 5:35]) < 9 and self._similarity(patch) >= .36):
                continue
            if (result is not None or not .68 * length < size < 1.45 * length
                    or np.linalg.norm(pts.mean(0) - previous.mean(0)) > .55 * length):
                return False
            result = pts
        return result

    def _steady(self, hit, age, previous_display=None):
        """Lọc kích thước và góc nhỏ quanh tâm mới, không làm trễ vị trí."""
        if self.corners is None or not 0 < age <= .11 or self.head is not None:
            return hit
        old = self.corners if previous_display is None else previous_display
        along = hit[3] - hit[0]
        prior = old[3] - old[0]
        length = np.linalg.norm(along)
        prev = np.linalg.norm(prior)
        width = np.linalg.norm(hit[1] - hit[0])
        if (length < 2.3 * width or not .75 * length < prev < 1.33 * length
                or np.linalg.norm(hit.mean(0) - old.mean(0)) > .45 * length):
            return hit
        cosine = np.dot(along, prior) / (length * prev)
        if cosine < .90:
            return hit
        weight = .60 if cosine > .97 else .36
        return hit + weight * ((old - old.mean(0)) - (hit - hit.mean(0)))

    def update(self, frame, now, fresh, blocked):
        if blocked:
            self.pattern = self.corners = self.candidate = self.display = None
            self.side_view = self.edge_center = None
            self.confirmed_at = self.edge_at = self.edge_axis = None
            return super().update(frame, now, fresh, True)
        age = now - self.confirmed_at if self.confirmed_at is not None else float('inf')
        recent = 0 <= age <= self.bridge_seconds
        if not fresh:
            valid = recent or (self.edge_axis is not None and 0 <= age <= .75)
            if valid and self.display is not None and 0 <= now - self.display_at < .12:
                return self.display
            return None

        previous_display = self.display
        self.display = None
        self.display_at = now
        hit = super().update(self._expose(frame, now, age), now, True, False)
        # BacklitPanel xóa last nếu có nhiều ứng viên. Không dùng mẫu
        # cục bộ để tự chọn một vật sau khi danh tính bị mơ hồ.
        if self.ambiguous:
            # Hai điểm đỏ có thể cùng nằm trên một vỏ. Chỉ nối theo
            # ảnh đã khớp độc lập, không học lại hay gia hạn thời gian.
            aligned = self._bridge(frame) if recent else None
            if self._single_key(aligned, self.conflicting_keys):
                self.display = aligned
                return aligned
            self.side_view = self.edge_center = None
            self.confirmed_at = self.candidate = self.pattern = self.corners = None
            return None
        if hit is not None:
            x, y, w, h = cv2.boundingRect(hit.astype(np.float32))
            box = max(x, 0), max(y, 0), min(x+w, frame.shape[1]), min(y+h, frame.shape[0])
            left, top, right, bottom = self.region
            visible_area = (box[2]-box[0]) * (box[3]-box[1])
            if (box[2] <= box[0] or box[3] <= box[1] or
                    recent and visible_area > 2.4*(right-left)*(bottom-top)):
                hit = None
        if hit is None:
            self.candidate = None
            if recent:
                self.display = self._bridge(frame)
            if self.display is None:
                relit = self._relit_pose(frame, age)
                if relit is False:
                    self.side_view = self.edge_center = self.edge_axis = None
                    self.corners = self.pattern = self.confirmed_at = None
                    return None
                self.display = relit
            if self.display is None:
                self.display = self._edge(frame, age)
            else:
                self.display = self._steady(self.display, age, previous_display)
            return self.display

        if (self.dim_start or self.dark) and not recent and now-self.start_time >= 5/30:
            if (self.candidate is None or not 0 < now-self.candidate[0] <= 5/30
                    or np.linalg.norm(np.subtract(box, self.candidate[1])) >= 1.1*max(w, h)):
                self.candidate = now, box
                if self.edge_axis is not None:
                    self.display = self._edge(frame, age)
                return self.display
        self.candidate = None
        shown = self._steady(hit, age, previous_display)
        self.confirmed_at = now
        self.region = box
        self.edge_axis = self.edge_at = None
        self.edge_center = None
        self.side_view = SideView.capture(frame, now, hit) if self.head is None else None
        self.corners = hit.copy()
        self.display = shown
        x, y, r, b = box
        gray = cv2.cvtColor(frame[y:b:2, x:r:2], cv2.COLOR_BGR2GRAY)
        mask = np.zeros(gray.shape, np.uint8)
        cv2.fillConvexPoly(mask, np.rint((hit - [x, y])/2).astype(np.int32), 1)
        self.interior = cv2.erode(mask, np.ones((3, 3), np.uint8)).astype(bool)
        usable = min(gray.shape) >= 12 and self.interior.sum() >= 100
        self.pattern = gray if usable and gray[self.interior].std() >= 16 else None
        return shown
