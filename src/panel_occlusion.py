"""Chức năng: tìm hai đầu điều khiển nằm ngang khi bị che giữa thân.
Input: ảnh BGR mới và góc của lần xác nhận đủ gần nhất.
Output: bốn góc ước lượng hoặc None.
Lưu ý: không học từ kết quả nối, không dùng làm bằng chứng độc lập.
"""

import cv2
import numpy as np


def _contradiction(panel):
    # Vỏ trơn cùng màu ở vị trí LCD hoặc phím là bằng chứng ngược.
    for area in (panel[13:29, 10:30], panel[29:43, 10:30], panel[76:98, 7:33]):
        if (
            area[:, :, 1].mean() > 170
            and area[:, :, 1].std() < 5
            and area[:, :, 0].mean() >= area[:, :, 2].mean()
        ):
            return True
    b, g, r = cv2.split(panel[32:55, 10:30].astype(np.int16))
    return ((g - b > 45) & (r - g > 18)).sum() >= 15


class SideView:
    def __init__(self, now, pts, sample, previous=None):
        self.start = self.stamp = now
        self.center = pts.mean(axis=0)
        self.width = float(np.linalg.norm(pts[1] - pts[0]))
        self.length = float(np.linalg.norm(pts[2] - pts[1]))
        self.sign = np.sign(pts[2, 0] - pts[1, 0])
        gray = cv2.cvtColor(sample, cv2.COLOR_BGR2GRAY)
        self.keys = gray[77:104, 5:35].copy()
        self.lcd = gray[6:39, 4:36].copy()
        # Ánh sáng trên vỏ vật chắn không được thay mẫu LCD rõ.
        if previous is not None and self.lcd.std() < 35 and previous.sign == self.sign:
            self.lcd = previous.lcd
            self.start = previous.start

    def expired(self, now):
        return now - self.stamp >= 0.16 or now - self.start >= 4

    def locate(self, frame, now):
        if self.expired(now):
            return None
        best = None
        for angle in (0, 8, -8, -16, 16, -24, 24):
            a = np.deg2rad(angle)
            v = self.sign * np.float32([np.cos(a), np.sin(a)]) * self.length / 120
            u = self.sign * np.float32([np.sin(a), -np.cos(a)]) * self.width / 40
            mat = np.column_stack((u, v, self.center - 40 * u - 100 * v))
            patch = cv2.warpAffine(
                frame, mat, (80, 200), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
            )
            gray = cv2.cvtColor(patch, cv2.COLOR_BGR2GRAY)
            for keys, ref, x, y in ((True, self.keys, 5, 77), (False, self.lcd, 4, 6)):
                if ref.std() < (7 if keys else 30):
                    continue
                search = gray[y : y + 80 + len(ref)]
                _, score, _, (i, j) = cv2.minMaxLoc(
                    cv2.matchTemplate(search, ref, cv2.TM_CCOEFF_NORMED)
                )
                if score < (0.53 if keys else 0.71):
                    continue
                i -= x
                if not 0 <= i <= 40:
                    continue
                p = patch[j : j + 120, i : i + 40]
                area = p[y : y + len(ref), x : 40 - x]
                if (
                    area[:, :, 1].mean() < (145 if keys else 80)
                    or area[:, :, 0].mean() - area[:, :, 2].mean() < 3
                ):
                    continue
                if keys:
                    if (
                        min(a.std() for a in np.array_split(area[:, :, 1], 3, axis=1))
                        < 7
                    ):
                        continue
                else:
                    if min(p[12:33, 2:6, 1].mean(), p[12:33, 34:38, 1].mean()) < 150:
                        continue
                    key = p[39:56, 12:28].astype(np.int16)
                    if ((key[:, :, 2] - key[:, :, 1]) > 18).sum() < 12 and (
                        score < 0.76
                        or p[4:10, 8:32, 0].mean() - p[4:10, 8:32, 2].mean() < 4
                    ):
                        continue
                center = self.center + (i - 20) * u + (j - 40) * v
                dist = np.linalg.norm(center - self.center) / self.width
                rank = score - 0.10 * dist - abs(angle) * 0.004
                if dist < 0.85 and (best is None or rank > best[0]):
                    best = rank, center, u, v, keys, p
        if best is None or _contradiction(best[-1]):
            return None
        old = self.center
        _, self.center, u, v, keys, _ = best
        self.stamp = now
        if keys:
            v = self.sign * np.float32([1, 0]) * self.length / 120
            u = self.sign * np.float32([0, -1]) * self.width / 40
            self.center = self.center * 0.6 + old * 0.4
        # Giới hạn dao động kích thước do góc ước lượng trên vùng nhỏ.
        v[1] = np.clip(v[1], -0.12 * self.length / 120, 0.12 * self.length / 120)
        return (
            self.center
            + np.float32([-20, 20, 20, -20])[:, None] * u
            + np.float32([-60, -60, 60, 60])[:, None] * v
        )
