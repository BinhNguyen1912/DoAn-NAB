"""Chức năng: kiểm phần điều khiển còn thấy khi bị che hoặc cắt bởi khung hình.
Input: ảnh BGR và mẫu đầu điều khiển đã chuẩn hóa.
Output: các đỉnh vùng có bằng chứng, hoặc None.
Lưu ý: không dùng vùng tay làm vị trí vật.
"""

import cv2
import numpy as np


GLARE_SCORE = 0.5


def _regions(frame):
    small = cv2.resize(frame, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
    for level in (205, 185, 165, 220):
        white = cv2.inRange(hsv, (0, 0, level), (180, 36, 255))
        white = cv2.morphologyEx(white, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        for contour in cv2.findContours(
            white, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
        )[0]:
            area = cv2.contourArea(contour)
            if area < 480:
                continue
            rect = cv2.minAreaRect(contour)
            w, h = sorted(rect[1])
            if w < 10 or area < 0.35 * w * h or h > 0.55 * max(frame.shape):
                continue
            pts = cv2.boxPoints(rect) * 2
            if np.linalg.norm(pts[1] - pts[0]) > w + h:
                pts = np.roll(pts, 1, axis=0)
            edge = pts.min() < 4 or (np.array(frame.shape[1::-1]) - pts).min() < 5
            side = h > w * 3.6
            if side and (not edge or h > 11 * w):
                continue
            if not side and (w < 18 or h > 3.55 * w):
                continue
            for corners in (pts, np.roll(pts, 2, axis=0)):
                if side:
                    width = round(120 * w / h)
                    mid = np.array(frame.shape[1::-1]) / 2
                    # Cạnh bị cắt hướng ra ngoài khung. Dùng chiều dài suy ra tỷ lệ.
                    u = (
                        39 - width
                        if np.dot(corners[1] - corners[0], mid - corners.mean(axis=0))
                        > 0
                        else 0
                    )
                    dst = [[u, 0], [u + width, 0], [u + width, 119]]
                else:
                    dst = [[0, 0], [39, 0], [39, round(40 * h / w)]]
                mat = cv2.getAffineTransform(corners[:3], np.float32(dst))
                patch = cv2.warpAffine(frame, mat, (40, 120))
                yield corners, patch, side, edge, dst


def _side_score(panel, dst, layout):
    # So các hàng phím còn thấy, không đếm vùng đen do cắt ảnh.
    left = dst[0][0] + 2
    right = dst[-1][0] - 2
    if right - left < 7:
        return 0
    strip = panel[53:103, left:right]
    if strip[:, :, 2].mean() - strip[:, :, 0].mean() > 9 or strip.mean() < 155:
        return 0
    gray = cv2.cvtColor(strip, cv2.COLOR_BGR2GRAY).astype(np.float32)
    diff = cv2.absdiff(gray, cv2.GaussianBlur(gray, (9, 9), 2))
    rows = cv2.resize(diff, (1, 7), interpolation=cv2.INTER_AREA).ravel()
    target = layout[:, 0 if left < 4 else -1]
    similarity = (target @ rows) / (
        np.linalg.norm(target) * np.linalg.norm(rows) + 1e-6
    )
    if rows.mean() < 3 or rows[-3:].mean() < 2 or similarity < 0.74:
        return 0
    rim = panel[3:9, left:right].mean()
    lcd = panel[13:31, max(left, 7) : min(right, 33)]
    if lcd.size == 0 or rim < 165 or lcd.mean() > rim - 12:
        return 0
    return similarity


def _head_score(panel, edge, reference, near):
    # Nút đỏ ở giữa, phân biệt với nút cam lệch bên và vùng da.
    b, g, r = cv2.split(panel.astype(np.int16))
    key = ((r - g > 32) & (r - 2 * g + b > 19) & (r - b > 22))[33:60, 12:28]
    if key.sum() < 22:
        return 0
    y, x = np.where(key)
    row = int(np.median(y)) + 33
    if abs(x.mean() - 7.5) > 4:
        return 0
    warm = r - b
    if not edge and (warm[55:106, 4:36] > 24).mean() < 0.12:
        return 0
    # Kiểm hàng phím đầu ngay dưới nút đỏ nếu còn thấy. Loại nắp trơn
    # có cùng hình màn hình và nút, bỏ các điểm nằm trên tay hoặc ngoài ảnh.
    start = round(row * 1.21)
    band = panel[start : start + 12, 5:35]
    visible = (warm[start : start + 12, 5:35] < 22) & (band[:, :, 0] > 75)
    if visible.sum() > 140:
        values = cv2.cvtColor(band, cv2.COLOR_BGR2GRAY)[visible]
        if values.std() < 5:
            return 0
    else:
        # Khi tay che hết hàng dưới, cần thấy cả hai phím cạnh nút đỏ.
        flank = cv2.cvtColor(panel[row - 6 : row + 5], cv2.COLOR_BGR2GRAY)
        if min(flank[:, 3:12].std(), flank[:, 28:37].std()) < 6:
            return 0
    # Chuẩn hóa theo khoảng cách từ đỉnh tới phím. Kiểm tra cả viền và màn hình.
    head = cv2.resize(panel[: row + 1], (40, 46), interpolation=cv2.INTER_AREA)
    if head[:34, :, 2].mean() - head[:34, :, 0].mean() > 10:
        return 0
    gray = cv2.cvtColor(head, cv2.COLOR_BGR2GRAY)
    rim = gray[3:9, 5:35].mean()
    # Lóa màn hình: chỉ nối gần vị trí vừa xác minh, có phím đỏ và viền trắng.
    if (
        near
        and rim > 190
        and gray[13:31, 10:30].mean() > 198
        and key.sum() >= 46
        and gray[12:30, :4].mean() > 163
        and gray[12:30, -4:].mean() > 163
    ):
        return GLARE_SCORE
    if rim < 167 or gray[13:31, 10:30].mean() > rim - 13:
        return 0
    match = cv2.matchTemplate(gray[:39, 4:36], reference, cv2.TM_CCOEFF_NORMED).max()
    if match < 0.38:
        return 0
    return 1 + match


def locate_part(frame, recent, layout, reference, allow_glare):
    matches = []
    for pts, panel, side, edge, dst in _regions(frame):
        near = (
            recent is not None
            and np.linalg.norm(pts.mean(axis=0) - recent)
            < np.linalg.norm(pts[2] - pts[1]) * 0.55
        )
        if side:
            score = _side_score(panel, dst, layout)
            if not near:
                # Khi vào lại từ cạnh bên, yêu cầu cả dãy phím lẫn màu đỏ đặc trưng.
                b, g, r = cv2.split(panel[35:55, 12:28].astype(np.int16))
                if np.count_nonzero((r - g > 35) & (r - 2 * g + b > 20)) < 22:
                    continue
                side = False
        else:
            clipped = edge and dst[-1][1] < 106
            # Không đọc phím từ phần nền ngoài đường bao khi vùng sáng
            # gần vuông. Vật sát mép dùng kiểm tra riêng ở trên.
            if not edge and (
                dst[-1][1] < 50
                or min(panel[5:32, :6].mean(), panel[5:32, -6:].mean()) < 140
            ):
                continue
            score = _head_score(panel, clipped, reference, near and allow_glare)
        if score > 0:
            matches.append((score, pts, side))
    if not matches:
        return None
    best = max(matches, key=lambda hit: hit[0])
    # Nhiều ngưỡng sáng có thể tạo cùng một ứng viên. Nếu hai vị trí
    # khác nhau khớp ngang nhau thì đợi thêm bằng chứng.
    center = best[1].mean(axis=0)
    width = np.linalg.norm(best[1][1] - best[1][0])
    for score, pts, _ in matches:
        if (
            best[0] - score < 0.06
            and np.linalg.norm(pts.mean(axis=0) - center) > width * 0.8
        ):
            return None
    return best
