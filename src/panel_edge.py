"""Nhận lại điều khiển khi LCD lóa bằng nút nguồn và bàn phím gốc."""
import cv2
import numpy as np


def _buttons(frame, anchor, width):
    pad = int(width * 2.1)
    x, y = np.maximum(0, np.int32(anchor) - pad)
    r, b = np.int32(anchor) + pad
    roi = frame[y:b:2, x:r:2]
    if not roi.size:
        return
    blue, green, red = cv2.split(roi.astype(np.int16))
    mask = ((red-green > 22) & (red-blue > 17) & (red-2*green+blue > 16) & (blue > 40))
    for contour in cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        area = cv2.contourArea(contour)*4
        if not .009*width**2 < area < .14*width**2:
            continue
        (a, t), (h, w), _ = cv2.minAreaRect(contour)
        if min(w, h) < .036*width or area < 1.65*w*h:
            continue
        center = np.float32([x+2*a, y+2*t])
        if np.linalg.norm(center-anchor) <= 1.65*width:
            yield center


def _match(gray, center, angle, width, ref):
    best = .39
    transform = None
    for delta in range(-25, 26, 5):
        for scale in (.78, .88, .98, 1.08, 1.18):
            mat = cv2.getRotationMatrix2D((0, 0), angle + delta, 40 / (width*scale))
            # Chỉ nội suy vùng chứa phím, không xoay toàn bộ ảnh.
            mat[:, 2] = [17, -11] - mat[:, :2] @ center
            patch = cv2.warpAffine(gray, mat, (34, 46))
            _, score, _, pos = cv2.minMaxLoc(
                cv2.matchTemplate(patch, ref, cv2.TM_CCOEFF_NORMED)
            )
            if score > best:
                best = score
                transform = mat
                x, y = pos
                matched = patch[y:y+38, x:x+26]
    if transform is None:
        return None
    # Giới hạn độ lệch ±4 điểm quanh vị trí mẫu so với nút nguồn.
    # Phải khớp từng cột để không ghép phím với nút của vật bên cạnh.
    for j in (0, 19):
        column = matched[:, j:j+7]
        if column.std() < 4 or cv2.matchTemplate(
                column, ref[:, j:j+7], cv2.TM_CCOEFF_NORMED)[0, 0] < .18:
            return None
    transform[:, 2] += [3, 57]
    return transform


def _button_shell(panel):
    """Nút đỏ phải nằm giữa hai dải vỏ, không nằm trên cả mảng da tay."""
    for col in (3, 28):
        blue, green, red = cv2.split(panel[39:53, col:col+9].astype(np.int16))
        if ((green > 45) & (red-blue < 22) & (red-green < 16)).mean() < .45:
            return False
    return True


def locate(frame, anchor, axis, ref, side_view=None, now=None):
    """Không dùng kết quả tạm làm mẫu hay khởi động lại đồng hồ xác nhận."""
    width = float(np.linalg.norm(axis))
    if width < 30 or ref is None:
        return None
    angle = float(np.rad2deg(np.arctan2(axis[1], axis[0])))
    candidates = list(_buttons(frame, anchor, width))
    if not candidates and side_view is not None and now is not None and side_view.lcd_used:
        return side_view.exit_shell(frame, now)
    if not 1 <= len(candidates) <= 5:
        if side_view is not None:
            side_view.last = None
        return None
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    result = None
    for center in candidates:
        mat = _match(gray, center, angle, width, ref)
        if mat is None:
            continue
        panel = cv2.warpAffine(frame, mat, (40, 120))
        blue, green, red = cv2.split(panel[53:102, 5:35].astype(np.int16))
        if ((abs(red-blue) < 28) & (green > 55)).mean() < .62:
            continue
        # Cột giữa cũng có trên điều khiển khác. Phải thấy cả hai cột ngoài.
        if min(panel[58:99, col:col+7, 1].std() for col in (5, 28)) < 4:
            continue
        if not _button_shell(panel):
            continue
        # Không chọn giữa hai bàn phím tương tự hoặc nối sang nút cam.
        blue, green, red = cv2.split(panel[39:53, 13:27].astype(np.int16))
        if ((red-green > 20) & (red-2*green+blue > 16)).sum() < 12:
            continue
        if result is not None:
            if side_view is not None:
                side_view.last = None
            return None
        rect = np.float32([[[0, 0], [40, 0], [40, 120], [0, 120]]])
        result = cv2.transform(rect, cv2.invertAffineTransform(mat))[0]
    # Không thử mẫu ngắn hạn nếu hai bàn phím đã cùng khớp phía trên.
    if result is None and side_view is not None and now is not None:
        return side_view.follow(frame, now)
    return result



def _detail(panel):
    gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY).astype(np.float32)
    return cv2.GaussianBlur(gray, (3, 3), 0) - cv2.GaussianBlur(gray, (11, 11), 0)



