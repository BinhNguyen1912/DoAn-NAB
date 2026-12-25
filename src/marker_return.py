"""Chức năng: xác minh lại bút thân trắng bằng hình dáng đầu bút trên ảnh mới.
Input: mẫu màu đã chọn, gợi ý SAM2, đường bao xanh và ảnh HSV.
Output: phép đo tạm có ô và mặt nạ nếu đủ bằng chứng.
Lưu ý: không ghi ngược vào mẫu chính, không kéo dài ô khi ảnh mới thiếu bút.
"""
from typing import NamedTuple

import cv2
import numpy as np

from src.pen_occlusion import skin_pixels


class Measurement(NamedTuple):
    time: float
    point: np.ndarray
    axis: np.ndarray
    width: float
    opened: bool
    hit: tuple | None


def cap_signature(tip, blue):
    """Đo hai dải phía trong nắp để bỏ nền thừa ở đầu ô chọn."""
    rows = np.flatnonzero(blue.mean(axis=1) >= .5)
    if len(rows) < .58*len(tip):
        return None
    first, last = np.array_split(rows, 3)[::2]
    dark, light = (tip[idx][blue[idx]] for idx in (first, last))
    if np.median(light[:, 2])-np.median(dark[:, 2]) < 18:
        return None
    return float(np.median(dark[:, 0])), float(np.median(light[:, 0]))


def _measure_body(pen, hsv, center, axis, size, width, opened, *, check_edges=False):
    """Tìm trục có nhiều lát thân trung tính và đường biên nhất, kể cả trên nền sáng."""
    normal = np.array([-axis[1], axis[0]])
    rays = axis + np.array([0., -.08, .08, -.16, .16])[:, None]*normal
    rays /= np.linalg.norm(rays, axis=1)[:, None]
    # Khi tháo nắp, chiều dài phần ngòi thay đổi. Dùng bề ngang thân để ước lượng.
    extent = .5*size + (5.4*width if opened else 2*size)
    along = np.linspace(.62*size, extent, 20)
    lines = center + rays[:, None]*along[:, None]
    grid = lines[:, :, None]+np.array([-.78, -.27, 0, .27, .78])[:, None]*width*normal
    x, y = np.rint(grid).astype(int).transpose(3, 0, 1, 2)
    h, w = hsv.shape[:2]
    valid = (x.min(2) >= 0) & (x.max(2) < w) & (y.min(2) >= 0) & (y.max(2) < h)
    samples = hsv[y.clip(0, h-1), x.clip(0, w-1)]
    core = samples[:, :, 1:4]
    v = samples[..., 2].astype(float)
    neutral = (core[..., 1] <= 39) & (core[..., 2] >= max(61, .48*pen.value))
    contrast = abs(v[..., [0, 4]]-v[..., 1:4].mean(axis=2, keepdims=True))
    edges = (contrast.max(2) >= 14) & ((contrast.min(2) >= 6) | (np.ptp(v[..., 1:4], axis=2) >= 9))
    body = valid & (neutral.sum(2) >= 2) & edges
    count = body.sum(1)
    good = (count >= 8) & (body[:, :8].sum(1) >= 3) & (body[:, 8:].sum(1) >= 2)
    if check_edges:
        # Một đường phân cách sáng tối cũng tạo tương phản với trung bình
        # ba điểm giữa. Thân thật phải có biên ở cả hai phía trên cùng lát.
        sides = abs(v[..., [0, 4]]-v[..., [1, 3]]) >= 6
        good &= (body & sides.all(2)).sum(1) >= 2
    if not good.any():
        return None
    idx = np.argmax(np.where(good, count, -1))
    if opened and pen.profile is not None and np.ptp(pen.profile) >= 16:
        # Thân bị ngược sáng vẫn có độ chuyển sáng ngang. Hai cạnh của
        # một dải xám phẳng tối hơn hẳn mẫu không đủ để nhận lại bút.
        values = v[idx, body[idx], 1:4]
        if (np.median(values) < .7*np.median(pen.profile)
                and np.median(np.ptp(values, axis=1)) < 6):
            return None
    end = along[np.flatnonzero(body[idx])[-1]]
    return rays[idx], min(end+.25*width, extent)


