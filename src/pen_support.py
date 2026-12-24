"""Chức năng: kiểm tra lại thân bút có nắp hai tông khi kết quả chính bị hụt.
Input: gợi ý SAM2, mẫu bút, ảnh hiện tại và các đường bao màu.
Output: phép đo bổ sung có ô và mặt nạ, hoặc None khi thiếu bằng chứng.
Lưu ý: không học mẫu, không sửa kết quả SAM2 hoặc mốc xác nhận chính.
"""
import cv2
import numpy as np

from src.pen_occlusion import skin_pixels


def _shaft(hsv, center, axis, size, width, end, edge, far):
    """Đo nhiều lát ngang. Tường sáng cũng trắng nhưng thiếu bóng dọc thân."""
    normal = np.array([-axis[1], axis[0]])
    rays = axis + np.array([0., -.065, .065, -.13, .13])[:, None]*normal
    rays /= np.linalg.norm(rays, axis=1)[:, None]
    along = np.linspace(.57 if edge else .72, end-(.012 if edge else .035), 16)
    line = center + size*along[:, None]*rays[:, None]
    grid = line[:, :, None] + width*np.array([-.76, -.32, 0., .32, .76])[:, None]*normal
    x, y = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
    h, w = hsv.shape[:2]
    valid = (x.min(2) >= 0) & (x.max(2) < w) & (y.min(2) >= 0) & (y.max(2) < h)
    pixels = hsv[y.clip(0, h-1), x.clip(0, w-1)]
    core = pixels[:, :, 1:4]
    white = (core[..., 1] <= 38) & (core[..., 2] >= 73)
    v = pixels[..., 2].astype(float)
    shade = np.ptp(v[..., 1:4], axis=2)
    contrast = np.maximum(abs(v[..., 0]-v[..., 2]), abs(v[..., 4]-v[..., 2]))
    body = valid & (white.sum(2) >= 2) & (shade >= 7) & (contrast >= 12)
    if edge or far:
        good = (body.sum(1) >= 10) & (body[:, :6].sum(1) >= 3) & (body[:, -6:].sum(1) >= 3)
    else:
        # Phải có ngón tay ở giữa và thân thật phía sau chỗ che.
        hand = valid & (skin_pixels(core).sum(2) >= 2)
        good = (hand[:, :10].sum(1) >= 2) & (body[:, -7:].sum(1) >= 5)
    if good.any():
        return rays[np.argmax(np.where(good, body.sum(1), -1))]
    return None


