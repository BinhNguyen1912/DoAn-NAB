"""Đối chiếu viền LCD và phím ở kích thước gốc khi mất ô chính."""

import cv2
import numpy as np


def _verify(patch, contour, keys, center, width):
    rect = cv2.minAreaRect(contour)
    short, long = sorted(rect[1])
    if short < 14 or cv2.contourArea(contour) < 0.47 * short * long:
        return None
    pts = cv2.boxPoints(rect)
    pts = pts[pts[:, 1].argsort()]
    a, b = sorted(pts[:2], key=lambda p: p[0])
    d, e = sorted(pts[2:], key=lambda p: p[0])
    u, v = b - a, d - a
    w, h = np.linalg.norm(u), np.linalg.norm(v)
    if not 0.62 * width < w < 1.52 * width or u[0] < 0.74 * w:
        return None
    full = 2.17 < h / w < 3.85
    if not full and not (1.02 < h / w < 2.08 and width >= 42):
        return None
    top = a if full else d - 3 * w * v / h
    key = top + 0.5 * u + 0.39 * (d - top)
    if np.linalg.norm(key - center) > max(42, 1.06 * width):
        return None
    mat = cv2.getAffineTransform(
        np.float32([top, d, e]), np.float32([[0, 0], [0, 120], [40, 120]])
    )
    panel = cv2.warpAffine(patch, mat, (40, 120))
    gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
    start = 50 if full else max(50, round(120 - 40 * h / w) + 3)
    lower = panel[start:110, 5:35].astype(np.int16)
    tint = (lower[:, :, 2] - lower[:, :, 0]).mean()
    if not -23 < tint < 10 or lower.mean() < 130:
        return None
    ref = keys if full else keys[-min(34, 105 - start) :]
    sim = cv2.matchTemplate(gray[start:114], ref, cv2.TM_CCOEFF_NORMED).max()
    if min(gray[start:108, j : j + 7].std() for j in (6, 27)) < 5:
        return None
    if full:
        blue, green, red = cv2.split(panel[37:55, 13:27].astype(np.int16))
        if ((red - green > 6) & (red - 2 * green + blue > 4)).sum() < 14:
            return None
        if ((green - blue > 26) & (red - green > 14)).sum() > 15:
            return None
        if sim < 0.37 or gray[3:8, 8:31].mean() - gray[14:31, 11:29].mean() < 30:
            return None
    else:
        cover = panel[start - 18 : start - 5, 7:33].astype(np.int16)
        if (cover[:, :, 2] - cover[:, :, 0]).mean() < 10 or sim < 0.39:
            return None
        if min(np.std(gray[start:106, j : j + 7].mean(1)) for j in (6, 27)) < 4:
            return None
    return sim, np.array([a, b, e, d]), key, w, full


