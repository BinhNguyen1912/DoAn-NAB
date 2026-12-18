"""Chức năng: nhận diện điều khiển ngược sáng bằng LCD và hàng phím trên.
Input: ảnh BGR và mẫu xám chuẩn hóa lúc chọn.
Output: ô thân hoặc phần đầu còn thấy.
Lưu ý: yêu cầu phím đỏ và hai phím cạnh trên ảnh hiện tại.
"""

import cv2
import numpy as np


def _screens(f, small_only=False):
    small = cv2.resize(f, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    for level in ((120, 145, 165, 185) if small_only else (70, 95, 120, 145, 165)):
        mask = cv2.threshold(gray, level, 255, cv2.THRESH_BINARY_INV)[1]
        for c in cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0]:
            area = cv2.contourArea(c)
            if not (65 <= area < 140 if small_only else 140 <= area <= 5400):
                continue
            rect = cv2.minAreaRect(c)
            w, h = sorted(rect[1])
            if w < 10 or h > 1.65 * w or area < 0.68 * w * h:
                continue
            yield rect


def locate_screen(frame, ref, keys, *, verify=None):
    best = None
    # Khi LCD nhỏ, không dùng riêng độ sáng của viền để quyết định.
    screens = _screens(frame, True) if verify is not None else _screens(frame)
    for index, rect in enumerate(screens):
        if index >= 32:
            break
        corners = cv2.boxPoints(rect) * 2
        center = corners.mean(axis=0)
        size = sum(rect[1])
        for j in range(4):
            u = corners[j] - corners[j - 1]
            u = u * (size / np.linalg.norm(u))
            v = np.float32([-u[1], u[0]])
            key = np.rint(center + v * 1.03).astype(int)
            x, y = key
            if not 2 <= x < frame.shape[1] - 2 or not 2 <= y < frame.shape[0] - 2:
                continue
            b, g, r = map(int, frame[y, x])
            if r - g < 10 or r - b < 6 or r - 2 * g + b < 6:
                continue
            # Ước lượng kích thước từ màn hình, kiểm lại bằng mẫu của ô chọn.
            start = center - 0.825 * u - 0.91 * v
            pts = np.float32(
                [start, start + 1.65 * u, start + 1.65 * u + 4.65 * v, start + 4.65 * v]
            )
            mat = cv2.getAffineTransform(
                pts[:3], np.float32([[0, 0], [39, 0], [39, 119]])
            )
            panel = cv2.warpAffine(
                frame, mat, (40, 120), borderMode=cv2.BORDER_REPLICATE
            )
            gray = cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)
            b, g, r = cv2.split(panel.astype(np.int16))
            red = (r - g > 15) & (r - b > 10) & (r - 2 * g + b > 10)
            ys, xs = np.where(red[41:58, 12:28])
            if len(xs) < 22 or abs(xs.mean() - 7.5) > 4:
                continue
            row = round(ys.mean()) + 41
            sides = gray[row - 5 : row + 6]
            rim = min(
                gray[14:32, 3:7].mean(),
                gray[14:32, 33:37].mean(),
                gray[4:10, 8:32].mean(),
            )
            lcd = gray[16:31, 12:28].mean()
            match = cv2.matchTemplate(gray[:42], ref, cv2.TM_CCOEFF_NORMED).max()
            flank = min(sides[:, 3:12].std(), sides[:, 28:37].std())
            if (
                match < 0.67
                or (verify is None and gray[4:10, 8:32].mean() > 215)
                or (r - b)[40:57, 3:12].mean() > 12
                or (r - b)[40:57, 28:37].mean() > 12
                or (r - g)[41:58, 12:28].max() < 24
                or rim < 75
                or flank < 5
                or (r - b)[5:39, 4:36].mean() > 9
                or red[40:58].sum() > 230
            ):
                continue
            lower = gray[62:105, 6:34]
            # Nếu cả hai bên không có ranh giới với nền, chỉ dùng ô nối
            # có hạn ở bộ bám chính, không tạo mẫu mới.
            probes = np.rint(center + np.float32([-1.12, 1.12])[:, None] * u).astype(
                int
            )
            if all(
                0 <= px < frame.shape[1]
                and 0 <= py < frame.shape[0]
                and abs(float(frame[py, px, 1]) - rim) < 9
                for px, py in probes
            ):
                continue
            if lower.std() < 5 or rim < lcd - 20 or lcd > 158:
                continue
            sim = cv2.matchTemplate(gray[52:115], keys, cv2.TM_CCOEFF_NORMED).max()
            # Khi hàng dưới bị che, chỉ vẽ từ đỉnh đến cụm phím trên.
            partial = sim < 0.27 or lower.std() > 23 or (r - b)[60:100, 6:34].mean() > 8
            # Tránh kéo ô qua thân chiếc khác đang che ngang.
            if not partial and sim < 0.5:
                across = np.rint(
                    center + 2.12 * v + np.float32([-1.08, 1.08])[:, None] * u
                ).astype(int)
                partial = all(
                    0 <= px < frame.shape[1]
                    and 0 <= py < frame.shape[0]
                    and min(frame[py, px]) > 114
                    for px, py in across
                )
            if gray[89:104, 8:32].std() < 3:
                continue
            # LCD nhỏ chỉ dùng để nhận lại khi còn đủ thân, không bỏ qua
            # tay hoặc vật sáng chắn ngang dù một phần phím vẫn trùng.
            if verify is not None and (partial or not verify(panel)):
                continue
            if partial:
                if len(xs) < 40 or (lower.std() < 10 and sim < 0.21):
                    continue
                pts[2:] = pts[2:] + (pts[[1, 0]] - pts[2:]) * 0.51
            score = match + min(sim, 0.55) * 0.27
            if best is None or score > best[0]:
                best = score, pts, False, panel, partial
    return best