def _visible_band(inverse, shape, x, y, right, bottom):
    corners = np.float32([[[x, y], [right-1, y], [right-1, bottom-1], [x, bottom-1]]])
    points = cv2.transform(corners, inverse)[0]
    return bool(np.all(points >= 0) and np.all(points < np.array(shape[:2][::-1]) - 1))


def _blurred_pose(frame, corners, anchor, center, ref):
    """Xác minh đồng thời chi tiết phím và viền của phần vỏ còn thấy."""
    best = None
    dst = np.float32([[12, 0], [52, 0], [52, 120]])
    for angle in range(-32, 33, 4):
        rotation = cv2.getRotationMatrix2D((0, 0), angle, 1.)[:, :2]
        for scale in (.9, .96, 1., 1.06):
            pts = np.float32((corners-anchor) @ rotation * scale + center)
            mat = cv2.getAffineTransform(pts[:3], dst)
            panel = cv2.warpAffine(frame, mat, (64, 128))
            blue, green, red = cv2.split(panel.astype(np.float32))
            tint = abs(red-blue)
            neutral = ((tint[51:104, 18:46] < 20) & (green[51:104, 18:46] > 50)).mean()
            if neutral < .67 or green[51:104, 18:46].std() > 25:
                continue
            inverse = cv2.invertAffineTransform(mat)
            if not _visible_band(inverse, frame.shape, 20, 111, 44, 128):
                continue
            tail = abs(green[111:117, 20:44].mean(0)-green[123:128, 20:44].mean(0)).mean()
            if tail < 18:
                continue
            left = right = 0.
            if _visible_band(inverse, frame.shape, 6, 53, 18, 101):
                left = abs(green[53:101, 13:18].mean(1)-green[53:101, 6:11].mean(1)).mean()
            if _visible_band(inverse, frame.shape, 46, 53, 59, 101):
                right = abs(green[53:101, 46:51].mean(1)-green[53:101, 54:59].mean(1)).mean()
            if max(left, right) < 13:
                continue
            detail = _detail(panel[:, 12:52])[57:103, 3:37]
            _, score, _, (x, y) = cv2.minMaxLoc(
                cv2.matchTemplate(detail, ref, cv2.TM_CCOEFF_NORMED)
            )
            if score < .25:
                continue
            patch = detail[y:y+38, x:x+26]
            if any(patch[:, j:j+7].std() < .33 or cv2.matchTemplate(
                    patch[:, j:j+7], ref[:, j:j+7],
                    cv2.TM_CCOEFF_NORMED)[0, 0] < .21 for j in (0, 19)):
                continue
            # Phím là bằng chứng chính. Viền giúp chọn góc khi LCD khuất.
            quality = score + .005 * (min(tail, 35) + min(left, 30) + min(right, 30))
            if best is None or quality > best[0]:
                best = quality, pts
    return best[1] if best is not None else None




def _lcd_at_edge(frame, corners, anchor, center):
    """Xác nhận LCD còn thấy, nút nguồn và phần thân khi bàn phím nhòe."""
    best = None
    dst = np.float32([[0, 0], [40, 0], [40, 120]])
    for angle in range(-64, 65, 3):
        rotation = cv2.getRotationMatrix2D((0, 0), angle, 1.)[:, :2]
        for scale in (.92, 1., 1.08):
            pts = np.float32((corners-anchor) @ rotation * scale + center)
            if not frame.shape[1] - 10 < pts[:, 0].max() < frame.shape[1] + 24:
                continue
            mat = cv2.getAffineTransform(pts[:3], dst)
            # Cả LCD, bốn phía viền và phần bàn phím dùng để kiểm phải trong ảnh.
            inverse = cv2.invertAffineTransform(mat)
            bands = ((12, 13, 28, 31), (4, 11, 9, 32), (31, 11, 36, 32),
                     (10, 4, 30, 8), (10, 33, 30, 37), (14, 41, 26, 52), (6, 57, 34, 106))
            if not all(_visible_band(inverse, frame.shape, *band) for band in bands):
                continue
            panel = cv2.warpAffine(frame, mat, (40, 120)).astype(np.int16)
            blue, gray, red = cv2.split(panel)
            screen = gray[13:31, 12:28]
            rim = [gray[11:32, 4:9].mean(), gray[11:32, 31:36].mean(),
                   gray[4:8, 10:30].mean(), gray[33:37, 10:30].mean()]
            contrast = np.median(rim) - screen.mean()
            if min(rim) - screen.mean() < 11 or contrast < 22 or screen.std() > 11:
                continue
            key = np.s_[41:52, 14:26]
            red_key = (red[key]-gray[key] > 13) & (red[key]-2*gray[key]+blue[key] > 12)
            neutral = ((abs(red-blue)[57:106, 6:34] < 22) & (gray[57:106, 6:34] > 45)).mean()
            if red_key.mean() < .5 or neutral < .86:
                continue
            score = contrast - .45*screen.std()
            if best is None or score > best[0]:
                best = score, pts
    return best[1] if best is not None else None