class ShellMatch:
    def __init__(self):
        self.last = None
        self.pending = None
        self.matched_at = None
        self.verified_at = None
        self.visible = None

    def observe(self, now, center, width):
        self.last = now, center, width
        self.pending = None
        self.matched_at = now
        self.verified_at = now
        self.visible = None

    def recover(self, frame, now, tracker):
        if self.last is None or now - self.verified_at > 9:
            return None
        stamp, center, width = self.last
        if not 0 <= now - stamp < 0.95 or not 16 <= width <= 96:
            return None
        pad = round(2.7 * width)
        x, y = np.maximum(0, np.int32(center) - pad)
        r, b = np.int32(center) + pad
        patch = frame[y:b, x:r]
        if min(patch.shape[:2]) < 20:
            return None
        matches = []
        blue, _, red = cv2.split(patch)
        for value in (165, 155, 175, 145, 185, 195):
            mask = cv2.inRange(patch, (value,) * 3, (255,) * 3)
            mask[cv2.absdiff(blue, red) > 30] = 0
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
            for contour in cv2.findContours(
                mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )[0]:
                if cv2.contourArea(contour) < 0.38 * width**2:
                    continue
                m = _verify(patch, contour, tracker.keys, center - (x, y), width)
                if m is not None:
                    matches.append(m)
        if not matches and width <= 48:
            tiny = _tiny(patch, center - (x, y), width, tracker.keys)
            if tiny:
                matches.append(tiny)
        if not matches:
            if self.visible is not None and now - stamp <= 0.21:
                hit = self._follow(frame)
                if hit is not None:
                    # Ảnh đã khớp chỉ xác nhận tính liên tục, không đổi hạn mẫu.
                    self.matched_at = now
                return hit
            return None
        _, pts, key, w, full = max(matches, key=lambda m: m[0])
        if any(np.linalg.norm(m[2] - key) > 0.65 * w for m in matches):
            return None
        # Sau khoảng trống dài, cần hai ảnh mới khớp gần nhau.
        if now - self.matched_at > 0.18:
            previous = self.pending
            self.pending = now, key + (x, y)
            if (
                previous is None
                or not 0 < now - previous[0] <= 0.15
                or np.linalg.norm(previous[1] - self.pending[1]) > 0.72 * w
            ):
                return None
        self.pending = None
        mask = np.zeros(frame.shape[:2], np.uint8)
        cv2.fillConvexPoly(mask, (pts + (x, y)).astype(np.int32), 1)
        self.matched_at = now
        self.last = now, key + (x, y), w
        self.visible = None
        if not full:
            left, top, bw, bh = cv2.boundingRect(mask)
            dx, dy = bw // 5, bh // 6
            sample = frame[top + dy : top + bh - dy, left + dx : left + bw - dx]
            self.visible = (
                left,
                top,
                bw,
                bh,
                cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY),
                pts + (x, y),
            )
        x, y, w, h = cv2.boundingRect(mask)
        return (x, y, x + w, y + h), mask.astype(bool)

    def _follow(self, frame):
        # Đối chiếu ảnh phím đã xác nhận, không gia hạn bằng ô nối.
        x, y, w, h, ref, pts = self.visible
        dx, dy = w // 5, h // 6
        u, v = max(0, x - w // 2), max(0, y - h // 2)
        crop = frame[v : y + h + h // 2, u : x + w + w // 2]
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        _, score, _, (i, j) = cv2.minMaxLoc(
            cv2.matchTemplate(gray, ref, cv2.TM_CCOEFF_NORMED)
        )
        left, top = u + i - dx, v + j - dy
        if (
            score < 0.68
            or left < 0
            or top < 0
            or left + w > frame.shape[1]
            or top + h >= frame.shape[0]
        ):
            return None
        roi = frame[top + dy : top + h - dy, left + dx : left + w - dx].astype(np.int16)
        if roi.mean() < 140 or not -24 < (roi[:, :, 2] - roi[:, :, 0]).mean() < 10:
            return None
        mask = np.zeros(frame.shape[:2], np.uint8)
        cv2.fillConvexPoly(mask, (pts + (left - x, top - y)).astype(np.int32), 1)
        return (left, top, left + w, top + h), mask.astype(bool)


def reject_bottom_jump(box, shape):
    """Không gán danh tính cho mảnh ngắn bị cắt ở đáy, thiếu cả trục vỏ."""
    x, y, right, bottom = box
    height = shape[0]
    return (
        bottom >= height - 1 and y >= 0.8 * height and bottom - y <= 1.12 * (right - x)
    )


def _tiny(patch, center, width, keys):
    """Đo lại trục bằng LCD khi thân nhỏ bị dính với vùng sáng phía sau."""
    gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
    for level in (129, 115, 145):
        hits = []
        for contour in cv2.findContours(
            (gray < level).astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE
        )[0]:
            area = cv2.contourArea(contour)
            if not 0.07 * width**2 < area < 0.98 * width**2:
                continue
            rect = cv2.minAreaRect(contour)
            pts = cv2.boxPoints(rect)
            axes = pts[1:3] - pts[:2]
            axis = axes[np.argmax(abs(axes[:, 0]))]
            if axis[0] < 0:
                axis = -axis
            w = np.linalg.norm(axis) / 0.65
            if (
                not 0.64 * width < w < 1.52 * width
                or axis[0] < 0.44 * w
                or area < 0.105 * w * w
            ):
                continue
            u = axis / 0.65
            v = np.float32([-u[1], u[0]])
            origin = np.float32(rect[0])
            best = None
            for factor in (0.72, 0.86, 1.0, 1.12):
                along = v * factor
                key = origin + 0.59 * along
                if np.linalg.norm(key - center) > 1.55 * width:
                    continue
                a = origin - 0.5 * u - 0.55 * along
                corners = np.float32([a, a + u, a + u + 3 * along, a + 3 * along])
                mat = cv2.getAffineTransform(
                    corners[:3], np.float32([[0, 0], [40, 0], [40, 120]])
                )
                p = cv2.warpAffine(patch, mat, (40, 120))
                g = cv2.cvtColor(p, cv2.COLOR_BGR2GRAY)
                if g[4:9, 9:31].mean() - g[15:30, 10:30].mean() < 25:
                    continue
                lower = p[57:100, 6:34].astype(np.int16)
                if (
                    lower.mean() < 132
                    or not -20 < (lower[:, :, 2] - lower[:, :, 0]).mean() < 10
                ):
                    continue
                b, green, r = cv2.split(p[36:57, 12:28].astype(np.int16))
                if ((r - green > 6) & (r - 2 * green + b > 5)).sum() < 12:
                    continue
                if ((green - b > 22) & (r - green > 15)).sum() > 15:
                    continue
                if (
                    min(g[58:98, j : j + 7].std() for j in (6, 27)) < 4
                    or g[86:104, 7:33].std() < 4
                ):
                    continue
                sim = cv2.matchTemplate(g[49:114], keys, cv2.TM_CCOEFF_NORMED).max()
                if sim > 0.33 and (not best or sim > best[0]):
                    best = sim, corners, key, w, True
            if best:
                hits.append(best)
        if hits:
            return hits[0] if len(hits) == 1 else None
    return None