def track_margin(frame, anchor, now):
    """So dải LCD và hàng phím còn thấy tại biên, không tự gia hạn mẫu."""
    stamp, pts, template, x, y = anchor
    h, w = template.shape
    if (
        now - stamp > 1.1
        or h < 1.85 * w
        or w < 38
        or min(x, frame.shape[1] - x - w) > 1.2 * w
    ):
        return None
    right = x > frame.shape[1] / 2
    a, b = round(0.06 * w), round(0.36 * w)
    if not right:
        a, b = w - b, w - a
    top, bottom = round(0.08 * h), round(0.89 * h)
    strip = template[top:bottom, a:b]
    if strip.std() < 16:
        return None
    offset = max(0, frame.shape[1] - 2 * w) if right else 0
    region = frame[:, offset : offset + 2 * w]
    gray = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    scores = cv2.matchTemplate(gray, strip, cv2.TM_CCOEFF_NORMED)
    _, peak, _, (dx, dy) = cv2.minMaxLoc(scores)
    if peak < 0.69:
        return None
    patch = region[dy : dy + len(strip), dx : dx + b - a]
    lower = patch[len(strip) // 2 :]
    if lower[:, :, 2].mean() - lower[:, :, 0].mean() > 10 or lower.mean() < 105:
        return None
    match = cv2.matchTemplate(
        gray[dy + len(strip) // 2 : dy + len(strip), dx : dx + b - a],
        strip[len(strip) // 2 :],
        cv2.TM_CCOEFF_NORMED,
    )
    if match[0, 0] < 0.36:
        return None
    moved = pts + np.float32([dx + offset - a - x, dy - top - y])
    # Chỉ nối phần bị cắt. Khi nút chính còn trong khung phải kiểm màu.
    if (right and moved[:, 0].max() < frame.shape[1] - 1) or (
        not right and moved[:, 0].min() > 0
    ):
        return None
    middle = moved[:2].mean(axis=0) + 0.4 * (moved[2] - moved[1])
    if 4 < middle[0] < frame.shape[1] - 4:
        mat = cv2.getAffineTransform(
            moved[:3], np.float32([[0, 0], [39, 0], [39, 119]])
        )
        blue, green, red = cv2.split(
            cv2.warpAffine(frame, mat, (40, 120))[33:57, 12:28].astype(np.int16)
        )
        if (
            np.count_nonzero(
                (red - green > 12) & (red - blue > 9) & (red - 2 * green + blue > 10)
            )
            < 15
        ):
            return None
    return peak, moved, True


def _key_texture(gray):
    """Cần cả hai cột ngoài và hàng cuối, tránh nắp trơn chỉ có một nút."""
    if gray[86:101, 13:27].std() < 4:
        return False
    # Một cạnh xiên qua nền tạo phương sai cao nhưng không tạo nhiều hàng phím.
    for column in (gray[55:97, 5:12], gray[55:97, 28:35]):
        rows = column.mean(axis=1)
        if min(rows[:21].std(), rows[21:].std()) < 3:
            return False
    return True


def follow_motion(frame, anchor, now, keys):
    """Nối ngắn bằng họa tiết trên ảnh hiện tại khi nút đỏ bị nhòe."""
    stamp, pts, template, x, y = anchor
    h, w = template.shape
    if now - stamp > 0.43 or h < 1.8 * w or w < 36:
        return None
    left, top = max(0, x - 2 * w), max(0, y - w)
    roi = frame[top : y + h + w, left : x + 3 * w]
    a, b = round(0.14 * w), round(0.86 * w)
    c, e = round(0.07 * h), round(0.83 * h)
    scores = cv2.matchTemplate(
        cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY), template[c:e, a:b], cv2.TM_CCOEFF_NORMED
    )
    # Khi lia, các hàng phím có thể khớp lệch nhau. Kiểm tối đa ba đỉnh
    # theo vị trí nút thật, không kéo dài tuổi mẫu từ ô vừa nối.
    for _ in range(3):
        _, peak, _, (dx, dy) = cv2.minMaxLoc(scores)
        if peak < 0.56:
            return None
        scores[max(0, dy - 10) : dy + 11, max(0, dx - 10) : dx + 11] = -1
        moved = pts + np.float32([left + dx - a - x, top + dy - c - y])
        mat = cv2.getAffineTransform(
            moved[:3], np.float32([[0, 0], [39, 0], [39, 119]])
        )
        panel = cv2.warpAffine(frame, mat, (40, 120))
        blue, green, red = cv2.split(panel.astype(np.int16))
        key = ((red - green > 10) & (red - blue > 8) & (red - 2 * green + blue > 10))[
            32:58, 12:28
        ]
        if key.sum() < 25 or (red - blue)[10:35, 5:35].mean() > 9:
            continue
        if (red - blue)[60:100, 6:34].mean() > 8 or green[89:104, 8:32].std() < 3:
            continue
        # Nút cùng màu trên một nắp trơn không xác nhận được danh tính.
        row = int(np.median(np.where(key)[0])) + 32
        sides = green[row - 4 : row + 5]
        if min(sides[:, 4:11].std(), sides[:, 29:36].std()) < 4:
            continue
        if peak < 0.65 or now - stamp > 0.17:
            match = cv2.matchTemplate(
                panel[50:117, :, 1], keys, cv2.TM_CCOEFF_NORMED
            ).max()
            if match < 0.36:
                continue
        if not _key_texture(cv2.cvtColor(panel, cv2.COLOR_BGR2GRAY)):
            continue
        return peak, moved, True