def _shell_exit(frame, corners):
    """Hai cạnh song song, vệt sáng và màu nút còn lộ khi vật rời khung."""
    matches = []
    a, b, _, end = corners
    width = np.linalg.norm(b - a)
    direction = (a - end) / np.linalg.norm(a - end)
    x, y = np.maximum(0, np.int32(corners.min(0) - width))
    r, t = np.int32(corners.max(0) + width)
    if x >= frame.shape[1] or y >= frame.shape[0]:
        return None
    gray = cv2.cvtColor(frame[y:t, x:r], cv2.COLOR_BGR2GRAY)
    lines = cv2.HoughLinesP(
        cv2.Canny(gray, 25, 55),
        1,
        np.pi / 180,
        25,
        minLineLength=width * 0.8,
        maxLineGap=8,
    )
    if lines is None:
        return
    edges = []
    for p, q in lines.reshape(-1, 2, 2).astype(np.float32) + [x, y]:
        vec = (q - p) / np.linalg.norm(q - p)
        if vec @ direction < 0:
            p, q, vec = q, p, -vec
        if vec @ direction > 0.94:
            edges.append((p, q, vec))
    if len(edges) > 24:
        return None
    for j, (p, q, u) in enumerate(edges):
        for s, z, v in edges[:j]:
            if u @ v < 0.993:
                continue
            axis = (u + v) / np.linalg.norm(u + v)
            cross = np.array([-axis[1], axis[0]])
            gap = (s - p) @ cross
            if not 0.85 * width < abs(gap) < 1.18 * width:
                continue
            overlap = min(q @ axis, z @ axis) - max(p @ axis, s @ axis)
            if overlap < 0.67 * width:
                continue
            origin = axis * max(q @ axis, z @ axis) + cross * min(p @ cross, s @ cross)
            delta = origin - a
            if np.linalg.norm(delta) > 1.55 * width:
                continue
            side = cross * abs(gap)
            length = axis * np.linalg.norm(a - end)
            pts = np.float32(
                [origin, origin + side, origin + side - length, origin - length]
            )
            mat = cv2.getAffineTransform(
                pts[:3], np.float32([[0, 0], [40, 0], [40, 120]])
            )
            panel = cv2.warpAffine(frame, mat, (40, 95)).astype(np.int16)
            blue, green, red = cv2.split(panel)
            hue = red - 2 * green + blue
            neutral = (abs(red - blue)[20:76, 6:35] < 22).mean()
            gleam = green[15:70, :8].max(1).mean() - green[15:70, 14:31].mean()
            key = np.s_[45:80, 13:34]
            red_signal = (hue[key] > 13) & (red[key] - blue[key] > 6)
            if neutral < 0.88 or gleam < 30 or red_signal.mean() < 0.18:
                continue
            if not 38 < green[27:70, 15:32].mean() < 160:
                continue
            if matches and np.linalg.norm(pts[0] - matches[0][0]) > 0.45 * width:
                return None
            matches.append(pts)
    if matches:
        return np.median(matches, axis=0).astype(np.float32)
    return None


