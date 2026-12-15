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
        self.anchor = None
        self.observed = False

    def observe(self, box, now, scale):
        self.observed = True
        x, y, r, b = np.array(box) / scale
        if b - y > 1.8 * (r - x):
            self.anchor = now, np.array([(x + r) / 2, y + 0.39 * (b - y)]), (b - y) / 3

    def recover(self, frame, now, tracker, scale, offset):
        result = self._detail(frame, now, tracker, scale, offset)
        if result is not None or tracker.tail is None:
            return result
        if self.anchor is None and self.observed and 0 <= now - tracker.tail[0] <= 0.18:
            t, cross_point, axis = tracker.tail
            self.anchor = t, cross_point / scale, np.linalg.norm(axis) / scale
        if self.anchor is None:
            return result
        stamp, center, width = self.anchor
        if not 0 <= now - stamp <= 3.5 or tracker.tail[2][0] < 0.72 * np.linalg.norm(
            tracker.tail[2]
        ):
            return None
        if self.last is not None:
            prev, center, width = self.last
            if not 0 <= now - prev <= 0.28:
                return None
        elif now - stamp > 0.24:
            return None
        hit = _local(frame, center, width, tracker.keys, offset)
        if hit is None:
            return None
        pts, key, w = hit
        self.last = now, key, w
        output = np.zeros(frame.shape[:2], np.uint8)
        cv2.fillConvexPoly(output, pts.astype(np.int32), 1)
        x, y, w, h = cv2.boundingRect(output)
        return (x, y, x + w, y + h), output.astype(bool)

    def _detail(self, frame, now, tracker, scale, offset):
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


def _local(frame, center, width, keys, offset):
    # Đo lại viền vỏ gần vị trí đã xác nhận.
    pad = max(75, round(3.5 * width))
    x, y = np.maximum(0, np.int32(center) - pad)
    r, b = np.int32(center) + pad
    crop = cv2.add(frame[y:b, x:r], offset)
    blue, _, red = cv2.split(crop)
    for threshold in (170, 195, 145):
        mask = cv2.inRange(crop, (threshold,) * 3, (255,) * 3)
        mask[cv2.absdiff(blue, red) >= 20] = 0
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        hits = []
        for t in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
            if cv2.contourArea(t) < max(320, 0.32 * width**2):
                continue
            rect = cv2.minAreaRect(t)
            pts = cv2.boxPoints(rect)
            short, long = sorted(rect[1])
            if short < 12:
                continue
            full = long > 2.15 * short
            if full:
                pts = pts[pts[:, 1].argsort()]
                a, b = sorted(pts[:2], key=lambda p: p[0])
                d, e = sorted(pts[2:], key=lambda p: p[0])
            else:
                pts = pts[pts[:, 0].argsort()]
                a, d = sorted(pts[:2], key=lambda p: p[1])
                b, e = sorted(pts[2:], key=lambda p: p[1])
            u, v = b - a, d - a
            w, h = np.linalg.norm(u), np.linalg.norm(v)
            if (
                not 0.55 * width < w < 1.85 * width
                or u[0] < 0.73 * w
                or cv2.contourArea(t) < 0.54 * w * h
            ):
                continue
            if not (2.15 < h / w < 4.9 if full else 0.64 < h / w < 2.16):
                continue
            top = a if full else d - v * 3 * w / h
            key = top + 0.5 * u + 0.39 * (d - top) + (x, y)
            if np.linalg.norm(key - center) > (
                max(82, 2.9 * width) if full else 1.2 * width
            ):
                continue
            mat = cv2.getAffineTransform(
                np.float32([top, d, e]), np.float32([[0, 0], [0, 120], [40, 120]])
            )
            panel = cv2.warpAffine(crop, mat, (40, 120))
            gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
            start = 50 if full else min(91, max(50, round(120 - 40 * h / w) + 3))
            ref = keys if full else keys[-min(34, 105 - start) :]
            sim = cv2.matchTemplate(gray[start:114], ref, cv2.TM_CCOEFF_NORMED).max()
            lower = panel[start:111, 5:35].astype(np.int16)
            if (
                not -16 < (lower[:, :, 2] - lower[:, :, 0]).mean() < 9
                or lower.mean() < 150
            ):
                continue
            if full:
                bb, gg, rr = cv2.split(panel[39:55, 14:26].astype(np.int16))
                red_count = ((rr - gg > 14) & (rr - 2 * gg + bb > 12)).sum()
                texture = min(gray[57:101, i : i + 7].std() for i in (6, 27))
                if texture < 5 or sim < 0.18:
                    continue
                if ((rr - gg > 16) & (gg - bb > 22)).sum() > 12:
                    continue
                if red_count < 12:
                    if (
                        w > 36
                        or sim < 0.22
                        or gray[3:8, 7:32].mean() - gray[15:30, 11:29].mean() < 30
                    ):
                        continue
                    if sim < 0.30 and texture < 9:
                        continue
                if gray[3:8, 7:32].mean() - gray[15:30, 11:29].mean() < 18:
                    continue
            else:
                if (
                    sim < 0.32
                    or min(gray[start:109, i : i + 8].std() for i in (5, 27)) < 8
                ):
                    continue
            hits.append((np.array([a, b, e, d]) + (x, y), key, max(w, h / 3.3)))
        if hits:
            return hits[0] if len(hits) == 1 else None
    return None


