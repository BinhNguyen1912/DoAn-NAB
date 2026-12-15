"""Dò phần phím còn thấy trên ảnh gốc khi mất bảng điều khiển đã xác nhận.
Input: ảnh BGR đã cân màu cục bộ, mẫu phím và vị trí gần nhất.
Output: đa giác trên ảnh hiện tại. Không học từ ô tạm hoặc đổi danh tính.
"""

import cv2
import numpy as np


def _candidate(crop, contour, width, keys, small):
    rect = cv2.minAreaRect(contour)
    pts = cv2.boxPoints(rect)
    pts = pts[pts[:, 0].argsort()]
    left, right = pts[:2], pts[2:]
    a, d = sorted(left, key=lambda p: p[1])
    b, e = sorted(right, key=lambda p: p[1])
    u, v = b - a, d - a
    w, h = np.linalg.norm(u), np.linalg.norm(v)
    if not (
        0.68 * width < w < 1.35 * width
        and u[0] > 0.93 * w
        and cv2.contourArea(contour) > 0.52 * w * h
    ):
        return None
    if not (2.48 < h / w < 3.55 if small else 0.82 < h / w < 2.25):
        return None
    # Căn từ đáy để phần tay che phía trên không kéo giãn mẫu.
    top = d - v * (3 * w / h)
    mat = cv2.getAffineTransform(
        np.float32([top, d, e]), np.float32([[0, 0], [0, 120], [40, 120]])
    )
    panel = cv2.warpAffine(crop, mat, (40, 120))
    gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
    start = 50 if small else max(50, round(120 - 40 * h / w) + 3)
    lower = panel[start:111, 5:35].astype(np.int16)
    if abs((lower[:, :, 2] - lower[:, :, 0]).mean()) > 10 or lower.mean() < 155:
        return None
    ref = keys if small else keys[-min(34, 105 - start) :]
    sim = cv2.matchTemplate(gray[start:114], ref, cv2.TM_CCOEFF_NORMED).max()
    if small:
        blue, green, red = cv2.split(panel[39:55, 14:26].astype(np.int16))
        if ((red - green > 16) & (red - 2 * green + blue > 17)).sum() < 18:
            return None
        lcd = gray[14:31, 11:29].mean()
        rim = min(gray[14:31, 2:6].mean(), gray[14:31, 34:38].mean())
        if sim < 0.33 or (rim - lcd < 9 and sim < 0.40):
            return None
    else:
        cover = panel[start - 18 : start - 5, 6:34].astype(np.int16)
        if (cover[:, :, 2] - cover[:, :, 0]).mean() < 20 or sim < 0.34:
            return None
    return np.array([a, b, e, d]), top + 0.5 * u + v * (1.14 * w / h), w