class SideView:
    """Mẫu ngắn hạn từ lần thấy rõ điều khiển nằm ngang, không học từ ô nối."""

    def __init__(self, now, corners, ref, panel):
        self.stamp = self.last = now
        self.corners = corners
        self.ref = ref
        self.panel = panel
        self.recent = None
        self.blur_ref = None
        self.lcd_used = False
        self.lcd_at = None
        self.blur_streak = 0

    @classmethod
    def capture(cls, frame, now, corners):
        a, b, _, end = corners
        width = np.linalg.norm(b-a)
        if (width < 30 or abs(end[0]-a[0]) < 2.1*width
                or min(corners[:, 0].min(), frame.shape[1]-corners[:, 0].max()) > width):
            return None
        mat = cv2.getAffineTransform(corners[:3].astype(np.float32),
                                     np.float32([[0, 0], [40, 0], [40, 120]]))
        panel = cv2.warpAffine(frame, mat, (40, 120))
        ref = _detail(panel)[61:99, 7:33].copy()
        if min(ref[:, j:j+7].std() for j in (0, 19)) < .65 or np.any(panel[61:99, 7:33, 1] == 0):
            return None
        return cls(now, corners.copy(), ref, panel)

    def exit_shell(self, frame, now):
        # Chỉ nối ngay sau khi đã xác minh LCD. Giữ mốc cũ và dừng
        # vĩnh viễn cho mẫu này nếu mất viền hay có vật cạnh tranh.
        last, self.last = self.last, None
        if (not self.lcd_used or self.recent is None or last is None
                or not 0 < now-last <= .075 or now-self.stamp > .57):
            return None
        if self.lcd_at is None or not 0 < now-self.lcd_at <= .08:
            return None
        pts = _shell_exit(frame, self.recent)
        if pts is not None:
            self.last = now
        return pts

    def follow(self, frame, now):
        if self.last is None or not (0 < now-self.last <= .12 and 0 < now-self.stamp <= .49):
            return None
        self.last = None
        a, b, _, end = self.corners
        width = np.linalg.norm(b-a)
        anchor = (a+b)/2 + (46/120)*(end-a)
        centers = list(_buttons(frame, anchor, width))
        used_blur = False
        if self.recent is not None and self.recent[:, 0].max() >= frame.shape[1]:
            recent = self.recent
            key = recent[:2].mean(axis=0) + (46/120)*(recent[3]-recent[0])
            if not 1 <= len(centers) <= 4:
                return None
            result = self._sharp(frame, centers, anchor, width)
            if result is False:
                return None
            if result is None or now-self.stamp > .32:
                blurred = self._blurred(frame, centers, key, width) if now-self.stamp <= .46 else None
                if result is not None and blurred is not None:
                    sharp_key = result[:2].mean(axis=0) + (46/120)*(result[3]-result[0])
                    blur_key = blurred[:2].mean(axis=0) + (46/120)*(blurred[3]-blurred[0])
                    if np.linalg.norm(sharp_key-blur_key) > .22*width:
                        return None
                result = blurred
                used_blur = blurred is not None
                if result is None and self.blur_streak >= 2 and not self.lcd_used and len(centers) == 1:
                    center = centers[0]
                    if np.linalg.norm(center-key) < .65*width:
                        result = _lcd_at_edge(frame, self.corners, anchor, center)
                        self.lcd_used = result is not None
                        if self.lcd_used:
                            self.lcd_at = now
        else:
            if now-self.stamp > .32:
                return None
            result = self._sharp(frame, centers, anchor, width)
        if result is None or result is False:
            return None
        self.last = now
        self.recent = result
        self.blur_streak = self.blur_streak + 1 if used_blur else 0
        return result

    def _blurred(self, frame, centers, anchor, width):
        if self.blur_ref is None:
            kernel = np.full((1, 9), 1 / 9, np.float32)
            softened = cv2.filter2D(self.panel, -1, kernel)
            self.blur_ref = _detail(softened)[61:99, 7:33].copy()
        if min(self.blur_ref[:, j:j+7].std() for j in (0, 19)) < .33:
            return None
        recent_width = np.linalg.norm(self.recent[1]-self.recent[0])
        pose = anchor + (self.recent-anchor) * (width / recent_width)
        matches = []
        for center in centers:
            hit = _blurred_pose(frame, pose, anchor, center, self.blur_ref)
            if hit is not None:
                matches.append((center, hit))
                if len(matches) > 1:
                    return None
        if not matches:
            return None
        center, hit = matches[0]
        if np.linalg.norm(center-anchor) <= .74*width and hit[:, 0].max() >= frame.shape[1]:
            return hit
        return None

    def _sharp(self, frame, centers, anchor, width):
        if not 1 <= len(centers) <= 4:
            return None
        result = None
        for center in centers:
            if np.linalg.norm(center-anchor) > 1.2*width:
                continue
            hit = self._verify(frame, center, anchor)
            if hit is not None:
                if result is not None:
                    return False
                result = hit
        return result

    def _verify(self, frame, center, anchor):
        best = .43
        result = None
        for angle in (0, 3, -3, 6, -6, 9, -9):
            rot = cv2.getRotationMatrix2D((0, 0), angle, 1.)[:, :2]
            pts = np.float32((self.corners-anchor) @ rot + center)
            mat = cv2.getAffineTransform(pts[:3], np.float32([[0, 0], [40, 0], [40, 120]]))
            panel = cv2.warpAffine(frame, mat, (40, 120))
            blue, green, red = cv2.split(panel[53:102, 5:35].astype(np.int16))
            if ((abs(red-blue) < 28) & (green > 55)).mean() < .62:
                continue
            detail = _detail(panel)
            _, score, _, (x, y) = cv2.minMaxLoc(
                cv2.matchTemplate(detail[57:103, 3:37], self.ref, cv2.TM_CCOEFF_NORMED)
            )
            if score <= best:
                continue
            patch = detail[y+57:y+95, x+3:x+29]
            if min(patch[:, j:j+7].std() for j in (0, 19)) < .65:
                continue
            if all(cv2.matchTemplate(patch[:, j:j+7], self.ref[:, j:j+7],
                                     cv2.TM_CCOEFF_NORMED)[0, 0] >= .36 for j in (0, 19)):
                result, best = pts, score
        return result

