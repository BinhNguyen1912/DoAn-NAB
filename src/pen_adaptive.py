"""Chức năng: bám tiếp nắp hai tông khi lia nhanh hoặc tay che giữa thân.
Input: mẫu bút, HSV hiện tại và phép đo bổ sung gần nhất.
Output: phép đo tạm thời, không ghi ngược vào mẫu hoặc mốc xác nhận.
Lưu ý: chỉ nối đường bám đã biết, không tìm vật mới theo màu đơn lẻ.
"""
import cv2
import numpy as np

from src.marker_return import _render
from src.pen_occlusion import skin_pixels


def _shaft(hsv, center, axis, size, width, brightness, strong):
    """Đo độ sáng thân so với dải sát thân, kiểm biên ở cả hai phía."""
    normal = np.array([-axis[1], axis[0]])
    rays = axis + np.linspace(-.24, .24, 9)[:, None]*normal
    rays /= np.linalg.norm(rays, axis=1)[:, None]
    line = center + rays[:, None]*np.linspace(.61, 2.43, 24)[:, None]*size
    grid = line[:, :, None]+np.array([-.88, -.2, 0., .2, .88])[:, None]*width*normal
    x, y = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
    h, w = hsv.shape[:2]
    valid = (x.min(2) >= 0) & (x.max(2) < w) & (y.min(2) >= 0) & (y.max(2) < h)
    samples = hsv[y.clip(0, h-1), x.clip(0, w-1)]
    core = samples[:, :, 1:4]
    values = samples[..., 2].astype(float)
    skin = skin_pixels(core)
    neutral = ~skin & (core[..., 1] <= 42) & (core[..., 2] >= max(56, .67*brightness))
    white = valid & (neutral.sum(2) >= 2)
    edges = abs(values[..., [0, 4]]-values[..., [1, 3]])
    shaft = white & (edges.min(2) >= 5) & (edges.max(2) >= 11)
    good = (shaft.sum(1) >= 8) & (shaft[:, :9].sum(1) >= 3) & (shaft[:, 12:].sum(1) >= 3)
    if strong:
        # Ngón tay che giữa thân. Cần cổ trắng có hai biên và màu da ngay sau đó.
        hand = valid & (skin.sum(2) >= 2)
        good |= ((shaft[:, :6].sum(1) >= 3) & (white[:, :5].sum(1) >= 3)
                 & (hand[:, 4:16].sum(1) >= 4))
    if not good.any():
        return None
    best = np.argmax(np.where(good, shaft.sum(1), -1))
    # Đo đến biên cuối có chứng cứ. Ô giữ tỷ lệ bút, mặt nạ bỏ phần đuôi ước lượng.
    end = line[best, np.flatnonzero(shaft[best])[-1]]
    return rays[best], end


