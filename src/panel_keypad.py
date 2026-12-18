"""Chức năng: xác minh lại điều khiển có LCD lóa bằng mẫu phím đã chọn.
Input: ô chọn, ảnh BGR và thời gian đơn điệu.
Output: bốn góc đã xác nhận hoặc None.
Lưu ý: không học mẫu mới từ SAM2, tay cầm hoặc nền sau khi đổi góc.
"""

import cv2
import numpy as np
from src.panel_backlit import _find, _match, _plain_rows

from src.panel_tracker import _features, _keyboard, _key_cluster, _red_key, _warm
from src.panel_shell import reject_bottom_jump


def _unit(x):
    x = x.astype(np.float32)
    d = x - x.mean(axis=-1, keepdims=True)
    return d / np.maximum(1, np.linalg.norm(d, axis=-1, keepdims=True))


def _buttons(f, tracking=False):
    s = cv2.resize(f, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    b, g, r = cv2.split(s.astype(np.int16))
    mask = ((r - g > 17) & (r - b > 14) & (r - 2 * g + b > 12) & (b > 32)).astype(
        np.uint8
    )
    for cont in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        (x, y), (w, h), _ = cv2.minAreaRect(cont)
        if min(w, h) < 2 or max(w, h) > 20 or cv2.contourArea(cont) < 0.5 * w * h:
            continue
        t = int(max(w, h) * 1.6)
        region = s[
            max(0, int(y) - t) : int(y) + t, max(0, int(x) - t) : int(x) + t
        ].astype(np.int16)
        bi, gi, ri = cv2.split(region)
        neutral = ((abs(ri - bi) < 24) & (gi > 72)).mean()
        if neutral > (0.32 if tracking else 0.44):
            yield np.float32([2 * x + 0.5, 2 * y + 0.5]), max(w, h) * 2, neutral


class Keypad:
    @classmethod
    def create(cls, patch):
        h, w = patch.shape[:2]
        if min(h, w) < 35 or not 2.2 < max(h, w) / min(h, w) < 4.1:
            return None
        if w > h:
            patch = cv2.rotate(patch, cv2.ROTATE_90_CLOCKWISE)
        sample = cv2.resize(patch, (40, 120), interpolation=cv2.INTER_AREA)
        for q in (sample, sample[::-1, ::-1]):
            layout, red, _ = _features(q)
            if (
                red <= 25
                or not _keyboard(layout)
                or not _key_cluster(q)
                or abs(_warm(q[60:95, 5:35])) >= 10
            ):
                continue
            keys = [p for p, _, _ in _buttons(q) if 12 < p[0] < 28 and 32 < p[1] < 57]
            if len(keys) == 1:
                return cls(q, keys[0])
        return None

    def __init__(self, q, center):
        self.center = center
        gray = cv2.cvtColor(q, cv2.COLOR_BGR2GRAY)
        self.rows = [
            cv2.warpAffine(
                gray,
                cv2.getRotationMatrix2D(tuple(map(float, center)), deg, 1.0),
                (40, 120),
            )[61:99, 7:33]
            for deg in (-12, 0, 12)
        ]
        self.ref = _unit(
            cv2.cvtColor(q, cv2.COLOR_BGR2GRAY)[55:100:2, 6:34:2].flatten()
        )
        # Lấy mẫu đồng thời quanh nút đỏ ở nhiều góc và kích thước.
        pose = np.array(
            [
                (scale, theta)
                for scale in (3.0, 3.5, 4.0, 4.5, 5.0, 5.5, 6.0)
                for theta in range(-180, 180, 6)
            ],
            np.float32,
        )
        ang = np.deg2rad(pose[:, 1])
        co, si = np.cos(ang), np.sin(ang)
        self.rect = np.float32([[0, 0], [40, 0], [40, 120], [0, 120]])
        self.axes = np.stack([co, si], axis=1)
        self.points = self.previous = None
        self.rot = (
            np.stack([co, si, -si, co], axis=1).reshape(-1, 2, 2)
            * pose[:, 0, None, None]
            / 40
        )
        xy = np.mgrid[6:34:2, 55:100:2].T.reshape(-1, 2).astype(np.float32)
        self.grid = (xy - center) @ self.rot
        self.pending = self.last = self.shape = None
        self.active = False
        self.next_probe = None
        self.display = None

    def _find(self, frame, previous):
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        matches = []
        for ctr, w, n in sorted(
            _buttons(frame, previous is not None), key=lambda a: -a[2]
        )[:6]:
            if w < 7:
                continue
            close = (
                previous is not None
                and np.linalg.norm(previous[1] - ctr) < 1.6 * previous[2]
            )
            if previous is not None and not close:
                continue
            angles = self.rot
            grid = self.grid
            if close:
                # Ưu tiên góc gần nhất khi đang bám, không dùng dự đoán xa.
                axis = previous[3][1] - previous[3][0]
                ok = (self.axes @ axis) > 0.72 * np.linalg.norm(axis)
                angles = self.rot[ok]
                grid = self.grid[ok]
            vals = cv2.remap(gray, grid * w + ctr, None, cv2.INTER_LINEAR)
            scores = _unit(vals) @ self.ref
            for j in np.argsort(-scores)[:6]:
                if scores[j] < (0.26 if close else 0.34):
                    break
                rot = angles[j] * w
                size = np.linalg.norm(rot[0]) * 40
                if size < 32 or size > min(frame.shape[:2]) * 0.6:
                    continue
                corners = (self.rect - self.center) @ rot + ctr
                mat = cv2.getAffineTransform(corners[:3], self.rect[:3])
                patch = cv2.warpAffine(frame, mat, (40, 120))
                if not _red_key(patch) and not (close and scores[j] > 0.42):
                    continue
                if not close and not _key_cluster(patch):
                    continue
                b, g, r = cv2.split(patch[56:98, 6:34].astype(np.int16))
                if ((abs(r - b) < 26) & (g > 65)).mean() < 0.78 or (r - b).mean() > 8:
                    continue
                lcd = patch[10:30, 7:33, 1].mean()
                if abs(float(lcd - g.mean())) < (7 if close else 13):
                    continue
                if _warm(patch[6:29, 6:34]) > 8:
                    continue
                if not close and lcd > g.mean() and scores[j] < 0.48:
                    continue
                if close and 0.72 * previous[2] < size < 1.32 * previous[2]:
                    corners = ctr + (corners - ctr) * (0.5 + 0.5 * previous[2] / size)
                    size = (size + previous[2]) / 2
                x, y, bw, bh = cv2.boundingRect(corners)
                if reject_bottom_jump((x, y, x + bw, y + bh), frame.shape):
                    continue
                if close and not 0.68 * previous[2] < size < 1.45 * previous[2]:
                    continue
                matches.append((ctr, size, corners))
                break
        return matches

    def _screen(self, frame):
        # Khi hết lóa, viền hai bên LCD giúp căn lại hàng phím bị nghiêng.
        found = []
        for pts, q, ctr in _find(frame, 0.40):
            if not _key_cluster(q) or _plain_rows(q) or abs(_warm(q[60:95, 5:35])) > 14:
                continue
            lcd = q[10:29, 9:31, 1].mean()
            rim = min(q[10:29, :5, 1].mean(), q[10:29, 35:, 1].mean())
            if rim - lcd < 23 or q[60:95, 6:34, 1].mean() - lcd < 17:
                continue
            if max(_match(q, ref) for ref in self.rows) < 0.38:
                continue
            found.append((ctr, np.linalg.norm(pts[1] - pts[0]), pts))
        return found

    def _flow(self, frame, last):
        if self.points is None or self.previous is None:
            return None
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        end, status, _ = cv2.calcOpticalFlowPyrLK(
            self.previous, gray, self.points, None, winSize=(17, 17), maxLevel=2
        )
        ok = status.ravel() > 0
        if ok.sum() < 6:
            return None
        src, dst = self.points[ok], end[ok]
        mat, inliers = cv2.estimateAffinePartial2D(src, dst, ransacReprojThreshold=2.5)
        if mat is None or inliers.sum() < max(6, 0.55 * len(src)):
            return None
        if not 0.78 < np.linalg.det(mat[:, :2]) < 1.28:
            return None
        keep = inliers.ravel() > 0
        if np.linalg.norm(np.ptp(src[keep], axis=0)) < 0.6 * last[2]:
            return None
        pts = cv2.transform(self.flow_pts[None], mat)[0]
        if np.linalg.norm(pts.mean(0) - last[3].mean(0)) > 2.4 * last[2]:
            return None
        patch = cv2.warpAffine(
            frame, cv2.getAffineTransform(pts[:3], self.rect[:3]), (40, 120)
        )
        b, g, r = cv2.split(patch.astype(np.int16))
        zone = np.s_[56:98, 6:34]
        key = np.s_[36:56, 12:28]
        visible = ((r - g > 8) & (r - b > 6) & (r - 2 * g + b > 6))[key].sum() >= 10
        if ((abs(r - b) < 26) & (g > 62))[zone].mean() < 0.77 or _warm(patch[zone]) > 9:
            return None
        texture = g[zone].astype(np.float32)
        if self.flow_ref.std() < 4 or texture.std() < 4:
            return None
        if cv2.matchTemplate(texture, self.flow_ref, cv2.TM_CCOEFF_NORMED)[0, 0] < (
            0.42 if visible else 0.68
        ):
            return None
        x, y, w, h = cv2.boundingRect(pts)
        if reject_bottom_jump((x, y, x + w, y + h), frame.shape):
            return None
        self.points = dst[keep]
        self.previous = gray
        self.flow_pts = pts
        return pts

    def _remember(self, frame, pts):
        self.previous = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        self.flow_pts = pts
        body = pts.copy()
        body[:2] += 0.32 * (pts[[3, 2]] - pts[:2])
        body[2:] += 0.14 * (pts[[1, 0]] - pts[2:])
        body += 0.17 * (body[[1, 0, 3, 2]] - body)
        mask = np.zeros(frame.shape[:2], np.uint8)
        cv2.fillConvexPoly(mask, np.rint(body).astype(np.int32), 255)
        self.points = cv2.goodFeaturesToTrack(self.previous, 32, 0.015, 5, mask=mask)
        if self.points is not None:
            self.points = self.points.reshape(-1, 2)
        patch = cv2.warpAffine(
            frame, cv2.getAffineTransform(pts[:3], self.rect[:3]), (40, 120)
        )
        self.flow_ref = patch[56:98, 6:34, 1].astype(np.float32)

    def update(self, frame, now, fresh, blocked):
        if blocked or self.shape != frame.shape:
            self.display = self.last = self.pending = self.next_probe = None
            self.shape = frame.shape
            if blocked:
                return None
        last = self.last
        if last is not None and not 0 <= now - last[0] <= 0.30:
            self.last = last = None
        if not fresh:
            return self.display if last is not None and now - last[0] < 0.10 else None
        self.display = None
        if self.next_probe is not None and 0 < self.next_probe - now <= 0.065:
            return None
        matches = self._find(frame, last)
        if last is None:
            # Hai cách đo cùng nút chỉ tính một lần. Khi có hai vật
            # khớp ở vị trí khác nhau, không tự chọn theo điểm cao nhất.
            for candidate in self._screen(frame):
                center, width, _ = candidate
                if all(
                    np.linalg.norm(center - pos) > 0.28 * min(width, size)
                    for pos, size, _ in matches
                ):
                    matches.append(candidate)
        if len(matches) != 1:
            self.pending = None
            if matches:
                self.last = None
            elif last is not None:
                self.display = self._flow(frame, last)
                return self.display
            if last is None:
                self.next_probe = now + 0.065
            return None
        ctr, size, pts = matches[0]
        if last is None and self.pending is not None:
            axis = self.pending[3][1] - self.pending[3][0]
            if np.dot(axis, pts[1] - pts[0]) < 0.8 * size * self.pending[2]:
                self.pending = None
                return None
        self.next_probe = None
        current = now, ctr, size, pts
        if not any(
            prev is not None
            and 0 < now - prev[0] <= (0.30 if prev is last else 0.2)
            and 0.6 * prev[2] < size < 1.6 * prev[2]
            and np.linalg.norm(ctr - prev[1]) < 1.6 * prev[2]
            for prev in (last, self.pending)
        ):
            self.last = None
            self.pending = current
            return None
        self.pending = None
        x, y, w, h = cv2.boundingRect(pts)
        if reject_bottom_jump((x, y, x + w, y + h), frame.shape):
            self.last = None
            return None
        self.display = pts
        self.active = True
        self.last = current
        self._remember(frame, pts)
        return pts