def _partial_cap(pen, now, hsv, center, size, width):
    """Tay có thể che phần tối của nắp nhỏ. Đo phần xanh còn lộ theo hướng gần nhất."""
    if (pen.model_hint is None or not 8 <= size <= 22 or not 6 <= width <= 15
            or pen.blocked_anchor == pen.confirmed):
        return None
    low, high = np.reshape(pen.model_hint, (2, 2))
    if np.any(high <= low) or np.linalg.norm(center-np.clip(center, low, high)) > size:
        return None
    ref, axis, point = pen.pose
    last = pen.rescue
    if last and last.hit and 0 < now-last.time < .15:
        ref, axis, point = 2.1*last.width, last.axis, last.point
    elif now-pen.confirmed >= .45:
        return None
    if not 14 <= ref <= 36 or np.linalg.norm(center-point) > ref or not .27*ref < width < .78*ref:
        return None
    normal = np.array([-axis[1], axis[0]])
    line = center + np.linspace(-.32, .32, 6)[:, None]*size*axis
    grid = line[:, None]+np.linspace(-.24, .24, 5)[:, None]*normal*width
    x, y = np.rint(grid).astype(int).transpose(2, 0, 1)
    h, w = hsv.shape[:2]
    if x.min() < 0 or x.max() >= w or y.min() < 0 or y.max() >= h:
        return None
    samples = hsv[y, x].astype(float)
    dark, light = pen.signature
    if (np.min((samples[..., 1] >= pen.sat).sum(1)) < 3
            or abs(np.median(samples[:3, :, 0])-dark) > 12
            or abs(np.median(samples[3:, :, 0])-light) > 9
            or np.median(samples[-2:, :, 2])-np.median(samples[:2, :, 2]) < 16):
        return None
    # Dịch tâm về phía bị che, luôn đo lại chiều dài thân trên ảnh này.
    length = np.clip(2.1*width, .85*ref, 1.1*ref)
    center = center-.5*max(0, length-size)*axis
    if any(pen._blue_tail(hsv, center, d, length, width, 46) for d in (axis, -axis)):
        return None
    measured = _measure_body(pen, hsv, center, axis, length, width, False, check_edges=True)
    if measured is None or measured[1] < 1.95*length:
        return None
    ray, end = measured
    return _render(hsv, now, center, ray, length, width, end, False)