class PanelFlow:
    """Nối ngắn khi các điểm trên vỏ cùng dịch chuyển tới vị trí mới."""

    def __init__(self):
        self.sample = None

    def observe(self, frame, hit, now):
        box, mask = hit
        x, y, r, b = box
        self.sample = None
        if b - y < 1.25 * (r - x) or b - y < 60:
            return
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        points = cv2.goodFeaturesToTrack(
            gray[y:b, x:r], 36, 0.012, 4, mask=mask[y:b, x:r].astype(np.uint8)
        )
        if points is None or len(points) < 7:
            return
        self.sample = (
            now,
            gray,
            points + np.float32([x, y]),
            np.float32([[x, y], [r, y], [r, b], [x, b]]),
        )

    def follow(self, frame, now):
        if self.sample is None or not 0 < now - self.sample[0] <= 0.14:
            return None
        _, old, points, pts = self.sample
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        moved, status, _ = cv2.calcOpticalFlowPyrLK(
            old, gray, points, None, winSize=(19, 19), maxLevel=3
        )
        back, valid, _ = cv2.calcOpticalFlowPyrLK(
            gray, old, moved, None, winSize=(19, 19), maxLevel=3
        )
        keep = (
            (status[:, 0] > 0)
            & (valid[:, 0] > 0)
            & (np.linalg.norm((back - points)[:, 0], axis=1) < 2)
        )
        if keep.sum() < max(6, 0.45 * len(points)):
            return None
        a, b = points[keep, 0], moved[keep, 0]
        delta = np.median(b - a, axis=0)
        good = np.linalg.norm(b - a - delta, axis=1) < 4
        if good.sum() < max(6, 0.4 * len(points)):
            return None
        w, h = pts[2] - pts[0]
        if np.ptp(a[good, 1]) < 0.34 * h or np.ptp(a[good, 0]) < 0.2 * w:
            return None
        x, y = np.rint(pts[0] + delta).astype(int)
        r, b = int(x + w), int(y + h)
        if x < 0 or y < 0 or r > gray.shape[1] or b > gray.shape[0]:
            return None
        patch = frame[y:b, x:r]
        blue, green, red = cv2.split(patch)
        white = (green > 158) & (cv2.absdiff(blue, red) < 19)
        if (
            white.mean() < 0.30
            or white[: len(white) // 2].mean() < 0.22
            or white[len(white) // 2 :].mean() < 0.22
        ):
            return None
        # Chuyển động trên ảnh xám không phân biệt được nút cam và đỏ cùng độ sáng.
        normalized = cv2.resize(patch, (40, 120))
        blue, green, red = cv2.split(normalized[31:61, 10:30].astype(np.int16))
        orange = (red - green > 16) & (green - blue > 30) & (red - 2 * green + blue < 0)
        if orange.sum() > 22:
            return None
        small = normalized[:, :, 1]
        if min(small[58:102, i : i + 7].std() for i in (6, 27)) < 5:
            return None
        mask = np.zeros(gray.shape, bool)
        mask[y:b, x:r] = True
        return (int(x), int(y), r, b), mask