def _split_panel(crop, reference, width, center):
    """Tay che giữa thân. Chỉ vẽ LCD khi còn thấy cả đầu và đuôi cùng trục."""
    mask = cv2.inRange(crop, (175,) * 3, (255,) * 3)
    mask[cv2.absdiff(crop[:, :, 2], crop[:, :, 0]) >= 23] = 0
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    parts = [
        cv2.boundingRect(t)
        for t in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
        if cv2.contourArea(t) > 0.10 * width**2
    ]
    hits = []
    for x, y, w, h in parts:
        if not (0.80 * width < w < 1.24 * width and 0.60 * w < h < 1.32 * w):
            continue
        key = np.array([x + 0.5 * w, y + 1.14 * w])
        if np.linalg.norm(key - center) > 0.65 * width:
            continue
        head = crop[y : y + w, x : x + w]
        gray = cv2.cvtColor(cv2.resize(head, (40, 40)), cv2.COLOR_BGR2GRAY)
        if gray[3:8, 6:34].mean() - gray[14:21, 10:30].mean() < 20:
            continue
        if (
            cv2.matchTemplate(gray[:30], reference[:18], cv2.TM_CCOEFF_NORMED).max()
            < 0.86
        ):
            continue
        for tx, ty, tw, th in parts:
            if not (
                0.82 * w < tw < 1.12 * w
                and abs(tx - x) < 0.22 * w
                and 0.42 * w < th < 1.4 * w
                and 2.85 * w < ty + th - y < 3.52 * w
                and ty - y - h > 0.55 * w
            ):
                continue
            hand = crop[y + h : ty, x + w // 4 : x + 3 * w // 4].astype(np.int16)
            tail = crop[ty : ty + th, tx + tw // 4 : tx + 3 * tw // 4].astype(np.int16)
            if (hand[:, :, 2] - hand[:, :, 0]).mean() < 30 or abs(
                (tail[:, :, 2] - tail[:, :, 0]).mean()
            ) > 9:
                continue
            pts = np.array(
                [[x, y], [x + w - 1, y], [x + w - 1, y + h - 1], [x, y + h - 1]]
            )
            hits.append((pts, key, w))
    return hits[0] if len(hits) == 1 else None


class PanelDetail:
    def __init__(self):
        self.last = None
        self.split_since = None

    def recover(self, frame, now, tracker, scale, offset):
        if tracker.tail is None:
            return None
        stamp, center, axis = tracker.tail
        width = np.linalg.norm(axis) / scale
        if not 0 <= now - stamp <= 2.2 or axis[0] < 0.92 * width * scale:
            return None
        center = center / scale
        if (
            self.last is not None
            and stamp < self.last[0]
            and 0 <= now - self.last[0] <= 0.16
        ):
            _, center, width = self.last
        elif (
            tracker.last is not None
            and stamp < tracker.last[0]
            and now - tracker.last[0] <= 0.12
            and now - stamp < 0.45
            and width < 0.6 * tracker.seed_width / scale
        ):
            center = tracker.last[1] / scale - np.array([0, 0.36 * width])
        elif now - stamp > 0.23:
            return None
        small = width < 0.56 * tracker.seed_width / scale
        x, y = np.maximum(
            0, np.floor(center - width * np.array([1.45, 2.3])).astype(int)
        )
        r, b = np.ceil(center + width * np.array([1.45, 3.1])).astype(int)
        crop = cv2.add(frame[y:b, x:r], offset)
        # Tách ngón tay sát mép vỏ khỏi cụm phím trắng.
        neutral = cv2.absdiff(crop[:, :, 2], crop[:, :, 0]) < 23
        split = False
        for threshold in (175, 195, 158, 135):
            mask = cv2.inRange(crop, (threshold,) * 3, (255,) * 3)
            if not small or threshold == 135:
                mask[~neutral] = 0
            match = self._search(mask, crop, width, tracker.keys, small, x, y, center)
            if match is False:
                return None
            if match is not None:
                break
        else:
            # Chỉ nối rất ngắn nếu không đọc được phím dưới tay.
            split = True
            if small or (
                self.split_since is not None and now - self.split_since > 0.18
            ):
                return None
            match = _split_panel(crop, tracker.reference, width, center - (x, y))
            if match is None:
                return None
            pts, key, w = match
            match = pts + (x, y), key + (x, y), w
        pts, key, w = match
        if not split:
            self.split_since = None
        elif self.split_since is None:
            self.split_since = now
        self.last = now, key, w
        output = np.zeros(frame.shape[:2], np.uint8)
        cv2.fillConvexPoly(output, pts.astype(np.int32), 1)
        x, y, w, h = cv2.boundingRect(output)
        return (x, y, x + w, y + h), output.astype(bool)

    @staticmethod
    def _search(mask, crop, width, keys, small, x, y, center):
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
        found = []
        for contour in cv2.findContours(
            mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )[0]:
            if cv2.contourArea(contour) < 0.35 * width**2:
                continue
            match = _candidate(crop, contour, width, keys, small)
            if match is None:
                continue
            pts, key, w = match
            if np.linalg.norm(key + (x, y) - center) < width * 1.10:
                found.append((pts + (x, y), key + (x, y), w))
        if len(found) > 1:
            return False
        if not found:
            return None
        return found[0]