def recover(pen, now, hsv, contours, *, backlit=False):
    """Sau khi mất lâu, kiểm tra đầu bút và thân trên ít nhất hai ảnh mới."""
    if (pen.signature is None or pen.pose is None or pen.confirmed is None or pen.conflict is not None
            or pen.tip_since is not None or now < pen.confirmed
            or (pen.other_tip_at is not None and now-pen.other_tip_at < .35)):
        return None
    minimum = 32 if backlit else max(32, .001*pen.length**2)
    blobs = [c for c in contours if cv2.contourArea(c) >= minimum]
    if len(blobs) != 1:
        return None
    point, (u, v), angle = cv2.minAreaRect(blobs[0])
    size, width = max(u, v), min(u, v)
    area = cv2.contourArea(blobs[0])
    if backlit and size < 22:
        refined = pen._small_cap(hsv, point, size, shadow=True)
        if refined:
            point, (u, v), angle, area = refined
            size, width = max(u, v), min(u, v)
    center = np.array(point)
    # Khi lia, nửa nắp còn rõ có thể lặp qua hai ảnh. Không xác nhận
    # một lần co quá nửa so với nắp đầy đủ vừa đo được.
    if backlit and now-pen.confirmed < .18 and size < .5*pen.pose[0]:
        return None
    if backlit and size <= 1.55*width:
        return _partial_cap(pen, now, hsv, center, size, width)
    lower = max(13, .06*pen.length) if backlit else .085*pen.length
    if (not lower < size < .65*pen.length or width < 6
            or not 1.55*width < size < 4.25*width or area < .5*size*width):
        return None
    if pen.model_hint is None:
        # Khi SAM2 chưa tìm lại được bút, chỉ xét nắp đủ lớn để phân biệt hai dải.
        if not backlit or size < max(38, .2*pen.length):
            return None
    else:
        low, high = np.reshape(pen.model_hint, (2, 2))
        if np.any(high <= low) or np.linalg.norm(center-np.clip(center, low, high)) > 1.6*size:
            return None
    theta = np.deg2rad(angle+(90 if v > u else 0))
    axis = np.array([np.cos(theta), np.sin(theta)])
    normal = np.array([-axis[1], axis[0]])
    edge = .37 if backlit else .39
    line = center + np.array([-edge, -.23, -.12, .12, .23, edge])[:, None]*axis*size
    span = .34 if backlit else .5
    grid = line[:, None]+np.linspace(-span, span, 11)[:, None]*normal*width
    x, y = np.rint(grid).astype(int).transpose(2, 0, 1)
    h, w = hsv.shape[:2]
    if x.min() < 0 or x.max() >= w or y.min() < 0 or y.max() >= h:
        return None
    samples = hsv[y, x].astype(float)
    values = np.median(samples[:, 4:7, 2], axis=1)
    # Mép ngoài hứng ánh đèn khi xoay. So vùng giữa phần tối với
    # dải sát thân, không lấy phản xạ ở đỉnh làm tông màu của nắp.
    forward = values[4:].mean()-values[1:3].mean()
    backward = values[:2].mean()-values[3:5].mean()
    if backward > forward:
        axis, samples = -axis, samples[::-1]
    dark, light = pen.signature
    if (max(forward, backward) < 11
            or abs(np.median(samples[:3, 4:7, 0])-dark) > 11
            or abs(np.median(samples[3:, 4:7, 0])-light) > 12):
        return None
    bands = ((samples[..., 1] >= pen.sat) & (abs(samples[..., 0]-pen.hue) <= 15)).sum(1)
    if backlit:
        # Đo phần trong nắp khi ngược sáng. Không dùng độ dài ô SAM2
        # để suy ra thân vì mô hình có thể bao luôn cánh tay.
        minimum_band = 5 if pen.model_hint is not None and np.median(bands) >= 8 else 7
        if (bands.min() < minimum_band or max(forward, backward) < 16
                or any(pen._blue_tail(hsv, center, d, size, width, 46) for d in (axis, -axis))):
            return None
        measured = _measure_body(pen, hsv, center, axis, size, width, False, check_edges=True)
        if measured is None and pen.model_hint is not None and min(*center, w-center[0], h-center[1]) < width:
            measured = _measure_body(pen, hsv, center, axis, size, .76*width, False, check_edges=True)
        if measured is None:
            return None
        ray, end = measured
        ref, direction, pos = pen.pose
        nearby = (pen.model_hint is not None and pen.blocked_anchor != pen.confirmed
                  and now-pen.confirmed < .48 and np.linalg.norm(center-pos) < 2.25*ref
                  and .55*ref < size < 1.6*ref and direction @ ray > .45)
        last = pen.rescue
        continuous = (last is not None and 0 < now-last.time < .17
                      and np.linalg.norm(center-last.point) < 1.55*size
                      and .63 < width/last.width < 1.6 and ray @ last.axis > .45)
        if not nearby and not continuous:
            return Measurement(now, center, ray, width, False, None)
        return _render(hsv, now, center, ray, size, width, end, False)
    opened = size < 2.8*width and bands[0] <= 6 and bands[-1]-bands[0] >= 3
    previous = pen.recovery
    continuous = (previous is not None and 0 < now-previous.time < .17
                  and np.linalg.norm(center-previous.point) < 1.55*size
                  and .63 < width/previous.width < 1.6 and axis @ previous.axis > .45)
    if continuous and previous.opened and previous.hit and size < 2.55*width:
        # Khi xoay, một cạnh của phần ngòi có thể bị nhòe.
        opened |= bands[0] <= 6 and bands[3:5].min() >= 8
    ref, _, pos = pen.pose
    nearby = now-pen.confirmed < .48 and np.linalg.norm(center-pos) < 2.25*ref and .55*ref < size < 1.6*ref
    if not opened and not nearby and not (continuous and not previous.opened and previous.hit
                                           and now-pen.confirmed < 1.8):
        return None
    if (bands[3:].min() < 6 or bands[0] < 2 or
            any(pen._blue_tail(hsv, center, d, size, width, 46) for d in (axis, -axis))):
        return None
    measured = _measure_body(pen, hsv, center, axis, size, width, opened)
    if measured is None:
        return None
    ray, end = measured
    # Không dùng vị trí trước lần chặn để bỏ qua ảnh xác nhận thứ hai.
    if (not nearby or pen.blocked_anchor == pen.confirmed) and not (continuous and previous.opened == opened):
        return Measurement(now, center, ray, width, opened, None)
    return _render(hsv, now, center, ray, size, width, end, opened)


def _render(hsv, now, center, ray, size, width, end, opened):
    h, w = hsv.shape[:2]
    normal = np.array([-ray[1], ray[0]])
    start = -(.73 if opened else .55)*size
    corners = [center + a*ray + b*width*normal for a, b in
               ((start, -.51), (start, .51), (end, .51), (end, -.51))]
    mask = np.zeros((h, w), np.uint8)
    cv2.fillConvexPoly(mask, np.rint(corners).astype(np.int32), 1)
    x, y, dx, dy = cv2.boundingRect(mask)
    mask[y:y+dy, x:x+dx][skin_pixels(hsv[y:y+dy, x:x+dx])] = 0
    return Measurement(now, center, ray, width, opened, ((x, y, x+dx, y+dy), mask.view(bool)))


def paired_ends(center, axis, size, width, blobs):
    """Khi lia, hai đoạn xanh bị nhòe khác nhau. So trục từng đoạn với đường nối."""
    for (point, (a, b), angle), _ in blobs:
        length, span = max(a, b), min(a, b)
        if min(width, span) < .27*max(width, span) or min(size, length) < .32*max(size, length):
            continue
        delta = point-center
        distance = np.linalg.norm(delta)
        if not 1.8*max(size, length) < distance < 4.2*max(size, length):
            continue
        direction = delta/distance
        theta = np.deg2rad(angle+(90 if b > a else 0))
        if abs(axis @ direction) > .93 and abs(direction @ [np.cos(theta), np.sin(theta)]) > .93:
            return True
    return False
