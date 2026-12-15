"""Chức năng: tìm bàn phím xoay khi vỏ trắng hòa với nền.
Input: ảnh BGR của khung hiện tại.
Output: bốn đỉnh và ảnh chuẩn hóa theo hướng phím.
Lưu ý: chỉ đề xuất vùng, bộ bám vẫn kiểm danh tính và xác nhận lại.
"""

import cv2
import numpy as np


def _keys(frame):
    small = cv2.resize(frame, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    b, g, r = cv2.split(small.astype(np.int16))
    mask = ((r - g > 22) & (r - b > 16) & (r - 2 * g + b > 16) & (b > 75)).astype(
        np.uint8
    )
    for c in cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        area = cv2.contourArea(c)
        if area < 18:
            continue
        (x, y), (w, h), _ = cv2.minAreaRect(c)
        if (
            min(w, h) < 3
            or max(w, h) > min(frame.shape[:2]) * 0.045
            or area < 0.48 * w * h
        ):
            continue
        size = round(2 * max(w, h))
        x, y = round(x * 2), round(y * 2)
        # Một nút đỏ trên nền da không có vòng vỏ sáng trung tính bao quanh.
        patch = small[
            max(0, y // 2 - size) : y // 2 + size, max(0, x // 2 - size) : x // 2 + size
        ]
        neutral = cv2.inRange(patch, (146, 146, 146), (255, 255, 255))
        neutral[cv2.subtract(patch[:, :, 2], patch[:, :, 0]) > 12] = 0
        fraction = cv2.countNonZero(neutral) / neutral.size
        if fraction > 0.30:
            yield np.float32([x, y]), size, fraction


# Quét đồng thời các cặp cạnh song song. Mỗi cạnh phải có viền sáng
# dọc thân và chuyển tối ở phía ngoài, tránh lấy một đường trên trần.
def _samples():
    angles = np.deg2rad(np.arange(0, 360, 3))
    across = np.stack((np.cos(angles), np.sin(angles)), axis=1)
    vectors = (
        (np.arange(3.1, 5.91, 0.3)[:, None, None] * across)
        .reshape(-1, 2)
        .astype(np.float32)
    )
    along = vectors[:, ::-1] * np.float32([-1, 1])
    offsets = np.float32([-0.56, -0.44, 0.44, 0.56])
    grid = (
        vectors[:, None, None, :] * offsets[None, :, None, None]
        + along[:, None, None, :]
        * np.linspace(-1, 1.55, 18, dtype=np.float32)[None, None, :, None]
    )
    return (
        vectors,
        along,
        grid.reshape(len(vectors), -1, 2),
        25 * np.abs(np.linalg.norm(vectors, axis=1) - 4.3),
    )


_WIDTH, _AXIS, _GRID, _PENALTY = _samples()


def rotated_panels(frame, ref, recent=None):
    """Ước lượng trục từ viền, kiểm lại các hàng phím dưới nút chính."""

    # Giới hạn chi phí trên nền có nhiều đốm đỏ. Ưu tiên vỏ trung tính
    # và vị trí gần nhất, vẫn cho phép tìm lại khi vật đã ra xa.
    def rank(item):
        center, size, fraction = item
        if recent is None:
            return fraction
        return fraction - min(0.3, np.linalg.norm(center - recent) / (size * 60))

    gray = None
    for center, size, _ in sorted(_keys(frame), key=rank, reverse=True)[:3]:
        if gray is None:
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        pixels = cv2.remap(
            gray,
            _GRID * size + center,
            None,
            cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=112,
        )
        left, a, b, right = pixels.reshape(len(_WIDTH), 4, -1).mean(axis=2).T
        contrast = np.minimum(a - left, b - right)
        score = (
            0.45 * (a + b) + a + b - left - right + np.minimum(contrast, 50) - _PENALTY
        )
        # Chọn một tỷ lệ cho mỗi góc, chỉ so mẫu phím ở năm hướng tốt nhất.
        ranked = score.reshape(-1, 120).argmax(axis=0)
        ids = ranked * 120 + np.arange(120)
        candidates = ids[np.argpartition(score[ids], -5)[-5:]]
        best = None
        for i in candidates:
            if (
                max(a[i], b[i]) < 146
                or contrast[i] < -10
                or max(a[i] - left[i], b[i] - right[i]) < 10
            ):
                continue
            u = _WIDTH[i] * size
            v = _AXIS[i] * size
            # Các tỷ lệ hình học dùng cho bàn phím dài chuẩn 40 x 120.
            top = center - 1.17 * v - 0.5 * u
            pts = np.float32([top, top + u, top + u + 2.92 * v, top + 2.92 * v])
            mat = cv2.getAffineTransform(
                pts[:3], np.float32([[0, 0], [39, 0], [39, 119]])
            )
            panel = cv2.warpAffine(
                frame, mat, (40, 120), borderMode=cv2.BORDER_REPLICATE
            )
            blue, green, red = cv2.split(panel.astype(np.int16))
            if (red - blue > 18).mean() > 0.15 or panel[56:100, 6:34].mean() < 130:
                continue
            if (red[35:57, 6:34] - green[35:57, 6:34] > 22).mean() > 0.29:
                continue
            sample = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
            # Không ghép hàng nút trên một nắp ngắn với nền ở phía LCD.
            if (
                max(
                    sample[5:34, :6].mean(),
                    sample[5:34, -6:].mean(),
                    sample[2:9, 6:34].mean(),
                )
                < 152
            ):
                continue
            # Khi hai cạnh cùng còn trong ảnh, kiểm cả hai cột ngoài.
            if pts.min() >= 0 and (np.array(frame.shape[1::-1]) - pts).min() > 0:
                if min(sample[55:99, 4:12].std(), sample[55:99, 28:36].std()) < 4:
                    continue
            match = cv2.matchTemplate(sample[49:112], ref, cv2.TM_CCOEFF_NORMED).max()
            quality = match + score[i] / 1300
            if best is None or quality > best[0]:
                best = quality, match, pts, panel
        if best is not None and best[1] > 0.32:
            yield best[2], best[3], False, False