def support(pen, frame, now, hit, previous, hsv, contours):
    """SAM2 chỉ gợi ý. Không cập nhật mẫu hoặc mốc xác nhận của bộ bám chính."""
    if (pen.model_hint is None or pen.pose is None or pen.conflict is not None
            or pen.profile is None or abs(pen.dim_delta) < 20 or np.ptp(pen.profile) < 16
            or pen.tip_since is not None or now < pen.confirmed
            or (pen.other_tip_at is not None and now-pen.other_tip_at < .35)):
        return None
    ref, direction, point = pen.pose
    if hit is not None:
        left, top, right, bottom = hit[0]
        span_hit = max(right-left, bottom-top)
        if span_hit >= 2.66*ref:
            return None
    continuing = previous is not None and pen.confirmed < previous[0] and 0 < now-previous[0] < .19
    if continuing:
        _, ref, direction, point, _, _ = previous
        if now-pen.confirmed >= 3 and (previous[-1] is None or now-previous[4] >= .16):
            return None
    elif now-pen.confirmed > .53:
        return None
    low, high = np.reshape(pen.model_hint, (2, 2))
    span = high-low
    if np.any(span <= 0):
        return None
    blobs = [c for c in contours
             if cv2.contourArea(c) >= max(16, .045*ref*ref)]
    if len(blobs) != 1:
        return None
    pt, (u, v), angle = cv2.minAreaRect(blobs[0])
    center = np.array(pt)
    size, width = max(u, v), min(u, v)
    if (not .67*ref < size < 1.39*ref or width < 5 or size < 15
            or not 1.85*width < size < 4.45*width or cv2.contourArea(blobs[0]) < .6*size*width
            or np.linalg.norm(center-point) > 1.6*ref):
        return None
    theta = np.deg2rad(angle + (90 if v > u else 0))
    measured = np.array([np.cos(theta), np.sin(theta)])
    axis = pen._cap_direction(hsv, center, measured, size, width, pen.dim_delta, 48)
    far = size < .16*pen.length
    tone_time = now
    if axis is None and far and continuing and now-previous[4] < .16 and now-pen.confirmed < 3:
        # Nắp xa chỉ rộng vài pixel. Giữ chiều vừa xác minh khi hai dải
        # cùng bị lóa, nhưng vẫn phải thấy nắp xanh và đo đủ thân mới.
        measured *= np.sign(measured @ direction)
        x, y = np.rint(center + np.array([-.28, -.16, .16, .28])[:, None]*size*measured).astype(int).T
        if (np.any(x < 0) or np.any(y < 0) or np.any(x >= hsv.shape[1]) or np.any(y >= hsv.shape[0])):
            return None
        samples = hsv[y, x].astype(float)
        if (measured @ direction > .96 and np.linalg.norm(center-point) < .65*ref
                and np.all(abs(samples[:, 0]-pen.hue) <= 13) and np.all(samples[:, 1] >= pen.sat)
                and (samples[2:, 2].mean()-samples[:2, 2].mean())*np.sign(pen.dim_delta) >= -4):
            axis = measured
            tone_time = previous[4]
    if (axis is None or axis @ direction < .91
            or any(pen._blue_tail(hsv, center, d, size, width, 46) for d in (axis, -axis))):
        return None
    major = int(np.argmax(abs(axis)))
    bounds = np.array(hsv.shape[1::-1])
    positive = axis[major] > 0
    limit = bounds[major]-1 if positive else 0
    reach = (limit-center[major]) / (size*axis[major])
    # Nếu đuôi bị cắt, kiểm cả gợi ý sát biên lẫn chiều dài còn nhìn thấy,
    # kể cả khi nắp nhỏ. Phải có ít nhất bốn pixel thân sau nắp.
    edge = max(.64*size, .58*size+4) <= reach*size < 2.5*size
    if edge:
        if (abs(limit-(high if positive else low)[major]) > .23*size or span[1-major] > 3*width
                or np.linalg.norm(center-np.clip(center, low, high)) > width):
            return None
    elif far:
        # SAM2 có thể ôm cả tay. Chỉ kiểm vị trí nắp, không lấy chiều dài từ ô này.
        if (np.linalg.norm(center-np.clip(center, low, high)) > (2.6 if continuing else 2.3)*size
                or reach < 2.5 or max(span) > 15*size):
            return None
    elif (reach < 2.4 or not 2.48*size <= span[major] <= 3.7*size
          or span[1-major] > 3*width or np.linalg.norm(center-np.clip(center, low, high)) > 1.35*size):
        return None
    end = reach if edge else 2.5 if far else np.clip(span[major]/size-.53, 2.23, 2.52)
    ray = _shaft(hsv, center, axis, size, width, end, edge, far)
    if ray is None:
        return None
    box = pen._outline(frame, center, ray, size, width, end)
    if hit is not None and (max(box[2]-box[0], box[3]-box[1]) <= span_hit+4
                            or not (left-width <= center[0] <= right+width
                                    and top-width <= center[1] <= bottom+width)):
        return None
    normal = np.array([-ray[1], ray[0]])
    corners = [center + a*size*ray + b*width*normal for a, b in
               ((-.5, -.48), (-.5, .48), (end, .48), (end, -.48))]
    mask = np.zeros(frame.shape[:2], np.uint8)
    cv2.fillConvexPoly(mask, np.rint(corners).astype(np.int32), 1)
    x, y, right, bottom = box
    mask[y:bottom, x:right][skin_pixels(hsv[y:bottom, x:right])] = 0
    return now, size, ray, center, tone_time, (box, mask.view(bool))