def follow(pen, now, hsv, previous, last):
    """Tìm lại nắp bị nhạt quanh mốc gần nhất, không dùng kích thước ô mô hình."""
    if (pen.pose is None or pen.confirmed is None or pen.model_hint is None
            or pen.signature is None or pen.conflict is not None or pen.tip_since is not None
            or pen.blocked_anchor == pen.confirmed or not 0 <= now-pen.confirmed < 2.1
            or (pen.other_tip_at is not None and now-pen.other_tip_at < .35)):
        return None
    ref, direction, point = pen.pose
    if previous and not previous.opened and 0 < now-previous.time <= .14:
        point, direction = previous.point, previous.axis
        ref = np.clip(2.8*previous.width, .85*ref, 1.6*ref)
    elif last and 0 < now-last[0] < .14 and last[4] >= 1.4 and now-pen.confirmed < .55:
        _, point, ref, direction, _ = last
    elif now-pen.confirmed > .38:
        return None
    if ref < 23:
        return None
    # Vùng màu nhạt chỉ để tìm ứng viên, đo lại màu lõi và độ tương phản phía dưới.
    left, top = np.maximum(0, point-4*ref).astype(int)
    right, bottom = (point+4*ref).astype(int)
    roi = hsv[top:bottom, left:right]
    if not roi.size:
        return None
    blue = cv2.inRange(roi, (pen.hue-19, 30, 52), (pen.hue+17, 255, 255))
    blue = cv2.morphologyEx(blue, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    blobs = [c for c in cv2.findContours(blue, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]
             if cv2.contourArea(c) >= max(30, .04*ref*ref)]
    if len(blobs) != 1:
        return None
    pt, (u, v), angle = cv2.minAreaRect(blobs[0])
    size, width = max(u, v), min(u, v)
    center = np.array(pt)+[left, top]
    low, high = np.reshape(pen.model_hint, (2, 2))
    if (not .68*ref < size < 1.82*ref or not 1.8*width < size < 4.3*width
            or cv2.contourArea(blobs[0]) < .55*size*width or np.any(high <= low)
            or np.linalg.norm(center-point) > 2.35*ref
            or np.linalg.norm(center-np.clip(center, low, high)) > 3.8*size):
        return None
    theta = np.deg2rad(angle+(90 if v > u else 0))
    axis = np.array([np.cos(theta), np.sin(theta)])
    if axis @ direction < 0:
        axis = -axis
    if axis @ direction < .86:
        return None
    normal = np.array([-axis[1], axis[0]])
    line = center + np.array([-.31, -.21, -.1, .12, .24, .34])[:, None]*axis*size
    grid = line[:, None] + np.linspace(-.25, .25, 5)[:, None]*normal*width
    x, y = np.rint(grid).astype(int).transpose(2, 0, 1)
    h, w = hsv.shape[:2]
    if x.min() < 0 or x.max() >= w or y.min() < 0 or y.max() >= h:
        return None
    cap = hsv[y, x].astype(float)
    dark, light = np.median(cap.reshape(2, -1, 3), axis=1)
    sat = np.clip(.5*min(dark[1], light[1]), 30, pen.sat)
    if (np.min((cap[..., 1] >= sat).sum(1)) < 3
            or abs(dark[0]-pen.signature[0]) > 12 or abs(light[0]-pen.signature[1]) > 12
            or light[2]-dark[2] < max(10, .09*light[2])
            or any(pen._blue_tail(hsv, center, d, size, width, 45) for d in (axis, -axis))):
        return None
    strong = (min(dark[1], light[1]) >= pen.sat and light[2]-dark[2] >= 20
              and np.linalg.norm(center-point) < .85*ref)
    measured = _shaft(hsv, center, axis, size, width, light[2], strong)
    if measured is None:
        return None
    ray, end = measured
    result = _render(hsv, now, center, ray, size, width, 2.45*size, False)
    (x0, y0, x1, y1), mask = result.hit
    yy, xx = np.ogrid[y0:y1, x0:x1]
    mask[y0:y1, x0:x1] &= (xx-end[0])*ray[0] + (yy-end[1])*ray[1] <= .05*size
    return result


def compensate_dimming(frame, reference):
    """Bù giảm sáng đồng đều so với ảnh đầu. Không bù khi đổi cảnh hoặc chỉ tối cục bộ."""
    sample = frame[8::16, 8::16].max(2).astype(np.float32)
    if reference is None or sample.shape != reference.shape:
        return frame, sample
    valid = (reference > 80) & (reference < 244)
    if not sample.size or valid.sum() < .5*reference.size:
        return frame, reference
    ratio = sample[valid]/reference[valid]
    if np.count_nonzero(ratio < .84) > .7*len(ratio):
        gain = np.median(ratio)
        if .68 <= gain < .84 and np.count_nonzero(abs(ratio-gain) < .055) > .70*len(ratio):
            # Giữ nguyên vùng phản sáng để không tẩy mất đầu xanh thứ hai.
            fixed = cv2.convertScaleAbs(frame, alpha=1./float(gain))
            limit = int(255*gain)
            safe = cv2.inRange(frame, (0, 0, 0), (limit, limit, limit))
            cv2.copyTo(frame, cv2.bitwise_not(safe), fixed)
            return fixed, reference
    return frame, reference
